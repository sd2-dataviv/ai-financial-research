"""Build the FactSheet: every number the report may use, computed in Python, with sources and dates.

Returns (facts: JSON-able dict, frames: DataFrames for charts and the Excel workbook).
"""
from __future__ import annotations

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import fundamentals as fa
from app.analytics import peers as pa
from app.analytics import scenario as sc
from app.analytics import technicals as ta
from app.analytics.portfolio import valuate
from app.db.models import Company, CorporateEvent, Holding, Sector, Shareholding
from app.providers import market, news, symbols
from app.providers.names import short_name

log = logging.getLogger(__name__)

GOVERNANCE_KEYWORDS = re.compile(
    r"resign|appoint|cessation|auditor|director|key managerial|kmp|chief executive|ceo|cfo|managing director|"
    r"pledge|encumbr|insider|sebi|penalt|show cause|investigation|litigation|fraud|default|forensic|"
    r"related party|whistle", re.IGNORECASE)

REGULATORY_SECTOR_KEYWORDS = {
    "banking": ["bank", "rbi", "credit", "deposit", "lending"],
    "psu-banks": ["bank", "rbi", "credit", "deposit", "lending"],
    "financial-services": ["nbfc", "rbi", "lending", "insurance", "mutual fund", "broker", "credit"],
    "it": ["technology", "data", "digital", "software"],
    "pharma": ["drug", "pharma", "health", "medical"],
    "healthcare": ["health", "hospital", "medical", "drug"],
}


class Sources:
    """Registry of cited sources; report text and tables refer to them by number."""

    def __init__(self):
        self.items: list[dict] = []
        self._by_url: dict[str, int] = {}
        self._lock = threading.Lock()  # peers are fetched in parallel threads

    def add(self, title: str, url: str | None, kind: str, as_of: str | None = None, publisher: str | None = None) -> int:
        key = url or title
        with self._lock:
            if key in self._by_url:
                return self._by_url[key]
            sid = len(self.items) + 1
            self.items.append({"id": sid, "title": title, "url": url, "kind": kind, "as_of": as_of,
                               "publisher": publisher,
                               "accessed": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")})
            self._by_url[key] = sid
            return sid


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _is_bank(info: dict, company: Company | None) -> bool:
    ind = (info.get("industry") or "").lower()
    return ind.startswith("banks") or (company is not None and (company.sector or "").startswith("Financial")
                                       and "bank" in company.name.lower())


def _history(symbol: str, years: int) -> pd.DataFrame:
    try:
        return market.get_history(symbol, years=max(years, 2) + 1)  # +1y so N-year returns have a start point
    except Exception as e:
        log.warning("history %s: %s", symbol, e)
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])


def _safe(fn, *a, default=None, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:
        log.warning("%s%s failed: %s", getattr(fn, "__name__", fn), a, e)
        return default


def _events(db: Session, symbol: str, days: int = 365, limit: int = 60) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = db.scalars(
        select(CorporateEvent).where(CorporateEvent.symbol == symbol, CorporateEvent.published_at >= since)
        .order_by(CorporateEvent.published_at.desc()).limit(limit)
    ).all()
    return [{"type": e.event_type, "title": e.title, "description": (e.description or "")[:400],
             "event_date": e.event_date.isoformat() if e.event_date else None,
             "published_at": e.published_at.isoformat() if e.published_at else None, "url": e.url,
             "verification": "verified", "source": "NSE filing"} for e in rows]


def _shareholding(db: Session, symbol: str, info: dict) -> dict:
    rows = db.scalars(select(Shareholding).where(Shareholding.symbol == symbol).order_by(Shareholding.as_of)).all()
    hist = [{"as_of": r.as_of.isoformat(), "promoter_pct": r.promoter_pct, "public_pct": r.public_pct,
             "fii_pct": r.fii_pct, "dii_pct": r.dii_pct, "pledge_pct": r.pledge_pct, "source": r.source} for r in rows]
    out = {"history": hist}
    if info.get("heldPercentInsiders") is not None:
        out["yahoo_snapshot"] = {
            "insiders_promoters_pct": round(info["heldPercentInsiders"] * 100, 2),
            "institutions_pct": round(info["heldPercentInstitutions"] * 100, 2)
            if info.get("heldPercentInstitutions") is not None else None,
            "note": "Yahoo Finance holder breakdown; insiders approximates promoter group.",
        }
    if len(hist) >= 2 and hist[-1]["promoter_pct"] is not None and hist[-2]["promoter_pct"] is not None:
        out["promoter_change_pct_points"] = round(hist[-1]["promoter_pct"] - hist[-2]["promoter_pct"], 2)
    out["available"] = bool(hist) or "yahoo_snapshot" in out
    return out


def _company_news(name: str, days: int, limit: int, src: Sources) -> list[dict]:
    items = _safe(news.google_news, f'"{short_name(name)}"', days, default=[]) or []
    items = sorted(items, key=lambda x: x.get("published_at") or "", reverse=True)[:limit]
    for it in items:
        it["source_id"] = src.add(it["title"], it["url"], "news", (it.get("published_at") or "")[:10],
                                  it.get("publisher"))
        it["verification"] = "reported"
    return items


# --------------------------------------------------------------------------- company
def company_core(db: Session, symbol: str, years: int, src: Sources, bench: pd.DataFrame | None,
                 sector_index: pd.DataFrame | None = None) -> tuple[dict, pd.DataFrame]:
    """Profile, fundamentals and technicals for one company (no peers/news)."""
    company = db.get(Company, symbol)
    info = _safe(market.fetch_info, symbol, default={}) or {}
    statements = _safe(market.fetch_statements, symbol, default={}) or {}
    hist = _history(symbol, years)
    if not hist.empty:
        _safe(market.store_history, db, symbol, hist)
    if statements:
        _safe(market.store_statements, db, symbol, statements)
    price = float(hist["close"].iloc[-1]) if not hist.empty else info.get("currentPrice")
    is_bank = _is_bank(info, company)
    fund = fa.analyze(statements, info, price, is_bank=is_bank) if statements else {"available": False,
                                                                                    "reason": "no statements"}
    tech = ta.summarize(hist, bench=bench, sector=sector_index) if not hist.empty else {"available": False}

    src.add(f"Yahoo Finance quote and profile: {symbol}", market.source_url(symbol), "market_data",
            tech.get("as_of"))
    if fund.get("available"):
        src.add(f"Yahoo Finance financial statements: {symbol}", statements.get("source_url"), "financials",
                fund["coverage"]["last"])

    name = company.name if company else info.get("longName", symbol)
    profile = {
        "symbol": symbol, "name": name, "short_name": short_name(name),
        "isin": company.isin if company else None,
        "listing_date": company.listing_date.isoformat() if company and company.listing_date else None,
        "nifty_sector": company.sector if company else None,
        "sector": info.get("sector"), "industry": info.get("industry"),
        "website": info.get("website"), "employees": info.get("fullTimeEmployees"),
        "business_summary": info.get("longBusinessSummary"),
        "officers": info.get("companyOfficers", []),
        "is_bank": is_bank,
        "exchange_url": f"https://www.nseindia.com/get-quotes/equity?symbol={symbol}",
    }
    return {"profile": profile, "fundamentals": fund, "technicals": tech, "info_fetched_at": info.get("fetched_at")}, hist


def _peer_candidates(db: Session, symbol: str) -> tuple[list[str], Sector | None]:
    sector = symbols.sector_of(db, symbol)
    if sector:
        return [m for m in symbols.sector_members(db, sector.slug) if m != symbol], sector
    company = db.get(Company, symbol)
    if company and company.sector:
        rows = db.scalars(select(Company.symbol).where(Company.sector == company.sector, Company.in_nifty500,
                                                       Company.symbol != symbol).limit(25)).all()
        return list(rows), None
    return [], None


def _top_by_mcap(cands: list[str], n: int) -> list[tuple[str, dict]]:
    with ThreadPoolExecutor(max_workers=6) as ex:
        infos = list(ex.map(lambda s: (s, _safe(market.fetch_info, s, default={}) or {}), cands))
    infos = [x for x in infos if x[1].get("marketCap")]
    return sorted(infos, key=lambda x: -x[1]["marketCap"])[:n]


def _peer_block(db: Session, focus_symbol: str | None, focus_core: dict | None, peer_symbols: list[str],
                years: int, src: Sources, bench: pd.DataFrame | None, is_bank: bool) -> tuple[dict, dict]:
    rows, cores = [], {}
    if focus_symbol and focus_core:
        rows.append(pa.peer_row(focus_symbol, focus_core["profile"]["name"], focus_core["fundamentals"],
                                focus_core["technicals"]))

    def one(sym):
        s = db_local()
        try:
            core, _ = company_core(s, sym, min(years, 3), src, bench)
        finally:
            s.close()
        return sym, core

    # yfinance calls are I/O-bound; DB writes use one session per thread.
    with ThreadPoolExecutor(max_workers=4) as ex:
        for sym, core in ex.map(lambda s: _safe(one, s, default=(s, None)), peer_symbols):
            if core:
                cores[sym] = core
                rows.append(pa.peer_row(sym, core["profile"]["name"], core["fundamentals"], core["technicals"]))
    return pa.build_matrix(rows, focus=focus_symbol, is_bank=is_bank), cores


def db_local() -> Session:
    from app.db.session import SessionLocal

    return SessionLocal()


def _bench(src: Sources, years: int) -> pd.DataFrame:
    b = _history(symbols.BENCHMARK, years)
    src.add("Nifty 50 index (Yahoo Finance ^NSEI)", market.source_url(symbols.BENCHMARK), "market_data")
    return b


def build_company(db: Session, symbol: str, years: int, params: list[str], light: bool = False,
                  src: Sources | None = None) -> tuple[dict, dict]:
    src = src or Sources()
    bench = _bench(src, years)
    sector = symbols.sector_of(db, symbol)
    sector_hist = _history(sector.index_ticker, years) if sector and sector.index_ticker else None
    core, hist = company_core(db, symbol, years, src, bench, sector_hist)
    facts: dict = {"type": "company", "generated_at": _now(), "history_years": years, **core}
    facts["sector_context"] = {"slug": sector.slug, "name": sector.name, "index": sector.index_ticker} if sector else None
    if sector:
        src.add(f"Nifty {sector.name} index constituents (niftyindices.com)", symbols.NIFTY_CSV.format(
            next((c for s, _, c, _ in symbols.NIFTY_SECTORS if s == sector.slug), "")), "reference")

    name = core["profile"]["name"]
    events = _events(db, symbol)
    for e in events:
        e["source_id"] = src.add(e["title"], e["url"], "exchange_filing", (e["published_at"] or "")[:10], "NSE")
    facts["events"] = events
    facts["governance_events"] = [e for e in events if GOVERNANCE_KEYWORDS.search(e["title"] + " " + e["description"])]
    facts["upcoming_events"] = [e for e in events if e["event_date"] and e["event_date"] >= datetime.now().date().isoformat()]
    facts["shareholding"] = _shareholding(db, symbol, _safe(market.fetch_info, symbol, default={}) or {})
    if facts["shareholding"]["history"]:
        src.add("NSE shareholding pattern filings (RSS)", "https://nsearchives.nseindia.com/content/RSS/Shareholding_Pattern.xml",
                "exchange_filing")

    want_news = "news" in params or "risk" in params or not light
    facts["news"] = _company_news(name, 30, 8 if light else 20, src) if want_news else []

    frames: dict = {"price": {symbol: hist}, "bench": bench, "sector_index": sector_hist}
    if not light and ("peers" in params or "valuation" in params):
        cands, _ = _peer_candidates(db, symbol)
        top = [s for s, _ in _top_by_mcap(cands, 6)]
        matrix, _ = _peer_block(db, symbol, core, top, years, src, bench, core["profile"]["is_bank"])
        facts["peers"] = matrix
    if "scenario" in params:
        facts["scenario"] = sc.build(core["fundamentals"], years=3)
    if sector_hist is not None and not sector_hist.empty:
        facts["sector_index_returns_pct"] = ta.returns_table(sector_hist["close"])
    facts["sources"] = src.items
    return facts, frames


# --------------------------------------------------------------------------- sector
def build_sector(db: Session, slug: str, years: int, params: list[str]) -> tuple[dict, dict]:
    src = Sources()
    sector = db.get(Sector, slug)
    if sector is None:
        raise ValueError(f"unknown sector {slug}")
    members = symbols.sector_members(db, slug)
    bench = _bench(src, years)
    idx = _history(sector.index_ticker, years) if sector.index_ticker else pd.DataFrame()
    src.add(f"{sector.name} index (Yahoo Finance {sector.index_ticker})", market.source_url(sector.index_ticker or ""),
            "market_data")
    ranked = _top_by_mcap(members, len(members))
    leaders = [s for s, _ in ranked[:10]]
    is_bank = slug in ("banking", "psu-banks")
    matrix, cores = _peer_block(db, None, None, leaders, years, src, bench, is_bank)

    total_mcap = sum(i.get("marketCap", 0) for _, i in ranked) / 1e7
    constituents = [{"symbol": s, "name": (db.get(Company, s).name if db.get(Company, s) else i.get("longName", s)),
                     "market_cap_cr": round(i["marketCap"] / 1e7, 0),
                     "weight_in_group_pct": round(i["marketCap"] / 1e7 / total_mcap * 100, 2) if total_mcap else None,
                     "industry": i.get("industry")} for s, i in ranked]
    idx_tech = ta.summarize(idx, bench=bench) if not idx.empty else {"available": False}

    sector_news = _safe(news.google_news, f"{sector.name} sector India", 14, default=[]) or []
    sector_news = sorted(sector_news, key=lambda x: x.get("published_at") or "", reverse=True)[:20]
    for it in sector_news:
        it["source_id"] = src.add(it["title"], it["url"], "news", (it.get("published_at") or "")[:10], it.get("publisher"))
        it["verification"] = "reported"
    kw = REGULATORY_SECTOR_KEYWORDS.get(slug, [sector.name.lower()])
    reg = [r for r in (_safe(news.regulatory_news, default=[]) or [])
           if any(k in (r["title"] + " " + (r.get("summary") or "")).lower() for k in kw)][:10]
    for it in reg:
        it["source_id"] = src.add(it["title"], it["url"], "regulator", (it.get("published_at") or "")[:10], it.get("publisher"))
        it["verification"] = "verified"

    leader_events = []
    for s in leaders:
        for e in _events(db, s, days=90, limit=10):
            e["symbol"] = s
            e["source_id"] = src.add(e["title"], e["url"], "exchange_filing", (e["published_at"] or "")[:10], "NSE")
            leader_events.append(e)

    def med(col):
        return matrix["medians"].get(col)

    top3 = sum(c["weight_in_group_pct"] or 0 for c in constituents[:3])
    facts = {
        "type": "sector", "generated_at": _now(), "history_years": years,
        "sector": {"slug": slug, "name": sector.name, "index_ticker": sector.index_ticker, "source": sector.source,
                   "description": sector.description, "constituent_count": len(members),
                   "total_market_cap_cr": round(total_mcap, 0), "top3_share_of_market_cap_pct": round(top3, 1),
                   "is_bank_sector": is_bank},
        "constituents": constituents,
        "leaders": leaders,
        "index_technicals": idx_tech,
        "peers": matrix,
        "aggregates": {"median_roe": med("roe"), "median_pe": med("pe"), "median_pb": med("pb"),
                       "median_revenue_cagr": med("revenue_cagr"), "median_pat_margin": med("pat_margin"),
                       "median_debt_equity": med("debt_equity"), "median_1y_return": med("return_1y_pct")},
        "leader_profiles": {s: {"name": c["profile"]["name"], "industry": c["profile"]["industry"],
                                "summary": (c["profile"]["business_summary"] or "")[:500],
                                "growth": c["fundamentals"].get("growth", {}),
                                "latest": c["fundamentals"].get("latest", {}),
                                "trend": c["technicals"].get("trend")} for s, c in cores.items()},
        "news": sector_news,
        "regulatory": reg,
        "events": leader_events,
    }
    facts["sources"] = src.items
    return facts, {"price": {}, "bench": bench, "sector_index": idx}


# --------------------------------------------------------------------------- comparison
def build_comparison(db: Session, symbols_: list[str], years: int, params: list[str]) -> tuple[dict, dict]:
    src = Sources()
    bench = _bench(src, years)
    companies, frames = {}, {"price": {}, "bench": bench, "sector_index": None}
    rows = []
    for s in symbols_:
        f, fr = build_company(db, s, years, [p for p in params if p not in ("peers",)], light=True, src=src)
        f.pop("sources", None)
        companies[s] = f
        frames["price"][s] = fr["price"][s]
        rows.append(pa.peer_row(s, f["profile"]["name"], f["fundamentals"], f["technicals"]))
    is_bank = all(c["profile"]["is_bank"] for c in companies.values())
    facts = {"type": "comparison", "generated_at": _now(), "history_years": years, "companies": companies,
             "peers": pa.build_matrix(rows, is_bank=is_bank), "sources": src.items}
    return facts, frames


# --------------------------------------------------------------------------- portfolio
def build_portfolio(db: Session, years: int, params: list[str]) -> tuple[dict, dict]:
    src = Sources()
    holdings = db.scalars(select(Holding)).all()
    if not holdings:
        raise ValueError("portfolio is empty: add holdings first")
    hs = [{"symbol": h.symbol, "quantity": h.quantity, "avg_price": h.avg_price} for h in holdings]
    syms = sorted({h["symbol"] for h in hs})
    quotes = market.get_quotes(syms)
    sectors = {s: (db.get(Company, s).sector if db.get(Company, s) else None) for s in syms}
    val = valuate(hs, quotes, sectors)
    bench = _bench(src, years)
    reviews, frames = {}, {"price": {}, "bench": bench, "sector_index": None}
    for s in syms:
        f, fr = build_company(db, s, min(years, 3), [p for p in params if p not in ("peers", "scenario")],
                              light=True, src=src)
        f.pop("sources", None)
        reviews[s] = {
            "name": f["profile"]["name"], "nifty_sector": f["profile"]["nifty_sector"],
            "growth": f["fundamentals"].get("growth", {}), "latest": f["fundamentals"].get("latest", {}),
            "valuation": f["fundamentals"].get("valuation", {}),
            "technicals": {k: f["technicals"].get(k) for k in ("trend", "rsi14", "returns_pct", "week52", "signals")},
            "events": f["events"][:8], "news": f["news"][:6], "governance_events": f["governance_events"][:5],
        }
        frames["price"][s] = fr["price"][s]
    facts = {"type": "portfolio", "generated_at": _now(), "history_years": years, "portfolio": val,
             "holdings": reviews, "sources": src.items}
    return facts, frames
