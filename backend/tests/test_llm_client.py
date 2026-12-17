"""The OpenAI-compatible (INSTAVIV) provider: each answer in the API's error table, and the write-only key."""
import json

import httpx
import pytest
from pydantic import BaseModel

from app.agents import news
from app.llm import client as lc
from app.services import settings_store
from app.services.settings_store import effective_llm, merge_llm, public

URL = "https://llm.test/v1"
CFG = {"provider": "openai", "url": URL, "model": "gpt-oss:20b", "embed_model": "auto", "num_ctx": 4096,
       "think": "low", "api_key": "k-test", "max_tokens": 2048}


class Out(BaseModel):
    a: int


def reply(content='{"a": 1}', finish="stop", model="gpt-oss:20b"):
    return httpx.Response(200, json={"model": model, "usage": {"prompt_tokens": 5, "completion_tokens": 7},
                                     "choices": [{"finish_reason": finish, "message": {"content": content}}]})


def err(status, detail="no", **headers):
    return httpx.Response(status, json={"title": "x", "status": status, "detail": detail}, headers=headers)


@pytest.fixture
def api(monkeypatch):
    """api(handler) -> (client, sent payloads, waits). The handler gets the parsed body and the call number."""
    for d in (lc._model_used, lc._extras, lc._health_ok):
        d.clear()
    waits: list[float] = []
    monkeypatch.setattr(lc.time, "sleep", waits.append)

    def make(handler, **cfg):
        sent: list[dict] = []

        def handle(req: httpx.Request):
            assert req.headers["authorization"] == "Bearer k-test"
            body = json.loads(req.content) if req.content else {"path": req.url.path}
            sent.append(body)
            return handler(body, len(sent))

        c = lc.LLMClient(lc.LLMConfig.from_dict({**CFG, **cfg}), log_runs=False)
        c._http = httpx.Client(base_url=c.config.url, headers=c._http.headers, transport=httpx.MockTransport(handle))
        return c, sent, waits

    return make


def ask(c):
    return c.structured("t", "system", "user", Out)


def test_request_shape(api):
    c, sent, _ = api(lambda b, n: reply())
    assert ask(c).a == 1
    p = sent[0]
    assert p["model"] == "gpt-oss:20b" and p["max_tokens"] == 2048 and p["reasoning_effort"] == "low"
    assert p["response_format"]["json_schema"]["schema"]["properties"]["a"]["type"] == "integer"
    # One user message: the API ignores system messages.
    assert [m["role"] for m in p["messages"]] == ["user"]
    assert all(x in p["messages"][0]["content"] for x in ("INSTRUCTIONS (follow them exactly):\nsystem", "TASK:\nuser", "JSON schema"))


def test_unknown_model_falls_back_to_auto_and_says_so(api):
    c, sent, _ = api(lambda b, n: reply(model="served-model") if b["model"] == "auto" else err(404))
    ask(c), ask(c)
    assert [p["model"] for p in sent] == ["gpt-oss:20b", "auto", "auto"]  # learnt once
    assert c.answered_by == "served-model"


def test_unsupported_settings_are_dropped(api):
    c, sent, _ = api(lambda b, n: err(422, "extra fields") if "reasoning_effort" in b else reply())
    ask(c), ask(c)
    assert len(sent) == 3 and "response_format" in sent[2] and "reasoning_effort" not in sent[2]


def test_blocked_text_is_refused_and_teaches_nothing(api):
    c, sent, _ = api(lambda b, n: err(422, "blocked by safety check"))
    with pytest.raises(lc.LLMRefused, match="safety check"):
        ask(c)
    assert len(sent) == 3 and not lc._extras


def test_named_errors_are_read(api):
    def bad(field, code="validation_failed"):
        return httpx.Response(422, json={"detail": "The request is not valid.", "code": code, "errors": [
            {"loc": ["body", field], "msg": "Extra inputs are not permitted", "type": "extra_forbidden"}] if field else []})

    c, sent, _ = api(lambda b, n: bad("reasoning_effort") if "reasoning_effort" in b else reply())
    assert ask(c).a == 1 and len(sent) == 2
    for answer in (bad("messages"), bad(None, "content_blocked")):  # nothing optional to drop: refused at once
        c, sent, _ = api(lambda b, n: answer)
        with pytest.raises(lc.LLMRefused):
            ask(c)
        assert len(sent) == 1


@pytest.mark.parametrize("status,words", [(401, "wrong, expired or deleted"), (402, "no credits")])
def test_key_and_credit_problems_stop_at_once(api, status, words):
    c, sent, waits = api(lambda b, n: err(status))
    with pytest.raises(lc.LLMSetupError, match=words):
        ask(c)
    assert len(sent) == 1 and not waits


def test_prompt_too_long_for_the_model_goes_to_auto(api):
    c, sent, _ = api(lambda b, n: reply(model="big" if b["model"] == "auto" else "gpt-oss:20b"))
    ask(c)
    c.structured("t", "system", "x" * 9000, Out)
    ask(c)
    assert [p["model"] for p in sent] == ["gpt-oss:20b", "auto", "gpt-oss:20b"]
    assert c.models_used == ["gpt-oss:20b", "big"]


@pytest.mark.parametrize("bad", [lambda: reply("", "length"), lambda: err(503, "The model's reply did not have the requested format.")])
def test_no_answer_goes_to_auto_for_that_call_only(api, bad):
    c, sent, waits = api(lambda b, n: bad() if n == 1 else reply())
    ask(c), ask(c)
    assert [p["model"] for p in sent] == ["gpt-oss:20b", "auto", "gpt-oss:20b"] and not waits


def test_missing_key_makes_no_call(api):
    c, sent, _ = api(lambda b, n: reply(), api_key="")
    with pytest.raises(lc.LLMSetupError, match="No LLM API key"):
        ask(c)
    assert not sent and c.health()["ok"] is False


def test_rate_limit_and_busy_wait_then_succeed(api):
    c, sent, waits = api(lambda b, n: [err(429, **{"retry-after": "7"}), err(429), err(503), reply()][n - 1])
    assert ask(c).a == 1
    assert waits == [7.0, 30.0, 15.0]


def test_cut_off_answer_is_asked_again_shorter(api):
    c, sent, _ = api(lambda b, n: reply('{"a": ', "length") if n == 1 else reply())
    assert ask(c).a == 1
    text = sent[1]["messages"][0]["content"]
    assert "YOUR PREVIOUS REPLY:" in text and "CORRECTION:" in text and "shorter" in text


def test_embeddings_are_ordered_and_padded(api):
    rows = {"data": [{"index": 1, "embedding": [0.0, 2.0]}, {"index": 0, "embedding": [1.0, 0.0]}]}
    c, _, _ = api(lambda b, n: httpx.Response(200, json=rows))
    v = c.embed(["x", "y"])
    assert len(v[0]) == lc.EMBED_DIM and v[0][:2] == [1.0, 0.0] and v[1][:2] == [0.0, 2.0]
    with pytest.raises(lc.LLMError):
        lc.fit_dim([0.0] * 1536)


def test_health_is_cached_but_failures_are_not(api):
    c, sent, _ = api(lambda b, n: err(401) if n == 1 else httpx.Response(200, json={"data": [{"id": "auto"}]}))
    assert c.health()["ok"] is False
    assert c.health()["ok"] and c.health()["ok"]
    assert len(sent) == 2


def test_one_blocked_story_does_not_cost_the_batch(api):
    def handler(b, n):
        user = b["messages"][0]["content"]
        if "BLOCKME" in user:
            return err(422, "blocked by safety check")
        idx = [it["index"] for it in json.loads(user.split("ITEMS:\n")[1].split("\n\nOUTPUT FORMAT")[0])]
        return reply(json.dumps({"items": [{"index": i, "relevant": True, "category": "operations", "severity": "important",
                                            "verification": "reported", "summary": f"s{i}", "why_it_matters": "w"} for i in idx]}))

    c, _, _ = api(handler)
    out = news.classify(c, [{"title": t} for t in ("a", "b", "BLOCKME", "d", "e")], "X")
    assert [o["severity"] for o in out] == ["important", "important", "informational", "important", "important"]


def test_key_is_write_only_and_tied_to_its_server():
    assert "api_key" not in public("llm", CFG) and public("llm", CFG)["api_key_set"] is True
    assert "k-test" not in repr(lc.LLMConfig.from_dict(CFG))
    assert merge_llm(CFG, {"api_key": "", "model": "auto", "api_key_set": True}) == {**CFG, "model": "auto"}
    assert merge_llm(CFG, {"url": "https://elsewhere.test/v1"})["api_key"] == ""
    assert merge_llm(CFG, {"url": "https://elsewhere.test/v1", "api_key": "new"})["api_key"] == "new"


def test_env_key_is_used_until_one_is_saved(monkeypatch):
    class DB:
        row = None

        def get(self, model, key):
            return self.row

        def add(self, row):
            self.row = row

        def commit(self):
            pass

    db, env = DB(), {**CFG, "api_key": "env-1"}
    monkeypatch.setattr(settings_store, "_defaults", lambda: {"llm": env})
    assert settings_store.get_section(db, "llm")["api_key"] == "env-1"
    settings_store.update_section(db, "llm", {"think": "high", "api_key": ""})
    assert db.row.value["api_key"] == ""  # no copy of the environment's key
    env["api_key"] = "env-2"  # a new .env in the next upload
    assert settings_store.get_section(db, "llm")["api_key"] == "env-2"
    assert settings_store.update_section(db, "llm", {"api_key": "typed"})["api_key"] == "typed"
    assert settings_store.update_section(db, "llm", {"think": "low", "api_key": ""})["api_key"] == "typed"
    assert effective_llm(env, {"url": "https://elsewhere.test/v1"})["api_key"] == ""
