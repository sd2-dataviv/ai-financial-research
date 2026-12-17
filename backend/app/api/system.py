from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db.models import Company, Sector
from app.db.session import get_db
from app.llm.client import LLMClient, LLMConfig
from app.providers import cache, symbols
from app.services import settings_store

router = APIRouter(tags=["system"])


@router.get("/health")
def health(db: Session = Depends(get_db)):
    out: dict = {}
    try:
        db.execute(text("select 1"))
        out["db"] = {"ok": True}
    except Exception as e:
        out["db"] = {"ok": False, "error": str(e)}
    r = cache._r()
    out["redis"] = {"ok": r is not None}
    c = settings_store.get_section(db, "llm")
    out["llm"] = LLMClient(LLMConfig.from_dict(c), log_runs=False).health()
    out["data"] = {
        "companies": db.scalar(select(func.count()).select_from(Company)),
        "sectors": db.scalar(select(func.count()).select_from(Sector)),
    }
    out["ok"] = all(v.get("ok", True) for v in out.values() if isinstance(v, dict))
    return out


@router.get("/settings")
def get_settings_all(db: Session = Depends(get_db)):
    return settings_store.get_all(db)


@router.put("/settings/{section}")
def put_settings(section: str, body: dict, db: Session = Depends(get_db)):
    try:
        return settings_store.public(section, settings_store.update_section(db, section, body))
    except KeyError:
        raise HTTPException(404, f"unknown settings section {section}")


@router.post("/settings/llm/test")
def test_llm(body: dict | None = None, db: Session = Depends(get_db)):
    """Check the LLM server and run a tiny prompt with the configured (or given) model."""
    c = settings_store.merge_llm(settings_store.get_section(db, "llm"), body or {})
    client = LLMClient(LLMConfig.from_dict(c), log_runs=False)
    h = client.health()
    if not h.get("model_available"):
        return {**h, "reply": None}
    try:
        reply = client.text("settings_test", "Reply with exactly: OK", "Connection test.")
    except Exception as e:
        return {**h, "ok": False, "error": str(e)}
    h = {**h, "reply": reply[:200], "answered_by": client.answered_by}
    if client.openai:
        try:
            client.embed(["connection test"])
            h["embed_model_available"] = True
        except Exception as e:
            h |= {"embed_model_available": False, "error": f"Embeddings: {e}"}
    return h


@router.post("/settings/refresh-reference-data")
def refresh_reference(db: Session = Depends(get_db)):
    n = symbols.refresh_companies(db)
    return {"companies": n, "sectors": symbols.refresh_sectors(db)}
