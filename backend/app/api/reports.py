from __future__ import annotations

import re
import shutil

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Report
from app.db.session import get_db

router = APIRouter(prefix="/reports", tags=["reports"])

MEDIA = {"pdf": "application/pdf",
         "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
         "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def summary(r: Report) -> dict:
    return {"id": r.id, "title": r.title, "entity": r.entity, "research_type": r.research_type,
            "created_at": r.created_at, "files": r.files, "flags": len(r.flags or []), "job_id": r.job_id,
            "sections": len(r.sections or [])}


@router.get("")
def list_reports(q: str | None = None, limit: int = 100, db: Session = Depends(get_db)):
    stmt = select(Report).order_by(Report.created_at.desc()).limit(limit)
    if q:
        stmt = stmt.where(Report.title.ilike(f"%{q}%"))
    return [summary(r) for r in db.scalars(stmt)]


@router.get("/{rid}")
def get_report(rid: str, db: Session = Depends(get_db)):
    r = db.get(Report, rid)
    if not r:
        raise HTTPException(404)
    return {**summary(r), "spec": r.spec, "sections": r.sections, "flags": r.flags, "sources": r.sources,
            "appendix": r.appendix, "model": r.model}


@router.get("/{rid}/html", response_class=HTMLResponse)
def report_html(rid: str, db: Session = Depends(get_db)):
    """The PDF's HTML (printable in the browser), with chart paths pointing at the file server."""
    from app.outputs.pdf_builder import render_html

    r = db.get(Report, rid)
    if not r:
        raise HTTPException(404)
    return re.sub(r'src="charts/', 'src="/api/files/charts/', render_html(r))


@router.get("/{rid}/download/{kind}")
def download(rid: str, kind: str, db: Session = Depends(get_db)):
    r = db.get(Report, rid)
    if not r or kind not in (r.files or {}):
        raise HTTPException(404, "file not available")
    path = get_settings().data_path / r.files[kind]
    safe = re.sub(r"[^A-Za-z0-9._ -]+", "", r.title).strip().replace(" ", "_")[:80] or "report"
    return FileResponse(path, media_type=MEDIA.get(kind), filename=f"{safe}.{kind}")


@router.post("/{rid}/render")
def rerender(rid: str, db: Session = Depends(get_db)):
    from app.worker.tasks import research_render

    r = db.get(Report, rid)
    if not r:
        raise HTTPException(404)
    research_render.delay(r.job_id, r.id)
    return {"queued": True}


@router.delete("/{rid}")
def delete_report(rid: str, db: Session = Depends(get_db)):
    r = db.get(Report, rid)
    if r:
        shutil.rmtree(get_settings().data_path / "reports" / r.id, ignore_errors=True)
        db.delete(r)
        db.commit()
    return {"ok": True}
