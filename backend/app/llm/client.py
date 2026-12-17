"""LLM client used by every agent. Two providers, chosen by the `provider` setting:

- `ollama`: an Ollama server (/api/chat).
- `openai`: any OpenAI-compatible API with a key, such as the INSTAVIV LLM API (/v1/chat/completions).

- `structured()` asks for JSON constrained by a Pydantic model's schema, validates it, and retries with the
  validation error if the model drifts.
- Every call is written to `agent_runs` for the AI Agents audit page.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


class LLMSetupError(LLMError):
    """No call can succeed until the owner acts: key missing or refused, or no credits left."""


class LLMRefused(LLMError):
    """The API refused this text (its safety check, or too large). Retrying the same text will not help."""


class _Busy(LLMError):
    """Still busy after every retry."""


class _NoAnswer(LLMError):
    """The model spent its whole allowance thinking, or its reply was unusable to the API."""


class _Retryable(Exception):
    def __init__(self, message: str, wait: float):
        super().__init__(message)
        self.wait = wait


EMBED_DIM = 1024  # width of the pgvector columns
FALLBACK_MODEL = "auto"  # the INSTAVIV API's own name for its model
# The API runs gpt-oss:20b with a 4,096-token window for prompt, thinking and answer together, and silently drops the
# start of a longer prompt. So a prompt that would not fit goes to FALLBACK_MODEL, which has a larger window.
API_OVERHEAD_TOKENS = 600  # the API's own system prompt
ANSWER_TOKENS = 1500  # room for thinking and answer; the longest seen live was 1,585
CHARS_PER_TOKEN = 3.0  # cautious: our prompts measure 2.7 to 4.4
TRANSPORT_TRIES = 5
MAX_WAIT_S = 60.0

# What each API address turned out to support, learnt from its answers (per process).
_model_used: dict[tuple[str, str], str] = {}  # (url, configured model) -> model name it accepted
_extras: dict[str, int] = {}  # url -> index into _EXTRAS
_EXTRAS = (("response_format", "reasoning_effort"), ("response_format",), ())
_health_ok: dict[tuple, tuple[float, dict]] = {}
HEALTH_TTL_S = 300  # the sidebar polls every minute; do not spend the API's rate limit on it


@dataclass
class LLMConfig:
    url: str
    model: str
    embed_model: str
    num_ctx: int
    think: str
    provider: str = "ollama"  # ollama | openai
    api_key: str = field(default="", repr=False)
    max_tokens: int = 2048

    @classmethod
    def from_dict(cls, c: dict) -> "LLMConfig":
        return cls(str(c["url"]).strip().rstrip("/"), str(c["model"]).strip(), str(c["embed_model"]).strip(),
                   int(c["num_ctx"]), str(c["think"]), str(c.get("provider") or "ollama"),
                   str(c.get("api_key") or "").strip(), int(c.get("max_tokens") or 2048))

    @classmethod
    def from_env(cls) -> "LLMConfig":
        return cls.from_dict(get_settings().llm_defaults())

    @classmethod
    def load(cls) -> "LLMConfig":
        """Runtime settings from the DB when available, else environment."""
        try:
            from app.db.session import session_scope
            from app.services.settings_store import get_section

            with session_scope() as db:
                c = get_section(db, "llm")
            return cls.from_dict(c)
        except Exception:  # DB not reachable (tests, scripts)
            return cls.from_env()


def inline_schema(schema: dict) -> dict:
    """Resolve $ref/$defs and drop titles: llama.cpp grammar conversion is happiest with a flat schema."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                name = node["$ref"].split("/")[-1]
                return walk(defs[name])
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title")}
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)


class _NoModel(LLMError):
    pass


class _BadSetting(LLMError):
    def __init__(self, message: str, code: str = "", fields: tuple[str, ...] = ()):
        super().__init__(message)
        self.code, self.fields = code, fields  # the API's error code, and the request fields it complained about


def _bad_setting(r: httpx.Response) -> _BadSetting:
    try:
        j = r.json()
    except ValueError:
        j = None
    j = j if isinstance(j, dict) else {}
    errs = [e for e in j.get("errors") or [] if isinstance(e, dict)]
    locs = [".".join(str(x) for x in e.get("loc") or [] if x != "body") for e in errs]
    named = "; ".join(f"{loc}: {e.get('msg')}" for loc, e in zip(locs, errs))
    return _BadSetting(f"The LLM API refused the request: {_detail(r)}" + (f" ({named[:300]})" if named else ""),
                       str(j.get("code") or ""), tuple(loc.split(".")[0] for loc in locs if loc))


def one_message(messages: list[dict], schema: dict | None = None) -> list[dict]:
    """The whole conversation as a single user message.

    The INSTAVIV API puts its own system prompt in place of the caller's without saying so (checked live: a system or
    developer message has no effect), so instructions only count inside the user message."""
    parts = []
    for m in messages:
        if m["role"] == "system":
            parts.append("INSTRUCTIONS (follow them exactly):\n" + m["content"])
        elif m["role"] == "assistant":
            parts.append("YOUR PREVIOUS REPLY:\n" + m["content"])
        else:
            parts.append(("TASK:\n" if len(parts) < 2 else "CORRECTION:\n") + m["content"])
    if schema is not None:
        parts.append("OUTPUT FORMAT: reply with one JSON object only, no other text, matching this JSON schema:\n"
                     + json.dumps(schema, ensure_ascii=False, separators=(",", ":")))
    return [{"role": "user", "content": "\n\n".join(parts)}]


def _detail(r: httpx.Response) -> str:
    """The API's own explanation, whichever of the usual shapes it comes in."""
    try:
        j = r.json()
    except ValueError:
        return (r.text or "").strip()[:200] or f"status {r.status_code}"
    if isinstance(j, dict):
        e = j.get("error")
        d = (e.get("message") if isinstance(e, dict) else e) or j.get("detail") or j.get("message") or j.get("title")
        if d:
            return (d if isinstance(d, str) else json.dumps(d))[:300]
    return f"status {r.status_code}"


def fit_dim(v: list[float]) -> list[float]:
    """Pad a shorter embedding with zeros to the database column's width. That leaves cosine similarity unchanged."""
    if len(v) > EMBED_DIM:
        raise LLMError(f"The embedding model returns {len(v)} numbers per text; at most {EMBED_DIM} are supported.")
    return list(v) + [0.0] * (EMBED_DIM - len(v))


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def extract_json(text: str) -> str:
    """Pull the JSON object out of a reply that may have code fences or stray prose."""
    t = _FENCE.sub("", text.strip())
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        return t[start : end + 1]
    return t


class LLMClient:
    def __init__(self, config: LLMConfig | None = None, log_runs: bool = True):
        self.config = config or LLMConfig.load()
        self.log_runs = log_runs
        self.openai = self.config.provider == "openai"
        self.answered_by: str | None = None  # model named in the last reply
        self.models_used: list[str] = []
        headers = {"Authorization": f"Bearer {self.config.api_key}"} if self.openai and self.config.api_key else {}
        timeout = 180 if self.openai else get_settings().ollama_timeout_s  # Ollama may first have to load the model
        self._http = httpx.Client(base_url=self.config.url, timeout=timeout, headers=headers)

    # ------------------------------------------------------------------ public API
    def structured(
        self,
        agent: str,
        system: str,
        user: str,
        model_cls: type[T],
        job_id: str | None = None,
        temperature: float = 0.2,
        retries: int = 2,
    ) -> T:
        schema = inline_schema(model_cls.model_json_schema())
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        started = time.monotonic()
        last_err: str | None = None
        raw = ""
        usage: dict = {}
        for attempt in range(1, retries + 2):
            try:
                raw, usage = self._chat(messages, fmt=schema, temperature=temperature)
                result = model_cls.model_validate_json(extract_json(raw))
                self._log(agent, job_id, {"system": system, "user": user}, result.model_dump(), raw, "ok",
                          None, attempt, started, usage)
                return result
            except (ValidationError, json.JSONDecodeError) as e:
                last_err = f"Output did not match the schema: {e}"[:1500]
                if usage.get("cut_off"):
                    last_err = ("The reply was cut off at the length limit. Write a shorter reply: fewer and shorter "
                                "sentences in every field.")
                messages = messages[:2] + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"{last_err}\nReturn only corrected JSON that matches the schema."},
                ]
            except httpx.HTTPError as e:
                last_err = f"LLM request failed: {e}"
                time.sleep(2 * attempt)
            except LLMError as e:
                self._log(agent, job_id, {"system": system, "user": user}, None, "", "error", str(e), attempt,
                          started, usage)
                raise
        self._log(agent, job_id, {"system": system, "user": user}, None, raw, "error", last_err, retries + 1,
                  started, usage)
        raise LLMError(f"{agent}: {last_err}")

    def text(self, agent: str, system: str, user: str, job_id: str | None = None, temperature: float = 0.3) -> str:
        started = time.monotonic()
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            raw, usage = self._chat(messages, temperature=temperature)
        except (httpx.HTTPError, LLMError) as e:
            self._log(agent, job_id, {"system": system, "user": user}, None, "", "error", str(e), 1, started, {})
            if isinstance(e, LLMError):
                raise
            raise LLMError(f"{agent}: {e}") from e
        self._log(agent, job_id, {"system": system, "user": user}, {"text": raw}, raw, "ok", None, 1, started, usage)
        return raw.strip()

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self.openai:
            data = self._post("/embeddings", {"model": self.config.embed_model or FALLBACK_MODEL, "input": texts})
            rows = sorted(data["data"], key=lambda d: d.get("index", 0))
            return [fit_dim(d["embedding"]) for d in rows]
        r = self._http.post("/api/embed", json={"model": self.config.embed_model, "input": texts})
        r.raise_for_status()
        return r.json()["embeddings"]

    def health(self) -> dict:
        if self.openai:
            return self._health_openai()
        try:
            r = self._http.get("/api/tags", timeout=10)
            r.raise_for_status()
            names = [m["name"] for m in r.json().get("models", [])]
            return {
                "ok": self.config.model in names,
                "provider": "ollama",
                "url": self.config.url,
                "model": self.config.model,
                "model_available": self.config.model in names,
                "embed_model_available": any(n.split(":")[0] == self.config.embed_model.split(":")[0] for n in names),
                "models": names,
            }
        except httpx.HTTPError as e:
            return {"ok": False, "url": self.config.url, "model": self.config.model, "error": str(e)}

    def _health_openai(self) -> dict:
        """Checks the address and key by listing models, which uses no credits."""
        c = self.config
        base = {"provider": "openai", "url": c.url, "model": c.model}
        key = (c.url, c.model, c.embed_model, hash(c.api_key))
        hit = _health_ok.get(key)
        if hit and hit[0] > time.monotonic():
            return dict(hit[1])
        try:
            data = self._post("/models", None, tries=1, timeout=10)
        except (LLMError, httpx.HTTPError) as e:
            return {**base, "ok": False, "model_available": False, "error": str(e)}
        names = [m.get("id") for m in data.get("data") or [] if isinstance(m, dict) and m.get("id")]
        out = {**base, "ok": True, "model_available": True, "models": names, "model_listed": c.model in names}
        _health_ok[key] = (time.monotonic() + HEALTH_TTL_S, out)
        return dict(out)

    # ------------------------------------------------------------------ internals
    def _post(self, path: str, payload: dict | None, tries: int = TRANSPORT_TRIES, timeout: float | None = None) -> dict:
        """One call to the OpenAI-compatible API (GET when there is no payload). Waits and tries again when the
        API is busy or rate-limited; raises LLMSetupError / LLMRefused / _BadSetting / _NoModel otherwise."""
        if not self.config.api_key:
            raise LLMSetupError("No LLM API key is set. Add it in Settings.")
        kw = {"timeout": timeout} if timeout else {}
        for attempt in range(1, tries + 1):
            try:
                r = self._http.get(path, **kw) if payload is None else self._http.post(path, json=payload, **kw)
                return self._read(r, attempt)
            except (_Retryable, httpx.TransportError) as e:
                if attempt == tries:
                    raise _Busy(str(e) or type(e).__name__) from e
                wait = e.wait if isinstance(e, _Retryable) else 2.0 * attempt
                log.warning("LLM API: %s; trying again in %.0f s", str(e) or type(e).__name__, wait)
                time.sleep(wait)
        raise AssertionError("unreachable")

    def _read(self, r: httpx.Response, attempt: int) -> dict:
        s = r.status_code
        if s == 200:
            try:
                return r.json()
            except ValueError:
                raise LLMError("The LLM address did not answer with JSON. Check the base URL in Settings.")
        detail = _detail(r)
        if s in (401, 403):
            raise LLMSetupError("The LLM API key is wrong, expired or deleted. Put a valid key in Settings.")
        if s == 402:
            raise LLMSetupError("The account that owns the LLM API key has no credits left.")
        if s == 404:
            raise _NoModel(f"Wrong LLM address or model name ({detail}).")
        if s == 413:
            raise LLMRefused("The request is larger than the LLM API allows.")
        if s in (400, 422):
            raise _bad_setting(r)
        if s == 503 and "requested format" in detail:
            raise _NoAnswer(f"The model gave no usable answer ({detail})")
        if s == 429 or s >= 500:
            try:
                wait = float(r.headers.get("retry-after", ""))
            except ValueError:
                wait = 15.0 * attempt if s == 429 else 5.0 * attempt
            raise _Retryable("Too many LLM requests in a short time" if s == 429 else f"The LLM API is busy or starting ({s})",
                             min(max(wait, 1.0), MAX_WAIT_S))
        raise LLMError(f"The LLM API answered {s}: {detail}")

    def _fits(self, messages: list[dict]) -> bool:
        prompt = sum(len(m["content"]) for m in messages) / CHARS_PER_TOKEN
        return prompt + API_OVERHEAD_TOKENS + min(ANSWER_TOKENS, self.config.max_tokens) <= self.config.num_ctx

    def _chat_openai(self, messages: list[dict], fmt: dict | None, temperature: float) -> tuple[str, dict]:
        c = self.config
        messages = one_message(messages, fmt)  # states the schema too, in case response_format is not supported
        optional: dict[str, Any] = {}
        if fmt is not None:
            optional["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": fmt}}
        if (c.think or "").lower() in ("low", "medium", "high"):
            optional["reasoning_effort"] = c.think.lower()

        known = (c.url, c.model)
        model = _model_used.get(known, c.model)
        if model != FALLBACK_MODEL and not self._fits(messages):
            model = FALLBACK_MODEL
        unknown = False
        level = _extras.get(c.url, 0)
        while True:
            payload = {"model": model, "messages": messages, "temperature": temperature, "max_tokens": c.max_tokens,
                       "stream": False, **{k: v for k, v in optional.items() if k in _EXTRAS[level]}}
            try:
                data = self._post("/chat/completions", payload)
                choice = (data.get("choices") or [{}])[0]
                content = (choice.get("message") or {}).get("content") or ""
                if not content.strip() and model != FALLBACK_MODEL:
                    raise _NoAnswer("empty reply")
                break
            except (_NoAnswer, _Busy) as e:
                if model == FALLBACK_MODEL:
                    raise
                log.warning("LLM API: %s from %r; using %r for this call", e, model, FALLBACK_MODEL)
                model = FALLBACK_MODEL
            except _NoModel:
                if model == FALLBACK_MODEL:
                    raise
                log.warning("LLM API does not know model %r; using %r", model, FALLBACK_MODEL)
                model, unknown = FALLBACK_MODEL, True
            except _BadSetting as e:
                # 422 means an unsupported setting or blocked text. The API says which with a code and field names;
                # without them, drop the optional settings one by one before giving up.
                sent = [k for k in _EXTRAS[level] if k in optional]
                blocked = bool(e.code and e.code != "validation_failed") or bool(e.fields and not set(e.fields) & set(sent))
                if blocked or not sent:
                    raise LLMRefused(str(e)) from e
                level += 1
        # Only a success teaches anything: a blocked text fails at every level.
        _extras[c.url] = level
        if unknown:
            _model_used[known] = FALLBACK_MODEL
        self.answered_by = data.get("model") or model
        if self.answered_by not in self.models_used:
            self.models_used.append(self.answered_by)
        u = data.get("usage") or {}
        return content, {"prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
                         "cut_off": choice.get("finish_reason") == "length"}

    def _think_param(self) -> Any:
        t = (self.config.think or "").lower()
        if self.config.model.startswith("gpt-oss") and t in ("low", "medium", "high"):
            return t
        if t in ("true", "false"):
            return t == "true"
        if t in ("low", "medium", "high"):
            return False  # non-gpt-oss models: keep thinking off for speed
        return None

    def _chat(self, messages: list[dict], fmt: dict | None = None, temperature: float = 0.2) -> tuple[str, dict]:
        if self.openai:
            return self._chat_openai(messages, fmt, temperature)
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": messages,
            "stream": False,
            "options": {"num_ctx": self.config.num_ctx, "temperature": temperature},
        }
        think = self._think_param()
        if think is not None:
            payload["think"] = think
        if fmt is not None:
            payload["format"] = fmt
        r = self._http.post("/api/chat", json=payload)
        r.raise_for_status()
        data = r.json()
        content = data.get("message", {}).get("content", "")
        usage = {"prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count")}
        return content, usage

    def _log(self, agent, job_id, inp, out, raw, status, error, attempts, started, usage) -> None:
        if not self.log_runs:
            return
        try:
            from app.db.models import AgentRun
            from app.db.session import session_scope

            with session_scope() as db:
                db.add(AgentRun(
                    agent=agent, job_id=job_id, model=self.answered_by or self.config.model, input=inp, output=out,
                    raw_text=raw[:20000] if raw else None, status=status, error=error, attempts=attempts,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"),
                ))
        except Exception:
            log.exception("could not write agent_run")
