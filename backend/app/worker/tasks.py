"""Celery tasks. Research runs as gather (data) -> write (llm) -> render (render)."""
from __future__ import annotations

import logging
import time
import traceback

from app.db.session import session_scope
from app.worker.celery_app import celery

log = logging.getLogger(__name__)


def _fail(job_id: str, e: Exception) -> None:
    from app.research.pipeline import update_job

    with session_scope() as db:
        update_job(db, job_id, status="failed", stage="Failed", error=f"{e}\n{traceback.format_exc()[-1500:]}")


# --------------------------------------------------------------------------- research
@celery.task(name="app.worker.tasks.research_gather")
def research_gather(job_id: str):
    from app.research.pipeline import gather

    try:
        with session_scope() as db:
            snap_id = gather(db, job_id)
        research_write.delay(job_id, snap_id)
    except Exception as e:
        log.exception("gather %s", job_id)
        _fail(job_id, e)


@celery.task(name="app.worker.tasks.research_write")
def research_write(job_id: str, snapshot_id: int):
    from app.research.pipeline import write

    try:
        with session_scope() as db:
            report_id = write(db, job_id, snapshot_id)
        research_render.delay(job_id, report_id)
    except Exception as e:
        log.exception("write %s", job_id)
        _fail(job_id, e)


@celery.task(name="app.worker.tasks.research_render")
def research_render(job_id: str, report_id: str):
    from app.research.pipeline import render

    try:
        with session_scope() as db:
            render(db, job_id, report_id)
    except Exception as e:
        log.exception("render %s", job_id)
        _fail(job_id, e)


# --------------------------------------------------------------------------- monitoring
@celery.task(name="app.worker.tasks.tick")
def tick():
    """Every minute: start any monitoring stage whose scheduled time has arrived."""
    from app.monitoring.schedule import due_stages

    for stage, run_id in due_stages():
        run_stage.delay(stage, "schedule", run_id)


@celery.task(name="app.worker.tasks.run_stage")
def run_stage(stage: str, trigger: str = "manual", run_id: int | None = None):
    from app.monitoring.stages import run

    return run(stage, trigger, run_id)


@celery.task(name="app.worker.tasks.classify_news")
def classify_news(stage_run_id: int | None = None):
    """LLM queue: classify unclassified news clusters for tracked companies, then raise alerts."""
    from app.monitoring import alerts, news_pipeline

    # Work through the backlog for up to ~6 minutes, then re-queue at the back of the LLM queue so research jobs
    # waiting behind it are not starved (a first install can have a few hundred events to classify).
    started, n = time.monotonic(), 0
    while time.monotonic() - started < 360:
        k = news_pipeline.classify_pending()
        n += k
        if k == 0:
            break
    else:
        classify_news.apply_async(args=[stage_run_id], countdown=5)
    with session_scope() as db:
        alerts.evaluate(db)
    return n


@celery.task(name="app.worker.tasks.daily_intelligence")
def daily_intelligence(stage_run_id: int | None = None):
    from app.monitoring.daily import generate

    generate(stage_run_id)
