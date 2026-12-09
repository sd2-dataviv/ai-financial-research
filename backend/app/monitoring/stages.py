"""The four-stage daily monitoring workflow (plus the hourly news stage)."""
from __future__ import annotations

import logging
import traceback
from datetime import datetime, timezone

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import ScheduleRun, Signal
from app.db.session import inserted, session_scope
from app.monitoring import alerts, news_pipeline, signals
from app.monitoring.tracked import tracked_symbols
from app.providers import exchange, market
from app.services.settings_store import get_section

log = logging.getLogger(__name__)


def _store_signals(db: Session, symbol: str, sigs: list[dict]) -> int:
    n = 0
    for s in sigs:
        stmt = pg_insert(Signal).values(symbol=symbol, **s).on_conflict_do_update(
            constraint="uq_signal", set_={"message": s["message"], "detail": s["detail"], "severity": s["severity"]})
        n += inserted(db, stmt)
    db.commit()
    return n


def _news(db: Session, detail: dict) -> None:
    from app.worker.tasks import classify_news

    detail["filings"] = exchange.ingest(db)
    detail["news"] = news_pipeline.ingest(db)
    detail["clusters_created"] = news_pipeline.cluster_new(db)
    classify_news.delay()  # LLM queue; also re-evaluates alerts afterwards


def stage_premarket(db: Session, detail: dict) -> None:
    _news(db, detail)
    detail["alerts"] = alerts.evaluate(db)


def stage_news(db: Session, detail: dict) -> None:
    _news(db, detail)


def stage_intraday(db: Session, detail: dict) -> None:
    syms = tracked_symbols(db)
    cfg = get_section(db, "monitoring")
    bars = market.get_intraday(syms)
    count = 0
    for s in syms:
        daily = market.get_history(s, years=2)
        count += _store_signals(db, s, signals.intraday_signals(daily, bars.get(s), cfg))
    detail["symbols"], detail["signals"] = len(syms), count
    detail["alerts"] = alerts.evaluate(db)


def stage_postmarket(db: Session, detail: dict) -> None:
    syms = tracked_symbols(db)
    cfg = get_section(db, "monitoring")
    count = 0
    for s in syms:
        df = market.get_history(s, years=2, force=True)
        market.store_history(db, s, df)
        count += _store_signals(db, s, signals.daily_signals(df, cfg))
    detail["filings"] = exchange.ingest(db)  # results, shareholding and corporate actions filed during the day
    detail["symbols"], detail["signals"] = len(syms), count
    detail["alerts"] = alerts.evaluate(db)


def stage_evening(db: Session, detail: dict, run_id: int) -> None:
    from app.worker.tasks import daily_intelligence

    _news(db, detail)
    daily_intelligence.apply_async(args=[run_id], countdown=30)  # after the classification task queued above
    detail["queued"] = "daily_intelligence"


def run(stage: str, trigger: str = "manual", run_id: int | None = None) -> dict:
    with session_scope() as db:
        run_row = db.get(ScheduleRun, run_id) if run_id else None
        if run_row is None:
            run_row = ScheduleRun(stage=stage, trigger=trigger, status="running")
            db.add(run_row)
            db.flush()
        run_row.status, run_row.started_at = "running", datetime.now(timezone.utc)
        db.commit()
        rid = run_row.id
    detail: dict = {}
    status = "ok"
    try:
        with session_scope() as db:
            if stage == "premarket":
                stage_premarket(db, detail)
            elif stage == "news":
                stage_news(db, detail)
            elif stage == "intraday":
                stage_intraday(db, detail)
            elif stage == "postmarket":
                stage_postmarket(db, detail)
            elif stage == "evening":
                stage_evening(db, detail, rid)
            else:
                raise ValueError(f"unknown stage {stage}")
    except Exception as e:
        log.exception("stage %s failed", stage)
        status = "error"
        detail["error"] = f"{type(e).__name__}: {e}"
        detail["trace"] = traceback.format_exc()[-1500:]
    with session_scope() as db:
        r = db.get(ScheduleRun, rid)
        r.status, r.detail, r.finished_at = status, detail, datetime.now(timezone.utc)
    return {"run_id": rid, "status": status, **detail}
