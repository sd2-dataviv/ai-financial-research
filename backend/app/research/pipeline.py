"""Research pipeline: gather -> write -> render. Each stage is a Celery task on its own queue."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.base import write_section
from app.agents.news import classify
from app.analytics.metrics_catalog import METRICS
from app.config import DISCLAIMER
from app.db.models import Company, FactsheetSnapshot, Report, ResearchJob, Sector
from app.llm.client import LLMClient, LLMSetupError
from app.outputs.charts import build_charts
from app.providers import exchange
from app.research import factsheet as fs
from app.research.sections import ASSETS, SECTION_FACTS, summary_facts
from app.research.spec import SECTION_DEFS, ResearchSpec, resolve_sections
from app.research.tables import build_tables
from app.research.validator import validate_sections

log = logging.getLogger(__name__)


# --------------------------------------------------------------------------- job bookkeeping
def update_job(db: Session, job_id: str, *, progress: int | None = None, stage: str | None = None,
               status: str | None = None, error: str | None = None, report_id: str | None = None) -> None:
    job = db.get(ResearchJob, job_id)
    if not job:
        return
    if progress is not None:
        job.progress = progress
    if stage:
        job.stage = stage
        job.log = [*(job.log or []), {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "stage": stage}]
    if status:
        job.status = status
        if status in ("done", "failed"):
            job.finished_at = datetime.now(timezone.utc)
    if error:
        job.error = error[:4000]
    if report_id:
        job.report_id = report_id
    db.commit()


def subject_of(db: Session, spec: ResearchSpec) -> str:
    if spec.research_type == "portfolio":
        return "the user's portfolio of Indian equities"
    if spec.research_type == "sector":
        s = db.get(Sector, spec.entities[0])
        return f"the Indian {s.name if s else spec.entities[0]} sector"
    names = []
    for sym in spec.entities:
        c = db.get(Company, sym)
        names.append(f"{c.name} (NSE: {sym})" if c else sym)
    return " and ".join(names)


def entity_names(db: Session, spec: ResearchSpec) -> list[str]:
    if spec.research_type == "sector":
        s = db.get(Sector, spec.entities[0])
        return [s.name if s else spec.entities[0]]
    out = []
    for sym in spec.entities:
        c = db.get(Company, sym)
        out.append(c.name.replace(" Limited", "") if c else sym)
    return out


# --------------------------------------------------------------------------- stage 1: gather
def gather(db: Session, job_id: str) -> int:
    job = db.get(ResearchJob, job_id)
    spec = ResearchSpec(**job.spec)
    update_job(db, job_id, status="running", progress=3, stage="Fetching exchange filings")
    try:
        exchange.ingest(db)
    except Exception as e:  # filings are a bonus; never block research on them
        log.warning("exchange ingest failed: %s", e)

    update_job(db, job_id, progress=8, stage="Collecting market data and financial statements")
    t = spec.research_type
    if t == "company":
        facts, frames = fs.build_company(db, spec.entities[0], spec.history_years, spec.parameters)
    elif t == "sector":
        facts, frames = fs.build_sector(db, spec.entities[0], spec.history_years, spec.parameters)
    elif t == "comparison":
        facts, frames = fs.build_comparison(db, spec.entities, spec.history_years, spec.parameters)
    else:
        facts, frames = fs.build_portfolio(db, spec.history_years, spec.parameters)

    update_job(db, job_id, progress=30, stage="Drawing charts")
    facts["charts"] = build_charts(job_id, facts, frames)
    snap = FactsheetSnapshot(job_id=job_id, entity=",".join(spec.entities) or "portfolio", entity_type=t, data=facts)
    db.add(snap)
    db.commit()
    update_job(db, job_id, progress=35, stage="Data ready; queued for the AI analysts")
    return snap.id


# --------------------------------------------------------------------------- stage 2: write
def _classify_news(client: LLMClient, facts: dict, subject: str, job_id: str) -> list[dict]:
    t = facts["type"]
    items: list[dict] = []
    if t == "company":
        items = [{**n, "symbols": [facts["profile"]["symbol"]]} for n in facts.get("news", [])]
        items += [{**e, "origin": "exchange", "symbols": [facts["profile"]["symbol"]]} for e in facts.get("events", [])[:15]]
    elif t == "sector":
        items = list(facts.get("news", [])) + [{**r, "origin": "regulator"} for r in facts.get("regulatory", [])]
        items += [{**e, "origin": "exchange", "symbols": [e.get("symbol")]} for e in facts.get("events", [])[:15]]
    elif t == "comparison":
        for s, c in facts["companies"].items():
            items += [{**n, "symbols": [s]} for n in c.get("news", [])[:8]]
            items += [{**e, "origin": "exchange", "symbols": [s]} for e in c.get("events", [])[:5]]
    else:
        for s, h in facts["holdings"].items():
            items += [{**n, "symbols": [s]} for n in h.get("news", [])[:5]]
            items += [{**e, "origin": "exchange", "symbols": [s]} for e in h.get("events", [])[:4]]
    if not items:
        return []
    return classify(client, items, subject, job_id=job_id)


def write(db: Session, job_id: str, snapshot_id: int) -> str:
    job = db.get(ResearchJob, job_id)
    spec = ResearchSpec(**job.spec)
    snap = db.get(FactsheetSnapshot, snapshot_id)
    facts = dict(snap.data)
    subject = subject_of(db, spec)
    client = LLMClient()
    section_ids = resolve_sections(spec)
    if "summary" in spec.outputs and set(spec.outputs) <= {"summary"}:
        section_ids = [s for s in section_ids if s in ("executive_summary", "conclusion")] or ["executive_summary"]

    if any(s in section_ids for s in ("news", "risk", "management", "corporate_governance", "sector_risks",
                                      "policy_regulation", "executive_summary")):
        update_job(db, job_id, progress=38, stage="News Analyst: classifying news and filings")
        try:
            facts["news_classified"] = _classify_news(client, facts, subject, job_id)
        except LLMSetupError:  # no key, or no credits: fail the job with that reason, not a report of empty sections
            raise
        except Exception as e:
            log.warning("news classification failed: %s", e)
            facts["news_classified"] = []

    body = [s for s in section_ids if s not in ("executive_summary", "conclusion")]
    written: dict[str, dict] = {}
    selector = SECTION_FACTS[spec.research_type]
    total = len(body) + 2
    for i, sid in enumerate(body):
        d = SECTION_DEFS[sid]
        update_job(db, job_id, progress=40 + int(45 * i / total), stage=f"{d['agent'].replace('_', ' ').title()}: {d['title']}")
        guidance, sfacts = selector(sid, facts, spec.parameters)
        try:
            written[sid] = write_section(client, d["agent"], d["title"], guidance, sfacts, subject=subject,
                                         instructions=spec.instructions, job_id=job_id)
        except LLMSetupError:
            raise
        except Exception as e:
            log.exception("section %s failed", sid)
            written[sid] = {"paragraphs": [{"text": f"This section could not be generated ({e}).",
                                            "basis": "ai_interpretation"}], "key_points": [], "error": str(e)}

    # Report Writer: executive summary and conclusion from the analysts' key points + headline facts.
    digest = {SECTION_DEFS[s]["title"]: w.get("key_points", []) for s, w in written.items()}
    head = summary_facts(facts)
    for sid, guidance in (
        ("executive_summary", "A one-page executive summary: what the subject is, the most important findings "
                              "across sections (growth, quality, balance sheet, valuation, technical picture, key "
                              "risks and developments), each supported by a figure from FACTS. Combine the fundamental "
                              "and technical views in one sentence. No recommendation."),
        ("conclusion", "A balanced research conclusion: the main strengths, the main concerns, the key things to monitor "
                       "going forward and the data limitations. No buy/sell/hold view, no price target."),
    ):
        if sid not in section_ids:
            continue
        update_job(db, job_id, progress=85 if sid == "executive_summary" else 90,
                   stage=f"Report Writer: {SECTION_DEFS[sid]['title']}")
        try:
            written[sid] = write_section(client, "report_writer", SECTION_DEFS[sid]["title"], guidance,
                                         {"headline_facts": head, "section_findings": digest}, subject=subject,
                                         instructions=spec.instructions, job_id=job_id)
        except LLMSetupError:
            raise
        except Exception as e:
            written[sid] = {"paragraphs": [{"text": f"This section could not be generated ({e}).",
                                            "basis": "ai_interpretation"}], "key_points": [], "error": str(e)}

    tables = build_tables(facts)
    charts = facts.get("charts", {})
    assets = ASSETS.get(spec.research_type, {})
    sections = []
    for sid in section_ids:
        w = written.get(sid, {"paragraphs": [], "key_points": []})
        a = assets.get(sid, {"tables": [], "charts": []})
        sections.append({
            "id": sid, "title": SECTION_DEFS[sid]["title"], "agent": SECTION_DEFS[sid]["agent"],
            "paragraphs": w.get("paragraphs", []), "key_points": w.get("key_points", []),
            "tables": [tables[t] for t in a["tables"] if t in tables],
            "charts": [{"id": c, **charts[c]} for c in a["charts"] if c in charts],
            "error": w.get("error"),
        })
    update_job(db, job_id, progress=92, stage="Validating figures against computed data")
    flags = validate_sections(sections, {k: v for k, v in facts.items() if k != "charts"})

    names = entity_names(db, spec)
    from app.research.spec import default_title

    report = Report(
        job_id=job_id, title=spec.title or default_title(spec, names), entity=",".join(spec.entities) or "portfolio",
        research_type=spec.research_type, spec=spec.model_dump(), sections=sections, charts=charts, flags=flags,
        sources=facts.get("sources", []), appendix=appendix(facts, spec), model=(", ".join(client.models_used) or client.config.model)[:64], files={},
    )
    db.add(report)
    db.commit()
    update_job(db, job_id, progress=94, stage="Rendering documents", report_id=report.id)
    return report.id


def _human_date(v):
    """ISO timestamps -> '08 Dec 2026, 18:55 IST'; plain dates -> '08 Dec 2026'; anything else unchanged."""
    from zoneinfo import ZoneInfo

    if not isinstance(v, str):
        return v
    try:
        if "T" in v:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=timezone.utc)
            return d.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %H:%M IST")
        if len(v) == 10 and v[4] == "-" and v[7] == "-":
            return datetime.strptime(v, "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        pass
    return v


def appendix(facts: dict, spec: ResearchSpec) -> dict:
    """Data dates, assumptions and methodology for the report appendix."""
    t = facts["type"]
    dates = {"Report generated": facts.get("generated_at")}
    assumptions = [
        "Financial statements from Yahoo Finance (consolidated where the source reports them); amounts converted to INR crore.",
        "Prices are daily closes adjusted for splits and dividends; data may be delayed by up to one trading day.",
        "Where EPS is not reported by the source it is derived as PAT / shares outstanding.",
        "Exchange filings come from NSE's public RSS feeds and cover the period the application has been collecting them.",
        "News items are from public RSS feeds (Google News and publishers) and are classified by an AI model; "
        "verify important items at the original source.",
    ]
    if t == "company":
        fund, tech = facts["fundamentals"], facts["technicals"]
        if fund.get("available"):
            dates["Latest fiscal year"] = fund["coverage"]["last"]
            dates["Latest quarter"] = (fund.get("quarterly_summary") or {}).get("latest_quarter")
            dates["Financials fetched"] = fund.get("fetched_at")
            if fund["coverage"]["annual_years"] < spec.history_years:
                assumptions.append(f"Requested {spec.history_years} years of history; the free data source provides "
                                   f"{fund['coverage']['annual_years']} fiscal years ({fund['coverage']['first']} to "
                                   f"{fund['coverage']['last']}). Upload a Screener.in export for a longer history.")
        dates["Price data as of"] = tech.get("as_of")
        assumptions += fund.get("data_warnings") or []
        if facts.get("scenario", {}).get("available"):
            assumptions.append("Scenario analysis: " + facts["scenario"]["method"])
        if facts.get("peers"):
            assumptions.append("Peers are the largest companies (by market cap) in the same Nifty sector index.")
    elif t == "sector":
        dates["Index data as of"] = (facts.get("index_technicals") or {}).get("as_of")
        assumptions.append("Sector membership follows the Nifty sector index constituents published by NSE Indices "
                           "(custom sectors are user-defined). Leading companies = top 10 by market cap.")
    used = ["revenue", "ebitda", "pat", "eps", "ebitda_margin", "pat_margin", "roe", "roce", "roa", "debt_equity",
            "net_debt_ebitda", "interest_coverage", "current_ratio", "fcf", "cash_conversion", "pe", "pb", "ev_ebitda",
            "peg", "cagr"]
    if "technicals" in spec.parameters or t != "company":
        used += ["sma", "rsi14", "macd", "bollinger", "atr14", "adx14", "vwap20", "support_resistance", "fibonacci",
                 "beta", "volatility", "max_drawdown"]
    return {
        "data_dates": {k: _human_date(v) for k, v in dates.items() if v},
        "assumptions": assumptions,
        "methodology": [{"metric": METRICS[m]["label"], "method": METRICS[m]["method"]} for m in used if m in METRICS],
        "content_labels": {
            "verified_fact": "Verified fact: computed from data or stated in an exchange filing.",
            "reported_news": "Reported: from a news report.",
            "ai_interpretation": "AI interpretation: analysis by the AI model based on the facts.",
            "model_background": "Background (unverified): general industry knowledge from the AI model, not from this report's data.",
        },
        "disclaimer": DISCLAIMER,
    }


# --------------------------------------------------------------------------- stage 3: render
def render(db: Session, job_id: str, report_id: str) -> dict:
    from app.outputs import pdf_builder, pptx_builder, xlsx_builder

    report = db.get(Report, report_id)
    spec = ResearchSpec(**report.spec)
    snap = db.scalar(select(FactsheetSnapshot).where(FactsheetSnapshot.job_id == job_id))
    facts = snap.data if snap else {}
    files = {}
    errors = []
    if "pdf" in spec.outputs or "summary" in spec.outputs:
        try:
            files["pdf"] = pdf_builder.build(report)
        except Exception as e:
            log.exception("pdf")
            errors.append(f"PDF: {e}")
    if "pptx" in spec.outputs:
        try:
            files["pptx"] = pptx_builder.build(report)
        except Exception as e:
            log.exception("pptx")
            errors.append(f"PPTX: {e}")
    if "xlsx" in spec.outputs:
        try:
            files["xlsx"] = xlsx_builder.build(report, facts)
        except Exception as e:
            log.exception("xlsx")
            errors.append(f"XLSX: {e}")
    report.files = files
    db.commit()
    update_job(db, job_id, progress=100, stage="Done" if not errors else "Done with errors: " + "; ".join(errors),
               status="done")
    return files
