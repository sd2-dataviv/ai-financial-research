from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Company, Sector, SectorMember
from app.db.session import get_db
from app.providers import cache, market, symbols

router = APIRouter(tags=["sectors"])


@router.get("/sectors")
def list_sectors(db: Session = Depends(get_db)):
    counts = dict(db.execute(select(SectorMember.sector_slug, func.count()).group_by(SectorMember.sector_slug)).all())
    return [{"slug": s.slug, "name": s.name, "index_ticker": s.index_ticker, "source": s.source,
             "description": s.description, "members": counts.get(s.slug, 0)}
            for s in db.scalars(select(Sector).order_by(Sector.name))]


@router.get("/sectors/{slug}")
def sector_detail(slug: str, db: Session = Depends(get_db)):
    s = db.get(Sector, slug)
    if not s:
        raise HTTPException(404)
    members = symbols.sector_members(db, slug)
    quotes = market.get_quotes(members)
    names = {c.symbol: c.name for c in db.scalars(select(Company).where(Company.symbol.in_(members)))}
    rows = [{"symbol": m, "name": names.get(m, m), **quotes.get(m, {})} for m in members]
    idx = market.get_quotes([s.index_ticker]).get(s.index_ticker) if s.index_ticker else None
    return {"slug": s.slug, "name": s.name, "source": s.source, "description": s.description,
            "index_ticker": s.index_ticker, "index_quote": idx,
            "members": sorted(rows, key=lambda r: -(r.get("change_pct") or -999))}


class SectorIn(BaseModel):
    name: str
    symbols: list[str]
    description: str | None = None
    index_ticker: str | None = "^CRSLDX"


@router.post("/sectors")
def create_sector(body: SectorIn, db: Session = Depends(get_db)):
    slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-")
    if db.get(Sector, slug):
        raise HTTPException(409, "A sector with this name exists")
    return _save_custom(db, Sector(slug=slug, source="custom"), body)


@router.put("/sectors/{slug}")
def update_sector(slug: str, body: SectorIn, db: Session = Depends(get_db)):
    s = db.get(Sector, slug)
    if not s:
        raise HTTPException(404)
    if s.source != "custom":
        raise HTTPException(400, "Nifty sectors follow the official index; create a custom sector instead.")
    return _save_custom(db, s, body)


def _save_custom(db: Session, s: Sector, body: SectorIn):
    known = {c for (c,) in db.execute(select(Company.symbol).where(Company.symbol.in_([x.upper() for x in body.symbols])))}
    unknown = [x for x in body.symbols if x.upper() not in known]
    s.name, s.description, s.index_ticker = body.name, body.description, body.index_ticker
    db.add(s)
    db.flush()
    db.query(SectorMember).filter(SectorMember.sector_slug == s.slug).delete()
    for sym in sorted(known):
        db.add(SectorMember(sector_slug=s.slug, symbol=sym))
    db.commit()
    return {"slug": s.slug, "members": sorted(known), "unknown_symbols": unknown}


@router.delete("/sectors/{slug}")
def delete_sector(slug: str, db: Session = Depends(get_db)):
    s = db.get(Sector, slug)
    if s and s.source == "custom":
        db.delete(s)
        db.commit()
    return {"ok": True}


@router.get("/market/overview")
def market_overview(db: Session = Depends(get_db)):
    """Nifty 50, Nifty 500 and sector index snapshot for the dashboard (end-of-day/delayed)."""
    hit = cache.get("market:overview")
    if hit:
        return hit
    sectors = db.scalars(select(Sector).where(Sector.source == "nifty")).all()
    tickers = [symbols.BENCHMARK, symbols.BROAD_MARKET] + [s.index_ticker for s in sectors if s.index_ticker]
    q = market.get_quotes(tickers)
    out = {
        "indices": [{"ticker": symbols.BENCHMARK, "name": "Nifty 50", **q.get(symbols.BENCHMARK, {})},
                    {"ticker": symbols.BROAD_MARKET, "name": "Nifty 500", **q.get(symbols.BROAD_MARKET, {})}],
        "sectors": sorted([{"slug": s.slug, "name": s.name, "ticker": s.index_ticker, **q.get(s.index_ticker, {})}
                           for s in sectors if s.index_ticker in q], key=lambda x: -(x.get("change_pct") or 0)),
    }
    cache.set("market:overview", out, 900)
    return out
