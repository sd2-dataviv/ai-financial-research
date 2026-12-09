from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AgentRun
from app.db.session import get_db

router = APIRouter(prefix="/agents", tags=["agents"])

AGENTS = [
    {"id": "research_planner", "name": "Research Planner", "role": "Turns a research request into a structured plan."},
    {"id": "company_analyst", "name": "Company Analyst", "role": "Business, financial performance and management sections."},
    {"id": "sector_analyst", "name": "Sector Analyst", "role": "Industry, policy, competitors and outlook."},
    {"id": "fundamental_analyst", "name": "Fundamental Analyst", "role": "Returns, balance sheet, cash flow, valuation, scenarios."},
    {"id": "technical_analyst", "name": "Technical Analyst", "role": "Interprets computed indicators and levels."},
    {"id": "news_analyst", "name": "News Analyst", "role": "Classifies news and filings by importance and verification."},
    {"id": "risk_analyst", "name": "Risk Analyst", "role": "Business, financial, regulatory and governance risks."},
    {"id": "report_writer", "name": "Report Writer", "role": "Executive summary, conclusion and slide points."},
    {"id": "portfolio_agent", "name": "Portfolio Agent", "role": "Reviews holdings and allocation."},
    {"id": "daily_intelligence", "name": "Daily Intelligence Agent", "role": "Writes the evening monitoring brief."},
]


@router.get("")
def agents_overview(db: Session = Depends(get_db)):
    stats = {}
    rows = db.execute(select(AgentRun.agent, AgentRun.status, func.count(), func.avg(AgentRun.duration_ms),
                             func.max(AgentRun.created_at)).group_by(AgentRun.agent, AgentRun.status)).all()
    for agent, status, n, avg_ms, last in rows:
        key = agent.split(":")[0]
        s = stats.setdefault(key, {"runs": 0, "errors": 0, "avg_ms": 0, "last_run": None})
        s["avg_ms"] = int(((s["avg_ms"] * s["runs"]) + (avg_ms or 0) * n) / (s["runs"] + n)) if s["runs"] + n else 0
        s["runs"] += n
        s["errors"] += n if status == "error" else 0
        s["last_run"] = max(filter(None, [s["last_run"], last]), default=None)
    return [{**a, **stats.get(a["id"], {"runs": 0, "errors": 0, "avg_ms": 0, "last_run": None})} for a in AGENTS]


@router.get("/runs")
def list_runs(agent: str | None = None, job_id: str | None = None, status: str | None = None, limit: int = 100,
              db: Session = Depends(get_db)):
    stmt = select(AgentRun)
    if agent:
        stmt = stmt.where(AgentRun.agent.like(f"{agent}%"))
    if job_id:
        stmt = stmt.where(AgentRun.job_id == job_id)
    if status:
        stmt = stmt.where(AgentRun.status == status)
    return [{"id": r.id, "agent": r.agent, "job_id": r.job_id, "model": r.model, "status": r.status, "error": r.error,
             "attempts": r.attempts, "duration_ms": r.duration_ms, "prompt_tokens": r.prompt_tokens,
             "completion_tokens": r.completion_tokens, "created_at": r.created_at}
            for r in db.scalars(stmt.order_by(AgentRun.created_at.desc()).limit(limit))]


@router.get("/runs/{rid}")
def get_run(rid: int, db: Session = Depends(get_db)):
    r = db.get(AgentRun, rid)
    if not r:
        raise HTTPException(404)
    return {"id": r.id, "agent": r.agent, "job_id": r.job_id, "model": r.model, "status": r.status, "error": r.error,
            "attempts": r.attempts, "duration_ms": r.duration_ms, "input": r.input, "output": r.output,
            "raw_text": r.raw_text, "prompt_tokens": r.prompt_tokens, "completion_tokens": r.completion_tokens,
            "created_at": r.created_at}
