"""Small JSON cache in Redis (falls back to process memory when Redis is unavailable)."""
from __future__ import annotations

import functools
import hashlib
import json
import logging
import time
from typing import Any, Callable

from app.config import get_settings

log = logging.getLogger(__name__)

TTL_PRICES = 6 * 3600
TTL_FUNDAMENTALS = 7 * 24 * 3600
TTL_INFO = 24 * 3600
TTL_NEWS = 3600

_mem: dict[str, tuple[float, str]] = {}
_redis = None
_redis_failed = False


def _r():
    global _redis, _redis_failed
    if _redis is None and not _redis_failed:
        try:
            import redis

            _redis = redis.Redis.from_url(get_settings().redis_url, socket_connect_timeout=2)
            _redis.ping()
        except Exception:
            _redis_failed = True
            _redis = None
    return _redis


def get(key: str) -> Any | None:
    r = _r()
    try:
        raw = r.get(key) if r else None
    except Exception:
        raw = None
    if raw is None:
        hit = _mem.get(key)
        if hit and hit[0] > time.time():
            raw = hit[1]
    return json.loads(raw) if raw else None


def set(key: str, value: Any, ttl: int) -> None:  # noqa: A001 - module-level API
    raw = json.dumps(value, default=str)
    r = _r()
    try:
        if r:
            r.setex(key, ttl, raw)
            return
    except Exception:
        pass
    _mem[key] = (time.time() + ttl, raw)


def cached(prefix: str, ttl: int) -> Callable:
    """Cache a function returning JSON-serialisable data, keyed on its arguments."""

    def deco(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            force = kwargs.pop("force", False)
            key = prefix + ":" + hashlib.sha1(json.dumps([args, kwargs], default=str).encode()).hexdigest()
            if not force:
                hit = get(key)
                if hit is not None:
                    return hit
            value = fn(*args, **kwargs)
            if value is not None:
                set(key, value, ttl)
            return value

        return wrapper

    return deco
