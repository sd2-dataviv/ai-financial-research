"""News Analyst: classifies news items and filings by category, severity and verification."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.agents.base import compact
from app.llm.client import LLMClient, LLMRefused

Category = Literal["business_performance", "management", "financial_distress", "legal_regulatory", "operations",
                   "competition", "government_policy", "corporate_action", "market_sentiment", "other"]
CATEGORY_LABELS = {
    "business_performance": "Business performance", "management": "Management", "financial_distress": "Financial problems",
    "legal_regulatory": "Legal / regulatory", "operations": "Operations", "competition": "Competition",
    "government_policy": "Government policy", "corporate_action": "Corporate action",
    "market_sentiment": "Market sentiment", "other": "Other",
}


class NewsClass(BaseModel):
    index: int
    relevant: bool
    category: Category
    severity: Literal["critical", "important", "informational"]
    verification: Literal["verified", "reported", "unconfirmed"]
    summary: str
    why_it_matters: str


class NewsBatch(BaseModel):
    items: list[NewsClass]


SYSTEM = """You classify news items and exchange filings about Indian listed companies for an investor.
For each item (identified by index) return:
- relevant: false if the item is not really about the named company/companies (e.g. a namesake, a generic market
  wrap, an advertisement).
- category: business_performance (orders, contracts, expansion, results), management (CEO/CFO/director changes),
  financial_distress (defaults, falling profits, rating downgrades, losses), legal_regulatory (investigations,
  penalties, litigation, SEBI/RBI action), operations (plant shutdown, supply disruption, accidents), competition,
  government_policy, corporate_action (dividend, split, buyback, merger, acquisition), market_sentiment (analyst
  views, price moves), other.
- severity:
  critical = potential fraud, regulatory action/penalty, default, major business disruption, auditor resignation;
  important = earnings deterioration, major contract win or loss, management resignation, rating change, large deal;
  informational = routine filings, product launches, expansion news, industry developments, analyst commentary.
- verification: verified = exchange filing or regulator release (origin says so); reported = credible media report;
  unconfirmed = rumour or speculation (words like "sources said", "reportedly", "likely to", "may", "buzz").
- summary: one sentence, factual, at most 30 words.
- why_it_matters: one sentence on the potential business or financial impact for the company; no investment advice.
Use only the item text. Do not invent details."""


def _ask(client: LLMClient, payload: list[dict], subject: str, job_id: str | None) -> dict[int, NewsClass]:
    """Classify one batch. If the API's safety check refuses it, split it, so one blocked story does not cost the rest."""
    try:
        res = client.structured("news_analyst", SYSTEM, f"Subject: {subject}\nITEMS:\n{compact(payload, 20000)}",
                                NewsBatch, job_id=job_id)
        return {c.index: c for c in res.items}
    except LLMRefused:
        if len(payload) == 1:
            return {}
        mid = len(payload) // 2
        return _ask(client, payload[:mid], subject, job_id) | _ask(client, payload[mid:], subject, job_id)


def classify(client: LLMClient, items: list[dict], subject: str, job_id: str | None = None,
             batch_size: int = 10) -> list[dict]:
    """items: [{title, summary?, publisher?, published_at?, origin}] -> same items with classification fields."""
    out: list[dict] = []
    for start in range(0, len(items), batch_size):
        batch = items[start:start + batch_size]
        payload = [{"index": i, "title": it.get("title"), "text": (it.get("summary") or it.get("description") or "")[:500],
                    "publisher": it.get("publisher"), "date": (it.get("published_at") or "")[:10],
                    "origin": it.get("origin") or ("exchange_filing" if it.get("type") else "news")}
                   for i, it in enumerate(batch)]
        by_idx = _ask(client, payload, subject, job_id)
        for i, it in enumerate(batch):
            c = by_idx.get(i)
            merged = dict(it)
            if c:
                merged.update(c.model_dump(exclude={"index"}))
                # Filings/regulator items are verified by construction, whatever the model said.
                if (it.get("origin") in ("exchange", "regulator")) or it.get("type"):
                    merged["verification"] = "verified"
            else:
                merged.update({"relevant": True, "category": "other", "severity": "informational",
                               "verification": "verified" if it.get("type") else "reported",
                               "summary": it.get("title"), "why_it_matters": None})
            out.append(merged)
    return out


SEVERITY_ORDER = {"critical": 0, "important": 1, "informational": 2}
