"""News and regulator feeds (public RSS)."""
from __future__ import annotations

import calendar
import html
import logging
import re
from datetime import datetime, timezone
from urllib.parse import quote_plus

import feedparser

from app.providers import cache
from app.providers.http import FetchError, fetch_bytes

log = logging.getLogger(__name__)

GOOGLE_NEWS = "https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"

# Business news feeds (general; items are matched to tracked companies by name).
GENERAL_FEEDS = {
    "et_markets": "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
    "et_companies": "https://economictimes.indiatimes.com/news/company/rssfeeds/2143429.cms",
    "mint_markets": "https://www.livemint.com/rss/markets",
    "mint_companies": "https://www.livemint.com/rss/companies",
    "moneycontrol_business": "https://www.moneycontrol.com/rss/business.xml",
    "moneycontrol_latest": "https://www.moneycontrol.com/rss/latestnews.xml",
}

REGULATORY_FEEDS = {
    "sebi": "https://www.sebi.gov.in/sebirss.xml",
    "rbi": "https://www.rbi.org.in/pressreleases_rss.xml",
}

_TAG = re.compile(r"<[^>]+>")


def clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", text or ""))).strip()


def _published(e) -> str | None:
    t = e.get("published_parsed") or e.get("updated_parsed")
    if t:
        return datetime.fromtimestamp(calendar.timegm(t), tz=timezone.utc).isoformat()
    return None


def parse(content: bytes, feed: str, origin: str = "news") -> list[dict]:
    parsed = feedparser.parse(content)
    out = []
    for e in parsed.entries:
        title = clean(e.get("title"))
        publisher = None
        src = e.get("source")
        if isinstance(src, dict):
            publisher = src.get("title")
        if feed.startswith("gnews") and " - " in title:  # Google News: "Headline - Publisher"
            head, _, pub = title.rpartition(" - ")
            title, publisher = head.strip(), publisher or pub.strip()
        out.append({
            "url": e.get("link"),
            "title": title,
            "summary": clean(e.get("summary"))[:1000] or None,
            "publisher": publisher or parsed.feed.get("title"),
            "published_at": _published(e),
            "feed": feed,
            "origin": origin,
        })
    return [x for x in out if x["url"] and x["title"]]


@cache.cached("news:gnews", cache.TTL_NEWS)
def google_news(query: str, days: int = 7) -> list[dict]:
    q = quote_plus(f"{query} when:{days}d")
    try:
        return parse(fetch_bytes(GOOGLE_NEWS.format(q=q)), "gnews")
    except FetchError as e:
        log.warning("google news %r: %s", query, e)
        return []


def fetch_feed(name: str, url: str, origin: str) -> list[dict]:
    try:
        return parse(fetch_bytes(url), name, origin)
    except FetchError as e:
        log.warning("feed %s: %s", name, e)
        return []


def general_news() -> list[dict]:
    items: list[dict] = []
    for name, url in GENERAL_FEEDS.items():
        items += fetch_feed(name, url, "news")
    return items


def regulatory_news() -> list[dict]:
    items: list[dict] = []
    for name, url in REGULATORY_FEEDS.items():
        items += fetch_feed(name, url, "regulator")
    return items
