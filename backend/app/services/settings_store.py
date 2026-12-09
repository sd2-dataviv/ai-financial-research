"""Runtime settings editable from the Settings / Automation pages, stored in `app_settings`."""
from __future__ import annotations

import copy
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AppSetting


def _defaults() -> dict[str, dict[str, Any]]:
    s = get_settings()
    return {
        "llm": {
            "url": s.ollama_url,
            "model": s.ollama_model,
            "embed_model": s.ollama_embed_model,
            "num_ctx": s.ollama_num_ctx,
            "think": s.ollama_think,
        },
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
    return _merge(defaults, row.value if row else {})


def get_all(db: Session) -> dict:
    return {k: get_section(db, k) for k in DEFAULTS_KEYS}


def update_section(db: Session, key: str, value: dict) -> dict:
    if key not in DEFAULTS_KEYS:
        raise KeyError(key)
    row = db.get(AppSetting, key)
    merged = _merge(row.value if row else {}, value)
    if row:
        row.value = merged
    else:
        db.add(AppSetting(key=key, value=merged))
    db.commit()
    return get_section(db, key)
