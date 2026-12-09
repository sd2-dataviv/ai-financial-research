"""Daily Intelligence Agent: the evening brief on what changed across holdings and watchlist."""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.agents.base import compact
from app.analytics.portfolio import valuate
from app.config import DISCLAIMER
from app.db.models import (Alert, Company, CorporateEvent, DailyReport, Holding, NewsCluster, NewsItem, ScheduleRun,
                           Signal)
from app.db.session import session_scope
from app.llm.client import LLMClient
from app.monitoring.tracked import holding_symbols, tracked_symbols
from app.providers import market
from app.providers.names import short_name

log = logging.getLogger(__name__)


class CompanyNote(BaseModel):
    what_changed: str = Field(description="1-2 sentences on what actually happened to this company (who did what), "
                                          "most important first. Not a count of items.")
    why_it_matters: str = Field(description="1 sentence on the potential business or financial impact of the main development")


class DailySummary(BaseModel):
    headline: str = Field(description="One or two full sentences naming the day's most important development(s), e.g. "
                                      "'HDFC Bank named a new CFO and Citi downgraded Reliance.' Never a title or a date.")
    portfolio_comment: str = Field(description="2-3 sentences: today's change, the unrealised gain or loss since "
                                               "purchase, and the biggest portfolio movers, using the figures exactly")
    watch_next: list[str] = Field(description="3 to 5 specific things to monitor, each 'Company: the event or risk to "
                                              "follow up', e.g. 'TCS: client reaction to the Mistral AI partnership'")


COMPANY_SYSTEM = """You are a portfolio monitoring analyst. FACTS describe ONE Indian listed company over the last day:
classified news clusters, exchange filings, price signals and upcoming events. Use ONLY these facts; never mention
other companies' news and never invent events or numbers.
- what_changed: only the 1 to 3 most important developments, at most 2 sentences and 50 words, most important
  first (e.g. "Citi downgraded the stock to Neutral and
  raised its target to ₹1,500; Jio formed an AI joint venture with Accenture"). Never write "there were N items".
- why_it_matters: ONE sentence of at most 35 words on the likely business or financial impact of the main
  development. Do not say where it came from or how verified it is (the page shows that). Skip routine price moves,
  market-wide commentary and items that are not really about this company.
- Quote figures exactly. No buy/sell advice."""

SUMMARY_SYSTEM = """You are a portfolio monitoring analyst writing the top of an investor's evening brief on Indian
stocks. FACTS hold the portfolio figures, today's movers and one already-written note per company. Use ONLY these
facts; never invent events, sectors trends or numbers.
- headline: the one or two most important developments, as full sentences (not a title, not a date).
- portfolio_comment: todays_change_pct is today's move; unrealised_gain_loss_pct_since_purchase is the paper gain or
  loss against cost (unrealised, not realised). Never mix them up. Only movers with in_portfolio=true explain the
  portfolio's move; watchlist stocks are not in the portfolio.
- watch_next: 3 to 5 concrete follow-ups, each naming the company and the event (not price moves alone).
- No buy/sell advice."""

_TITLE_LIKE = re.compile(r"^(evening|daily|portfolio)?\s*(intelligence\s*)?(brief|report|update)\b|^\W*\d{1,2}\s\w{3}\s\d{4}\W*$",
                         re.IGNORECASE)
_SEV = {"critical": 0, "important": 1, "informational": 2}


def _status(d: dict) -> str:
    """Deterministic: the most severe news cluster or signal decides; filings alone are informational."""
    sevs = [n.get("severity") for n in d["news"]] + [s.get("severity") for s in d["signals"]]
    ranked = sorted((_SEV[s] for s in sevs if s in _SEV))
    if ranked:
        return ["critical", "important", "informational"][ranked[0]]
    return "informational" if d["filings"] or d["upcoming"] else "quiet"


def _company_facts(sym: str, d: dict) -> dict:
    """Only what a reader needs: every critical/important item, then a few routine ones."""
    ranked = sorted(d["news"], key=lambda n: _SEV.get(n.get("severity"), 9))
    key = [n for n in ranked if n.get("severity") in ("critical", "important")]
    routine = [n for n in ranked if n not in key]
    news = (key + routine[:max(0, 3 - len(key))])[:6]
    return {"symbol": sym, "company": d["name"], "in_portfolio": d["held"],
            "day_change_pct": round(d["quote"].get("change_pct") or 0, 2),
            "news": [{k: v for k, v in n.items() if k != "why_it_matters"} for n in news],
            "filings": d["filings"][:5], "signals": d["signals"][:4], "upcoming_events": d["upcoming"][:3]}


def _clip(text: str, sentences: int, words: int) -> str:
    """Hard length cap: whole sentences, then words; strips stray JSON punctuation a small model sometimes leaves."""
    text = re.sub(r"[\s}\]]+$", "", (text or "").strip())
    parts = re.split(r"(?<=[.!?])\s+", text)
    out = " ".join(parts[:sentences])
    w = out.split()
    if len(w) > words:
        out = " ".join(w[:words]).rstrip(",;:") + "…"
    return out


def _polish(summary: dict, companies: list[dict], tickers: set[str]) -> dict:
    """Deterministic guards for what a small model gets wrong most often."""
    h = (summary.get("headline") or "").strip()
    if not h or _TITLE_LIKE.search(h) or len(h.split()) < 6:
        top = [c for c in companies if c["status"] in ("critical", "important")][:2]
        summary["headline"] = (" ".join(c["what_changed"].split(". ")[0].rstrip(".") + "." for c in top)
                               if top else "A quiet day: no important developments across your holdings and watchlist.")
    summary["watch_next"] = [w for w in summary.get("watch_next", [])
                             if w.strip().upper() not in tickers and len(w.split()) >= 3][:5]
    return summary


def collect(db, since: datetime) -> dict:
    syms = tracked_symbols(db)
    held = holding_symbols(db)
    names = {c.symbol: short_name(c.name) for c in db.scalars(select(Company).where(Company.symbol.in_(syms)))}
    hs = [{"symbol": h.symbol, "quantity": h.quantity, "avg_price": h.avg_price} for h in db.scalars(select(Holding))]
    quotes = market.get_quotes(syms) if syms else {}
    sectors = {c.symbol: c.sector for c in db.scalars(select(Company).where(Company.symbol.in_(syms)))}
    port = valuate(hs, quotes, sectors) if hs else None

    per: dict[str, dict] = {s: {"name": names.get(s, s), "held": s in held, "quote": quotes.get(s, {}), "news": [],
                                "signals": [], "filings": [], "upcoming": []} for s in syms}
    links: dict[str, list] = {s: [] for s in syms}
    for cl in db.scalars(select(NewsCluster).where(NewsCluster.last_seen >= since, NewsCluster.classified_at.isnot(None))):
        if cl.category == "irrelevant":
            continue
        for s in set(cl.symbols or []) & set(syms):
            per[s]["news"].append({"severity": cl.severity, "category": cl.category, "verification": cl.verification,
                                   "summary": cl.summary or cl.title, "why_it_matters": cl.why_it_matters})
            item = db.scalar(select(NewsItem).where(NewsItem.cluster_id == cl.id).limit(1))
            if item:
                links[s].append({"title": cl.summary or cl.title, "url": item.url, "severity": cl.severity,
                                 "verification": cl.verification, "publisher": item.publisher})
    for sg in db.scalars(select(Signal).where(Signal.created_at >= since, Signal.symbol.in_(syms))):
        per[sg.symbol]["signals"].append({"severity": sg.severity, "message": sg.message})
    for e in db.scalars(select(CorporateEvent).where(CorporateEvent.symbol.in_(syms), CorporateEvent.published_at >= since)):
        per[e.symbol]["filings"].append({"type": e.event_type, "title": e.title})
    today = date.today()
    for e in db.scalars(select(CorporateEvent).where(CorporateEvent.symbol.in_(syms), CorporateEvent.event_date >= today,
                                                     CorporateEvent.event_date <= today + timedelta(days=14))):
        per[e.symbol]["upcoming"].append({"type": e.event_type, "date": e.event_date.isoformat(), "title": e.title})
    alerts = db.scalars(select(Alert).where(Alert.created_at >= since)).all()
    counts = {"critical": 0, "important": 0, "informational": 0}
    for a in alerts:
        counts[a.severity] = counts.get(a.severity, 0) + 1
    return {"per": per, "links": links, "portfolio": port, "counts": counts, "alerts": len(alerts)}


def _portfolio_facts(t: dict) -> dict:
    """Unambiguous names: a small model otherwise reads unrealised P&L vs cost as 'value down today'."""
    return {
        "current_value_inr": round(t["value"]),
        "amount_invested_inr": round(t["cost"]),
        "unrealised_gain_loss_inr_since_purchase": round(t["pnl"]),
        "unrealised_gain_loss_pct_since_purchase": t["pnl_pct"],
        "todays_change_inr": round(t["day_pnl"]),
        "todays_change_pct": t["day_pnl_pct"],
        "positions": t["positions"],
    }


def generate(stage_run_id: int | None = None, hours: int = 24) -> int | None:
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    with session_scope() as db:
        data = collect(db, since)
        if not data["per"]:
            log.info("daily intelligence: nothing tracked")
            return None
        movers = sorted([{"symbol": s, "change_pct": round(v["quote"].get("change_pct") or 0, 2), "in_portfolio": v["held"]}
                         for s, v in data["per"].items()], key=lambda x: -abs(x["change_pct"]))[:5]
        llm = LLMClient()
        companies: list[dict] = []
        failed = 0
        # One small call per company: the facts of other companies are never in view, so news cannot be misattributed.
        for sym, d in data["per"].items():
            status = _status(d)
            entry = {"symbol": sym, "status": status, "what_changed": "", "why_it_matters": ""}
            if status == "quiet":
                entry["what_changed"] = "No news, filings or signals in the last day."
            else:
                try:
                    note = llm.structured("daily_intelligence", COMPANY_SYSTEM,
                                          f"FACTS:\n{compact(_company_facts(sym, d), 12000)}", CompanyNote)
                    entry["what_changed"] = _clip(note.what_changed, 2, 60)
                    entry["why_it_matters"] = _clip(note.why_it_matters, 1, 45)
                except Exception:
                    log.exception("daily intelligence: company note failed for %s", sym)
                    failed += 1
                    top = sorted(d["news"], key=lambda n: _SEV.get(n.get("severity"), 9))[:2]
                    entry["what_changed"] = "; ".join(n["summary"] for n in top if n.get("summary")) or                         f"{len(d['filings'])} filing(s) and {len(d['signals'])} signal(s); the AI note was unavailable."
            companies.append(entry)
        companies.sort(key=lambda c: (_SEV.get(c["status"], 3), not data["per"][c["symbol"]]["held"], c["symbol"]))

        facts = {"date": date.today().isoformat(),
                 "portfolio": _portfolio_facts(data["portfolio"]["totals"]) if data["portfolio"] else None,
                 "movers": movers,
                 "company_notes": [{"symbol": c["symbol"], "company": data["per"][c["symbol"]]["name"],
                                    "in_portfolio": data["per"][c["symbol"]]["held"], "status": c["status"],
                                    "what_changed": c["what_changed"],
                                    "upcoming_events": data["per"][c["symbol"]]["upcoming"][:3]} for c in companies],
                 "alert_counts": data["counts"]}
        try:
            out = llm.structured("daily_intelligence", SUMMARY_SYSTEM, f"FACTS:\n{compact(facts, 20000)}", DailySummary)
            summary = out.model_dump()
        except Exception as e:
            log.exception("daily intelligence summary failed")
            summary = {"headline": "", "portfolio_comment": "", "watch_next": [], "error": str(e)}
        brief = _polish(summary, companies, set(data["per"])) | {"companies": companies}
        if failed:
            brief["notes_unavailable"] = failed
        status_counts = {"critical": 0, "important": 0, "informational": 0, "quiet": 0}
        for c in brief.get("companies", []):
            status_counts[c["status"]] = status_counts.get(c["status"], 0) + 1
            c["links"] = data["links"].get(c["symbol"], [])[:5]
            c["name"] = data["per"].get(c["symbol"], {}).get("name", c["symbol"])
        content = {
            "date": date.today().isoformat(), "brief": brief, "alert_counts": data["counts"],
            "company_status_counts": status_counts, "companies_monitored": len(data["per"]),
            "portfolio": data["portfolio"]["totals"] if data["portfolio"] else None,
            "movers": facts["movers"], "disclaimer": DISCLAIMER,
        }
        rep = DailyReport(report_date=date.today(), content=content)
        db.add(rep)
        db.flush()
        if stage_run_id and (r := db.get(ScheduleRun, stage_run_id)):
            r.detail = {**(r.detail or {}), "daily_report_id": rep.id}
        return rep.id
