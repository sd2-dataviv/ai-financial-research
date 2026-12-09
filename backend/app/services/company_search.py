"""Resolve free text ("HDFC Bank", "tcs", "Reliance Industries Ltd") to NSE symbols and sector slugs."""
from __future__ import annotations

from rapidfuzz import fuzz, process
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Company, Sector
from app.providers.names import normalize

# common shorthand -> NSE symbol
SHORTHAND = {
    "sbi": "SBIN", "state bank": "SBIN", "l&t": "LT", "larsen": "LT", "hul": "HINDUNILVR", "m&m": "M&M",
    "mahindra": "M&M", "bajaj finance": "BAJFINANCE", "airtel": "BHARTIARTL", "bharti airtel": "BHARTIARTL",
    "maruti": "MARUTI", "kotak": "KOTAKBANK", "kotak bank": "KOTAKBANK", "icici": "ICICIBANK", "hdfc": "HDFCBANK",
    "axis": "AXISBANK", "infy": "INFY", "hcl": "HCLTECH", "ongc": "ONGC", "ntpc": "NTPC", "hal": "HAL", "bel": "BEL",
}

SECTOR_SYNONYMS = {
    "banks": "banking", "bank": "banking", "banking": "banking", "psu bank": "psu-banks", "psu banks": "psu-banks",
    "it": "it", "information technology": "it", "software": "it", "tech": "it",
    "auto": "auto", "automobile": "auto", "automobiles": "auto", "automotive": "auto",
    "pharma": "pharma", "pharmaceutical": "pharma", "pharmaceuticals": "pharma",
    "healthcare": "healthcare", "hospitals": "healthcare",
    "fmcg": "fmcg", "consumer staples": "fmcg",
    "energy": "energy", "power": "energy", "renewable energy": "energy", "renewables": "energy",
    "oil and gas": "oil-gas", "oil & gas": "oil-gas", "oil": "oil-gas",
    "infrastructure": "infrastructure", "infra": "infrastructure",
    "metal": "metals", "metals": "metals", "steel": "metals", "mining": "metals",
    "realty": "realty", "real estate": "realty",
    "media": "media", "consumer durables": "consumer-durables",
    "financial services": "financial-services", "nbfc": "financial-services", "finance": "financial-services",
    "defence": "defence", "defense": "defence", "pse": "pse", "psu": "pse", "cpse": "cpse",
}


def search_companies(db: Session, query: str, limit: int = 10) -> list[dict]:
    q = query.strip()
    if not q:
        return []
    rows = db.execute(select(Company.symbol, Company.name, Company.sector, Company.in_nifty500)).all()
    by_symbol = {r.symbol: r for r in rows}
    results: dict[str, float] = {}

    up = q.upper().replace(".NS", "").replace(".BO", "")
    if up in by_symbol:
        results[up] = 200
    sh = SHORTHAND.get(q.lower())
    if sh and sh in by_symbol:
        results[sh] = 190

    norm_q = normalize(q)
    choices = {r.symbol: normalize(r.name) for r in rows}
    for _name, score, sym in process.extract(norm_q, choices, scorer=fuzz.WRatio, limit=limit * 3):  # dict -> (choice, score, key)
        boost = 5 if by_symbol[sym].in_nifty500 else 0  # prefer liquid large/mid caps on ties
        if choices[sym].startswith(norm_q):
            boost += 10
        results[sym] = max(results.get(sym, 0), score + boost)

    ordered = sorted(results.items(), key=lambda kv: -kv[1])[:limit]
    return [{"symbol": s, "name": by_symbol[s].name, "sector": by_symbol[s].sector, "score": round(sc, 1)}
            for s, sc in ordered]


def resolve_company(db: Session, text: str, min_score: float = 85) -> dict | None:
    hits = search_companies(db, text, limit=1)
    return hits[0] if hits and hits[0]["score"] >= min_score else None


def resolve_sector(db: Session, text: str) -> Sector | None:
    t = text.lower().strip()
    t = t.replace(" sector", "").replace(" industry", "").strip()
    slug = SECTOR_SYNONYMS.get(t)
    if slug:
        return db.get(Sector, slug)
    sectors = db.scalars(select(Sector)).all()
    best = process.extractOne(t, {s.slug: s.name.lower() for s in sectors}, scorer=fuzz.WRatio)
    if best and best[1] >= 80:
        return db.get(Sector, best[2])
    return None
