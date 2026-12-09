"""Decide which monitoring stages are due (called every minute by Celery beat).

Stages (IST):
  premarket   08:30 Mon-Fri  filings, news, regulator releases, upcoming events
  intraday    every N min between 09:15 and 15:30 Mon-Fri  delayed prices, unusual moves/volume
  news        every N min, 07:00-22:00 daily  filings + news ingestion and classification
  postmarket  16:15 Mon-Fri  end-of-day prices, P&L, technical signals, shareholding changes
  evening     19:00 Mon-Fri  Daily Intelligence report
A stage is queued by inserting a `schedule_runs` row first, so a busy queue never causes duplicates.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ScheduleRun
from app.db.session import session_scope
from app.services.settings_store import get_section

IST = ZoneInfo("Asia/Kolkata")
STAGES = ("premarket", "intraday", "news", "postmarket", "evening")
NEWS_WINDOW = (time(7, 0), time(22, 0))


def _t(s: str) -> time:
    h, m = s.split(":")
    return time(int(h), int(m))


def _last_run(db: Session, stage: str) -> datetime | None:
    return db.scalar(select(ScheduleRun.started_at).where(ScheduleRun.stage == stage, ScheduleRun.trigger == "schedule")
                     .order_by(ScheduleRun.started_at.desc()).limit(1))


def is_due(stage: str, cfg: dict, now_ist: datetime, last: datetime | None) -> bool:
    if not cfg.get("enabled", True):
        return False
    weekday = now_ist.weekday() < 5
    last_ist = last.astimezone(IST) if last else None
    if stage in ("premarket", "postmarket", "evening"):
        if not weekday or now_ist.time() < _t(cfg["time"]):
            return False
        # once per day, and not if the slot passed more than 3 hours ago (e.g. machine was off)
        slot = datetime.combine(now_ist.date(), _t(cfg["time"]), IST)
        if now_ist - slot > timedelta(hours=3):
            return False
        return last_ist is None or last_ist.date() < now_ist.date()
    every = timedelta(minutes=int(cfg.get("every_minutes", 15)))
    if stage == "intraday":
        if not weekday or not (_t(cfg["start"]) <= now_ist.time() <= _t(cfg["end"])):
            return False
    elif stage == "news":
        if not (NEWS_WINDOW[0] <= now_ist.time() <= NEWS_WINDOW[1]):
            return False
    return last_ist is None or now_ist - last_ist >= every - timedelta(seconds=30)


def due_stages(now: datetime | None = None) -> list[tuple[str, int]]:
    now_ist = (now or datetime.now(timezone.utc)).astimezone(IST)
    out = []
    with session_scope() as db:
        sched = get_section(db, "schedule")
        for stage in STAGES:
            if is_due(stage, sched.get(stage, {}), now_ist, _last_run(db, stage)):
                run = ScheduleRun(stage=stage, trigger="schedule", status="queued")
                db.add(run)
                db.flush()
                out.append((stage, run.id))
    return out
