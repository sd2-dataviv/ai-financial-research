"""Runtime settings editable from the Settings / Automation pages, stored in `app_settings`."""
from __future__ import annotations

import copy
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AppSetting


def _defaults() -> dict[str, dict[str, Any]]:
    s = get_settings()
    return {
        "llm": s.llm_defaults(),
        # Times are IST (Asia/Kolkata), HH:MM, Monday-Friday.
        "schedule": {
            "premarket": {"enabled": True, "time": "08:30"},
            "intraday": {"enabled": True, "start": "09:15", "end": "15:30", "every_minutes": 15},
            "news": {"enabled": True, "every_minutes": 60},
            "postmarket": {"enabled": True, "time": "16:15"},
            "evening": {"enabled": True, "time": "19:00"},
        },
        "monitoring": {
            "move_sigma": 2.5,  # daily move larger than N standard deviations
            "volume_multiple": 2.0,  # volume vs 20-day average
            "gap_pct": 3.0,
            "rsi_high": 70,
            "rsi_low": 30,
            "event_days_ahead": 3,
            "news_lookback_days": 3,
            "cluster_similarity": 0.82,
            "cluster_min_similarity": 0.55,  # with shared distinctive words
            "cluster_word_overlap": 0.35,
        },
    }


DEFAULTS_KEYS = ("llm", "schedule", "monitoring")


def _merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def get_section(db: Session, key: str) -> dict:
    defaults = _defaults()[key]
    row = db.get(AppSetting, key)
    override = row.value if row else {}
    return effective_llm(defaults, override) if key == "llm" else _merge(defaults, override)


def _host(url) -> str:
    return urlsplit(str(url)).netloc


def effective_llm(defaults: dict, saved: dict) -> dict:
    """Saved LLM settings over the environment's. The environment's key (LLM_API_KEY) applies while none was saved,
    and only for the environment's own server."""
    out = _merge(defaults, saved)
    if not (saved or {}).get("api_key"):
        out["api_key"] = defaults.get("api_key", "") if _host(out["url"]) == _host(defaults["url"]) else ""
    return out


def public(key: str, section: dict) -> dict:
    """What may leave the server: the LLM API key is write-only, so only whether one is set is told."""
    if key != "llm":
        return section
    return {**{k: v for k, v in section.items() if k != "api_key"}, "api_key_set": bool(section.get("api_key"))}


def merge_llm(stored: dict, body: dict) -> dict:
    """LLM settings from the form over the stored ones. A blank key means "keep the stored key", but only for the
    same server: a key is never sent to an address it was not entered for."""
    body = {k: v for k, v in body.items() if k in stored and v is not None}
    if not str(body.get("api_key") or "").strip():
        same_host = _host(body.get("url") or stored["url"]) == _host(stored["url"])
        body["api_key"] = stored.get("api_key", "") if same_host else ""
    return {**stored, **body}


def get_all(db: Session) -> dict:
    return {k: public(k, get_section(db, k)) for k in DEFAULTS_KEYS}


def update_section(db: Session, key: str, value: dict) -> dict:
    if key not in DEFAULTS_KEYS:
        raise KeyError(key)
    row = db.get(AppSetting, key)
    if key == "llm":
        typed = str(value.get("api_key") or "").strip()
        value = merge_llm(get_section(db, key), value)
        if not typed and value["api_key"] and not (row and row.value.get("api_key")):
            value["api_key"] = ""  # it came from the environment: do not save a copy that would hide a later change
    merged = _merge(row.value if row else {}, value)
    if row:
        row.value = merged
    else:
        db.add(AppSetting(key=key, value=merged))
    db.commit()
    return get_section(db, key)
