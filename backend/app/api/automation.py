from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Alert, DailyReport, Holding, ResearchJob, ScheduleRun, WatchlistItem
from app.db.session import get_db
from app.monitoring.schedule import STAGES
from app.services import settings_store

router = APIRouter(tags=["automation"])

STAGE_INFO = {
    "premarket": "Before market open: exchange filings, overnight news, SEBI/RBI releases and upcoming events.",
    "intraday": "Market hours: delayed prices checked for unusual moves and volume.",
    "news": "Regular news and filing ingestion, de-duplication and AI classification.",
    "postmarket": "After the close: end-of-day prices, portfolio P&L, technical signals, shareholding changes.",
    "evening": "Evening: the Daily Intelligence Agent writes the portfolio brief.",
}


def run_dict(r: ScheduleRun) -> dict:
    return {"id": r.id, "stage": r.stage, "trigger": r.trigger, "status": r.status, "detail": r.detail,
            "started_at": r.started_at, "finished_at": r.finished_at}


@router.get("/automation")
def automation(db: Session = Depends(get_db)):
    sched = settings_store.get_section(db, "schedule")
    last = {}
    for st in STAGES:
        r = db.scalar(select(ScheduleRun).where(ScheduleRun.stage == st).order_by(ScheduleRun.started_at.desc()).limit(1))
        last[st] = run_dict(r) if r else None
    return {"stages": [{"id": st, "description": STAGE_INFO[st], "config": sched.get(st), "last_run": last[st]}
                       for st in STAGES],
            "monitoring": settings_store.get_section(db, "monitoring")}


@router.post("/automation/run/{stage}")
def run_now(stage: str, db: Session = Depends(get_db)):
    from app.worker.tasks import run_stage

    if stage not in STAGES:
        raise HTTPException(404)
    r = ScheduleRun(stage=stage, trigger="manual", status="queued")
    db.add(r)
    db.commit()
    run_stage.delay(stage, "manual", r.id)
    return run_dict(r)


@router.get("/automation/runs")
def runs(stage: str | None = None, limit: int = 100, db: Session = Depends(get_db)):
    stmt = select(ScheduleRun)
    if stage:
        stmt = stmt.where(ScheduleRun.stage == stage)
    return [run_dict(r) for r in db.scalars(stmt.order_by(ScheduleRun.started_at.desc()).limit(limit))]


@router.get("/daily-reports")
def daily_reports(limit: int = 30, db: Session = Depends(get_db)):
    return [{"id": d.id, "date": d.report_date, "created_at": d.created_at, "headline": d.content.get("brief", {}).get("headline"),
             "alert_counts": d.content.get("alert_counts")}
            for d in db.scalars(select(DailyReport).order_by(DailyReport.created_at.desc()).limit(limit))]


@router.get("/daily-reports/latest")
def latest_daily(db: Session = Depends(get_db)):
    d = db.scalar(select(DailyReport).order_by(DailyReport.created_at.desc()).limit(1))
    return {"id": d.id, "date": d.report_date, "created_at": d.created_at, **d.content} if d else None


@router.get("/daily-reports/{did}")
def daily_report(did: int, db: Session = Depends(get_db)):
    d = db.get(DailyReport, did)
    if not d:
        raise HTTPException(404)
    return {"id": d.id, "date": d.report_date, "created_at": d.created_at, **d.content}


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)):
    """Light summary (counts and latest items). The page also calls /portfolio and /market/overview."""
    since = datetime.now(timezone.utc) - timedelta(hours=24)
    counts = dict(db.execute(select(Alert.severity, func.count()).where(Alert.created_at >= since)
                             .group_by(Alert.severity)).all())
    unread = db.scalar(select(func.count()).select_from(Alert).where(Alert.is_read.is_(False)))
    alerts = db.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(8)).all()
    jobs = db.scalars(select(ResearchJob).order_by(ResearchJob.created_at.desc()).limit(6)).all()
    return {
        "alerts_24h": {"critical": counts.get("critical", 0), "important": counts.get("important", 0),
                       "informational": counts.get("informational", 0)},
        "unread_alerts": unread,
        "recent_alerts": [{"id": a.id, "symbol": a.symbol, "severity": a.severity, "title": a.title,
                           "created_at": a.created_at, "links": a.links} for a in alerts],
        "recent_jobs": [{"id": j.id, "title": j.title, "status": j.status, "progress": j.progress, "stage": j.stage,
                         "report_id": j.report_id, "created_at": j.created_at} for j in jobs],
        "holdings": db.scalar(select(func.count()).select_from(Holding)),
        "watchlist": db.scalar(select(func.count()).select_from(WatchlistItem)),
    }
