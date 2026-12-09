"""Shared HTTP helper for public files and feeds (polite: identifies itself, retries with backoff)."""
from __future__ import annotations

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.config import get_settings

_client: httpx.Client | None = None


def client() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(
            headers={"User-Agent": get_settings().http_user_agent, "Accept": "*/*"},
            timeout=httpx.Timeout(30.0, connect=15.0),
            follow_redirects=True,
        )
    return _client


class FetchError(RuntimeError):
    pass


@retry(
    retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=15),
    reraise=True,
)
def _get(url: str) -> httpx.Response:
    r = client().get(url)
    if r.status_code >= 500 or r.status_code == 429:
        r.raise_for_status()
    return r


def fetch_bytes(url: str) -> bytes:
    try:
        r = _get(url)
    except httpx.HTTPError as e:
        raise FetchError(f"{url}: {e}") from e
    if r.status_code != 200:
        raise FetchError(f"{url}: HTTP {r.status_code}")
    return r.content


def fetch_text(url: str) -> str:
    return fetch_bytes(url).decode("utf-8", errors="replace")
