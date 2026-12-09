from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import CorporateEvent, NewsCluster, NewsItem
from app.db.session import get_db

router = APIRouter(prefix="/news", tags=["news"])


def cluster_dict(c: NewsCluster, items: list[NewsItem] | None = None) -> dict:
    d = {"id": c.id, "title": c.title, "symbols": c.symbols, "category": c.category, "severity": c.severity,
         "verification": c.verification, "summary": c.summary, "why_it_matters": c.why_it_matters,
         "first_seen": c.first_seen, "last_seen": c.last_seen, "classified": c.classified_at is not None}
    if items is not None:
        d["items"] = [{"id": i.id, "title": i.title, "url": i.url, "publisher": i.publisher, "origin": i.origin,
                       "published_at": i.published_at, "summary": i.summary} for i in items]
    return d


@router.get("")
def list_clusters(days: int = 7, severity: str | None = None, category: str | None = None,
                  verification: str | None = None, symbol: str | None = None, include_irrelevant: bool = False,
                  limit: int = 200, db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = select(NewsCluster).where(NewsCluster.last_seen >= since)
    if severity:
        stmt = stmt.where(NewsCluster.severity.in_(severity.split(",")))
    if category:
        stmt = stmt.where(NewsCluster.category.in_(category.split(",")))
    if verification:
        stmt = stmt.where(NewsCluster.verification.in_(verification.split(",")))
    if symbol:
        stmt = stmt.where(NewsCluster.symbols.contains([symbol.upper()]))
    if not include_irrelevant:
        stmt = stmt.where((NewsCluster.category.is_(None)) | (NewsCluster.category != "irrelevant"))
    clusters = db.scalars(stmt.order_by(NewsCluster.last_seen.desc()).limit(limit)).all()
    ids = [c.id for c in clusters]
    items: dict[int, list[NewsItem]] = {i: [] for i in ids}
    if ids:
        for it in db.scalars(select(NewsItem).where(NewsItem.cluster_id.in_(ids)).order_by(NewsItem.published_at.desc())):
            items[it.cluster_id].append(it)
    return [cluster_dict(c, items[c.id]) for c in clusters]


@router.get("/filings")
def filings(days: int = 3, symbol: str | None = None, event_type: str | None = None, limit: int = 300,
            db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = select(CorporateEvent).where(CorporateEvent.published_at >= since)
    if symbol:
        stmt = stmt.where(CorporateEvent.symbol == symbol.upper())
    if event_type:
        stmt = stmt.where(CorporateEvent.event_type == event_type)
    return [{"id": e.id, "symbol": e.symbol, "company": e.company_name, "type": e.event_type, "title": e.title,
             "description": e.description, "url": e.url, "event_date": e.event_date, "published_at": e.published_at}
            for e in db.scalars(stmt.order_by(CorporateEvent.published_at.desc()).limit(limit))]


@router.get("/{cid}")
def get_cluster(cid: int, db: Session = Depends(get_db)):
    c = db.get(NewsCluster, cid)
    if not c:
        raise HTTPException(404)
    return cluster_dict(c, db.scalars(select(NewsItem).where(NewsItem.cluster_id == cid)).all())
