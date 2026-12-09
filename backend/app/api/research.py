from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.metrics_catalog import catalog
from app.db.models import Company, Holding, ResearchJob, ResearchTemplate, Sector
from app.db.session import get_db
from app.llm.client import LLMClient, LLMError
from app.research.pipeline import entity_names
from app.research.spec import SECTION_DEFS, SECTION_ORDER, ResearchSpec, default_title, resolve_sections

router = APIRouter(prefix="/research", tags=["research"])


def job_dict(j: ResearchJob) -> dict:
    return {"id": j.id, "title": j.title, "spec": j.spec, "status": j.status, "progress": j.progress, "stage": j.stage,
            "log": j.log, "error": j.error, "report_id": j.report_id, "created_at": j.created_at,
            "finished_at": j.finished_at}


@router.get("/catalog")
def get_catalog():
    return {**catalog(), "sections": {k: {"title": v["title"], "agent": v["agent"]} for k, v in SECTION_DEFS.items()},
            "section_order": SECTION_ORDER}


class PlanIn(BaseModel):
    text: str


@router.post("/plan")
def plan(body: PlanIn, db: Session = Depends(get_db)):
    from app.agents.planner import plan as run_plan

    try:
        out = run_plan(LLMClient(), db, body.text)
    except LLMError as e:
        raise HTTPException(502, f"The AI planner failed: {e}")
    out["sections"] = resolve_sections(ResearchSpec(**out["spec"]))
    return out


@router.post("/sections")
def preview_sections(spec: ResearchSpec):
    return {"sections": [{"id": s, "title": SECTION_DEFS[s]["title"]} for s in resolve_sections(spec)]}


def _validate(spec: ResearchSpec, db: Session) -> None:
    t = spec.research_type
    if t == "portfolio":
        if not db.scalar(select(Holding.id).limit(1)):
            raise HTTPException(400, "Your portfolio is empty. Add holdings first.")
        return
    if not spec.entities:
        raise HTTPException(400, "Choose a company or sector.")
    if t == "sector":
        if len(spec.entities) != 1 or not db.get(Sector, spec.entities[0]):
            raise HTTPException(400, "Choose one known sector.")
        return
    for s in spec.entities:
        if not db.get(Company, s):
            raise HTTPException(400, f"Unknown NSE symbol: {s}")
    if t == "company" and len(spec.entities) != 1:
        raise HTTPException(400, "A company deep dive covers one company; use Competitor comparison for several.")
    if t == "comparison" and not 2 <= len(spec.entities) <= 6:
        raise HTTPException(400, "Compare between 2 and 6 companies.")


@router.post("/jobs")
def create_job(spec: ResearchSpec, db: Session = Depends(get_db)):
    from app.worker.tasks import research_gather

    _validate(spec, db)
    title = spec.title or default_title(spec, entity_names(db, spec))
    job = ResearchJob(spec=spec.model_dump(), title=title, status="queued", progress=0, stage="Queued", log=[])
    db.add(job)
    db.commit()
    research_gather.delay(job.id)
    return job_dict(job)


@router.get("/jobs")
def list_jobs(limit: int = 50, db: Session = Depends(get_db)):
    jobs = db.scalars(select(ResearchJob).order_by(ResearchJob.created_at.desc()).limit(limit)).all()
    return [job_dict(j) for j in jobs]


@router.get("/jobs/{job_id}")
def get_job(job_id: str, db: Session = Depends(get_db)):
    j = db.get(ResearchJob, job_id)
    if not j:
        raise HTTPException(404)
    return job_dict(j)


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: str, db: Session = Depends(get_db)):
    j = db.get(ResearchJob, job_id)
    if not j:
        raise HTTPException(404)
    return create_job(ResearchSpec(**j.spec), db)


# --------------------------------------------------------------------------- templates
class TemplateIn(BaseModel):
    name: str
    spec: ResearchSpec


@router.get("/templates")
def list_templates(db: Session = Depends(get_db)):
    return [{"id": t.id, "name": t.name, "spec": t.spec} for t in db.scalars(select(ResearchTemplate).order_by(ResearchTemplate.name))]


@router.post("/templates")
def save_template(body: TemplateIn, db: Session = Depends(get_db)):
    t = db.scalar(select(ResearchTemplate).where(ResearchTemplate.name == body.name))
    spec = body.spec.model_dump(exclude={"entities", "title"})
    if t:
        t.spec = spec
    else:
        t = ResearchTemplate(name=body.name, spec=spec)
        db.add(t)
    db.commit()
    return {"id": t.id, "name": t.name, "spec": t.spec}


@router.delete("/templates/{tid}")
def delete_template(tid: int, db: Session = Depends(get_db)):
    t = db.get(ResearchTemplate, tid)
    if t:
        db.delete(t)
        db.commit()
    return {"ok": True}
