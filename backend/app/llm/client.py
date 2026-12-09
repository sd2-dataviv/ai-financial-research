"""Ollama client used by every agent.

- `structured()` asks for JSON constrained by a Pydantic model's schema (Ollama `format`),
  validates it, and retries with the validation error if the model drifts.
- Every call is written to `agent_runs` for the AI Agents audit page.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    pass


@dataclass
class LLMConfig:
    url: str
    model: str
    embed_model: str
    num_ctx: int
    think: str

    @classmethod
    def from_env(cls) -> "LLMConfig":
        s = get_settings()
        return cls(s.ollama_url, s.ollama_model, s.ollama_embed_model, s.ollama_num_ctx, s.ollama_think)

    @classmethod
    def load(cls) -> "LLMConfig":
        """Runtime settings from the DB when available, else environment."""
        try:
            from app.db.session import session_scope
            from app.services.settings_store import get_section

            with session_scope() as db:
                c = get_section(db, "llm")
            return cls(c["url"], c["model"], c["embed_model"], int(c["num_ctx"]), str(c["think"]))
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
        self._http = httpx.Client(base_url=self.config.url, timeout=get_settings().ollama_timeout_s)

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
                messages = messages[:2] + [
                    {"role": "assistant", "content": raw},
                    {"role": "user", "content": f"{last_err}\nReturn only corrected JSON that matches the schema."},
                ]
            except httpx.HTTPError as e:
                last_err = f"Ollama request failed: {e}"
                time.sleep(2 * attempt)
        self._log(agent, job_id, {"system": system, "user": user}, None, raw, "error", last_err, retries + 1,
                  started, usage)
        raise LLMError(f"{agent}: {last_err}")

    def text(self, agent: str, system: str, user: str, job_id: str | None = None, temperature: float = 0.3) -> str:
        started = time.monotonic()
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        try:
            raw, usage = self._chat(messages, temperature=temperature)
        except httpx.HTTPError as e:
            self._log(agent, job_id, {"system": system, "user": user}, None, "", "error", str(e), 1, started, {})
            raise LLMError(f"{agent}: {e}") from e
        self._log(agent, job_id, {"system": system, "user": user}, {"text": raw}, raw, "ok", None, 1, started, usage)
        return raw.strip()

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        r = self._http.post("/api/embed", json={"model": self.config.embed_model, "input": texts})
        r.raise_for_status()
        return r.json()["embeddings"]

    def health(self) -> dict:
        try:
            r = self._http.get("/api/tags", timeout=10)
            r.raise_for_status()
            names = [m["name"] for m in r.json().get("models", [])]
            return {
                "ok": self.config.model in names,
                "url": self.config.url,
                "model": self.config.model,
                "model_available": self.config.model in names,
                "embed_model_available": any(n.split(":")[0] == self.config.embed_model.split(":")[0] for n in names),
                "models": names,
            }
        except httpx.HTTPError as e:
            return {"ok": False, "url": self.config.url, "model": self.config.model, "error": str(e)}

    # ------------------------------------------------------------------ internals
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
                    agent=agent, job_id=job_id, model=self.config.model, input=inp, output=out,
                    raw_text=raw[:20000] if raw else None, status=status, error=error, attempts=attempts,
                    duration_ms=int((time.monotonic() - started) * 1000),
                    prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"),
                ))
        except Exception:
            log.exception("could not write agent_run")
