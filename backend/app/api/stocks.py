from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import technicals as ta
from app.db.models import Company, CorporateEvent, NewsCluster, Shareholding
from app.db.session import get_db
from app.providers import market, symbols
from app.research import factsheet as fs
from app.research.tables import company_tables
from app.services.company_search import search_companies

router = APIRouter(prefix="/stocks", tags=["stocks"])


def _company(db: Session, symbol: str) -> Company:
    c = db.get(Company, symbol.upper())
    if not c:
        raise HTTPException(404, f"Unknown NSE symbol {symbol}")
    return c


@router.get("/search")
def search(q: str, limit: int = 10, db: Session = Depends(get_db)):
    return search_companies(db, q, limit)


@router.get("/{symbol}/analysis")
def analysis(symbol: str, years: int = 5, db: Session = Depends(get_db)):
    """Fundamental and technical analysis for the stock page (no LLM; computed live, cached)."""
    c = _company(db, symbol)
    src = fs.Sources()
    bench = fs._history(symbols.BENCHMARK, years)
    sector = symbols.sector_of(db, c.symbol)
    sector_hist = fs._history(sector.index_ticker, years) if sector and sector.index_ticker else None
    core, _ = fs.company_core(db, c.symbol, years, src, bench, sector_hist)
    core["shareholding"] = fs._shareholding(db, c.symbol, {})
    core["sector_context"] = {"slug": sector.slug, "name": sector.name} if sector else None
    core["tables"] = company_tables({**core, "events": [], "governance_events": []})
    core["sources"] = src.items
    return core


@router.get("/{symbol}/history")
def history(symbol: str, years: int = 2, db: Session = Depends(get_db)):
    """OHLCV + indicator series for the interactive chart."""
    sym = symbol.upper()
    if not sym.startswith("^"):
        _company(db, sym)
    df = market.get_history(sym, years=max(years, 1) + 1)
    if df.empty:
        return {"symbol": sym, "bars": []}
    ind = ta.compute_indicators(df)
    cutoff = df.index[-1] - pd.DateOffset(years=years)
    out = []
    for d, row in df[df.index >= cutoff].iterrows():
        i = ind.loc[d]

        def v(x):
            return None if pd.isna(x) else round(float(x), 2)

        out.append({"time": d.date().isoformat(), "open": v(row["open"]), "high": v(row["high"]), "low": v(row["low"]),
                    "close": v(row["close"]), "volume": int(row["volume"]) if not pd.isna(row["volume"]) else None,
                    "sma20": v(i["sma20"]), "sma50": v(i["sma50"]), "sma200": v(i["sma200"]),
                    "bb_upper": v(i["bb_upper"]), "bb_lower": v(i["bb_lower"]), "rsi14": v(i["rsi14"]),
                    "macd": v(i["macd"]), "signal": v(i["signal"]), "hist": v(i["hist"]), "vwap20": v(i["vwap20"])})
    return {"symbol": sym, "bars": out, "source": market.source_url(sym), "adjusted": True}


@router.get("/{symbol}/peers")
def peers(symbol: str, db: Session = Depends(get_db)):
    c = _company(db, symbol)
    src = fs.Sources()
    bench = fs._history(symbols.BENCHMARK, 3)
    core, _ = fs.company_core(db, c.symbol, 3, src, bench)
    cands, _ = fs._peer_candidates(db, c.symbol)
    top = [s for s, _ in fs._top_by_mcap(cands, 6)]
    matrix, _ = fs._peer_block(db, c.symbol, core, top, 3, src, bench, core["profile"]["is_bank"])
    return matrix


@router.get("/{symbol}/events")
def events(symbol: str, days: int = 180, db: Session = Depends(get_db)):
    c = _company(db, symbol)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    ev = db.scalars(select(CorporateEvent).where(CorporateEvent.symbol == c.symbol, CorporateEvent.published_at >= since)
                    .order_by(CorporateEvent.published_at.desc()).limit(100)).all()
    clusters = db.scalars(select(NewsCluster).where(NewsCluster.symbols.contains([c.symbol]))
                          .order_by(NewsCluster.last_seen.desc()).limit(50)).all()
    sh = db.scalars(select(Shareholding).where(Shareholding.symbol == c.symbol).order_by(Shareholding.as_of)).all()
    return {
        "filings": [{"id": e.id, "type": e.event_type, "title": e.title, "description": e.description, "url": e.url,
                     "event_date": e.event_date, "published_at": e.published_at} for e in ev],
        "news": [{"id": n.id, "title": n.title, "summary": n.summary, "severity": n.severity, "category": n.category,
                  "verification": n.verification, "why_it_matters": n.why_it_matters, "last_seen": n.last_seen}
                 for n in clusters],
        "shareholding": [{"as_of": s.as_of, "promoter_pct": s.promoter_pct, "public_pct": s.public_pct} for s in sh],
    }


@router.get("/{symbol}")
def profile(symbol: str, db: Session = Depends(get_db)):
    c = _company(db, symbol)
    info = market.fetch_info(c.symbol)
    q = market.get_quotes([c.symbol]).get(c.symbol, {})
    sector = symbols.sector_of(db, c.symbol)
    return {"symbol": c.symbol, "name": c.name, "isin": c.isin, "nifty_sector": c.sector,
            "sector_index": {"slug": sector.slug, "name": sector.name} if sector else None,
            "industry": info.get("industry"), "website": info.get("website"),
            "summary": info.get("longBusinessSummary"), "quote": q, "market_cap_cr":
                round(info["marketCap"] / 1e7, 0) if info.get("marketCap") else None}
