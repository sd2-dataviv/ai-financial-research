"""NSE corporate filings from NSE's official public RSS feeds (nsearchives.nseindia.com/content/RSS).

The feeds are rolling windows (roughly the last day or two), so they are polled regularly and
accumulated in `corporate_events`. Shareholding-pattern items also populate `shareholding`.
"""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

import feedparser
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import Company, CorporateEvent, Shareholding
from app.providers.http import FetchError, fetch_bytes
from app.providers.names import normalize
from app.db.session import inserted

log = logging.getLogger(__name__)
IST = ZoneInfo("Asia/Kolkata")
RSS_BASE = "https://nsearchives.nseindia.com/content/RSS/{}.xml"

FEEDS = {
    "announcement": "Online_announcements",
    "corporate_action": "Corporate_action",
    "board_meeting": "Board_Meetings",
    "financial_result": "Financial_Results",
    "insider_trading": "Insider_Trading",
    "shareholding": "Shareholding_Pattern",
}

_DATE_RE = re.compile(r"(\d{1,2}-[A-Za-z]{3}-\d{4})")


def _parse_dt(s: str | None) -> datetime | None:
    if not s:
        return None
    s = s.strip()
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y %H:%M", "%a, %d %b %Y %H:%M:%S %z"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt if dt.tzinfo else dt.replace(tzinfo=IST)
        except ValueError:
            continue
    return None


def _parse_d(s: str | None) -> date | None:
    if not s:
        return None
    m = _DATE_RE.search(s)
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1), "%d-%b-%Y").date()
    except ValueError:
        return None


def parse_fields(description: str) -> dict[str, str]:
    """'SERIES:EQ |PURPOSE:INTERIM DIVIDEND |RECORD DATE:11-Dec-2026' -> {'SERIES': 'EQ', ...}"""
    fields: dict[str, str] = {}
    for part in description.split("|"):
        if ":" in part:
            k, v = part.split(":", 1)
            k = k.strip().upper()
            if k and len(k) <= 40:
                fields[k] = v.strip()
    return fields


def parse_feed(event_type: str, content: bytes) -> list[dict]:
    feed = feedparser.parse(content)
    items = []
    for e in feed.entries:
        title = (e.get("title") or "").strip()
        desc = (e.get("description") or e.get("summary") or "").strip()
        fields = parse_fields(desc)
        company = title.split(" - ")[0].strip() if event_type == "corporate_action" else title
        event_date = None
        if event_type == "board_meeting":
            event_date = _parse_d(fields.get("MEETING DATE") or desc)
        elif event_type == "corporate_action":
            event_date = _parse_d(title) or _parse_d(fields.get("RECORD DATE"))
        elif event_type == "shareholding":
            event_date = _parse_d(fields.get("AS ON DATE"))
        subject = fields.get("SUBJECT") or fields.get("PURPOSE")
        items.append({
            "event_type": event_type,
            "company_name": company,
            "title": f"{company}: {subject}" if subject else title,
            "description": desc,
            "event_date": event_date,
            "published_at": _parse_dt(e.get("published")),
            "url": e.get("link") or None,
            "fields": fields,
        })
    return items


def _name_index(db: Session) -> dict[str, str]:
    return {normalize(name): sym for sym, name in db.execute(select(Company.symbol, Company.name))}


def _num(s: str | None) -> float | None:
    try:
        return float(s) if s not in (None, "", "-") else None
    except ValueError:
        return None


def ingest(db: Session, event_types: list[str] | None = None) -> dict[str, int]:
    """Fetch the NSE feeds and store new events. Returns new-event counts per type."""
    names = _name_index(db)
    counts: dict[str, int] = {}
    for event_type, feed_name in FEEDS.items():
        if event_types and event_type not in event_types:
            continue
        try:
            content = fetch_bytes(RSS_BASE.format(feed_name))
        except FetchError as e:
            log.warning("NSE feed %s: %s", feed_name, e)
            counts[event_type] = -1
            continue
        new = 0
        for it in parse_feed(event_type, content):
            symbol = names.get(normalize(it["company_name"]))
            key = hashlib.sha1(
                f"{event_type}|{it['title']}|{it['description']}|{it['published_at']}".encode()
            ).hexdigest()
            stmt = pg_insert(CorporateEvent).values(
                dedupe_key=key, symbol=symbol, company_name=it["company_name"], event_type=event_type,
                title=it["title"], description=it["description"], event_date=it["event_date"],
                published_at=it["published_at"], url=it["url"], source="nse_rss",
                raw={"fields": it["fields"], "feed": feed_name},
            ).on_conflict_do_nothing(index_elements=["dedupe_key"])
            new += inserted(db, stmt)
            if event_type == "shareholding" and symbol and it["event_date"]:
                f = it["fields"]
                sh = pg_insert(Shareholding).values(
                    symbol=symbol, as_of=it["event_date"], promoter_pct=_num(f.get("PR_AND_PRGRP")),
                    public_pct=_num(f.get("PUBLIC_VAL")), source="nse_rss",
                ).on_conflict_do_nothing(constraint="uq_shareholding")
                db.execute(sh)
        db.commit()
        counts[event_type] = new
    return counts
