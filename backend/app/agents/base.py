"""Shared agent plumbing: role prompts, writing rules and the section output schema."""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from app.llm.client import LLMClient
from app.research.fmt import indian_group

Basis = Literal["verified_fact", "reported_news", "ai_interpretation", "model_background"]

ROLES = {
    "company_analyst": "a senior equity research analyst covering Indian listed companies",
    "sector_analyst": "a sector analyst specialising in Indian industries and their listed leaders",
    "fundamental_analyst": "a fundamental analyst focused on financial statements, returns and valuation",
    "technical_analyst": "a technical analyst who interprets computed indicators objectively",
    "news_analyst": "a news and corporate-disclosure analyst for Indian listed companies",
    "risk_analyst": "a risk analyst assessing business, financial, regulatory and governance risks",
    "report_writer": "the lead editor of an equity research report",
    "portfolio_agent": "a portfolio analyst reviewing an individual investor's holdings",
    "daily_intelligence": "a portfolio monitoring analyst writing the daily intelligence brief",
}

WRITING_RULES = """Rules you must follow:
1. Use ONLY the FACTS JSON. Quote figures exactly as given, digits and commas included (rounding to 1 decimal is
   fine). Amounts are INR crore unless stated (e.g. "10,57,219" crore may also be written "10.57 lakh crore");
   ratios are % or x; prices are INR. Do not convert units or calculate new figures.
2. If something is not in FACTS, say the data is not available. If FACTS contain data_warnings, mention them
   where relevant and do not draw strong conclusions from the affected figures. Never invent numbers, dates, names, events, targets
   or quotes.
3. Give each paragraph a basis label:
   - verified_fact: states computed data or exchange filings from FACTS
   - reported_news: comes from news items in FACTS
   - ai_interpretation: your analysis or judgement of the facts
   - model_background: general industry knowledge not in FACTS (keep it general; no specific figures or dates)
4. No buy/sell/hold recommendations, price targets or personalised advice. Be balanced: cover strengths and concerns.
5. Indian conventions: fiscal years are FY (April-March, e.g. FY26 ends March 2026); use INR, crore, lakh crore.
6. Never write the basis labels, JSON keys or field names (such as verified_fact or scenario_base) in the text;
   the basis goes only in the "basis" field.
7. Professional, plain English. Write 2-5 paragraphs of 2-5 sentences each. key_points: 3-5 bullets of at most
   18 words each, suitable for a slide."""


class Paragraph(BaseModel):
    text: str
    basis: Basis


class SectionOut(BaseModel):
    paragraphs: list[Paragraph] = Field(min_length=1, max_length=6)
    key_points: list[str] = Field(min_length=1, max_length=6)


def compact(obj, max_chars: int = 24000) -> str:
    """JSON for the prompt: drop nulls/empties, cap size (the 20B model works best with small inputs)."""

    def clean(x):
        # Amounts go to the model pre-formatted in Indian grouping ("10,57,219", "37,061.08"): a small model copying digits
        # is reliable, inserting lakh/crore commas itself is not. The validator parses these back to the same value.
        if isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) >= 1000                 and not (isinstance(x, int) and 1900 <= x <= 2100):  # leave years alone
            decimals = 0 if float(x).is_integer() or abs(x) >= 100_000 else 2
            return indian_group(round(x, decimals), decimals).rstrip("0").rstrip(".") if decimals else indian_group(x, 0)
        if isinstance(x, dict):
            d = {k: clean(v) for k, v in x.items()}
            return {k: v for k, v in d.items() if v not in (None, "", [], {})}
        if isinstance(x, list):
            return [clean(v) for v in x if v not in (None, "", [], {})]
        return x

    s = json.dumps(clean(obj), ensure_ascii=False, separators=(",", ":"), default=str)
    return s if len(s) <= max_chars else s[:max_chars] + "...(truncated)"


_LABEL_LEAK = re.compile(r"\s*\((?:[a-z]+_[a-z_]+)(?:\s*,\s*[a-z]+_[a-z_]+)*\)")


def strip_labels(text: str) -> str:
    """Remove leaked labels like '(verified_fact)' or '(scenario_base)' that a small model copies into prose."""
    return re.sub(r"\s+([.,;:])", r"", _LABEL_LEAK.sub("", text))


def write_section(client: LLMClient, agent: str, title: str, guidance: str, facts: dict, *,
                  subject: str, instructions: str | None = None, job_id: str | None = None) -> dict:
    system = f"You are {ROLES[agent]}. You are writing the '{title}' section of a research report on {subject}.\n\n{WRITING_RULES}"
    user = f"SECTION: {title}\nWHAT TO COVER: {guidance}\n"
    if instructions:
        user += f"USER'S RESEARCH INSTRUCTIONS (follow where FACTS allow): {instructions}\n"
    user += f"\nFACTS:\n{compact(facts)}"
    out = client.structured(f"{agent}:{title}", system, user, SectionOut, job_id=job_id).model_dump()
    for p in out["paragraphs"]:
        p["text"] = strip_labels(p["text"])
    out["paragraphs"] = [p for p in out["paragraphs"] if p["text"].strip()]
    out["key_points"] = [strip_labels(k).strip() for k in out["key_points"] if strip_labels(k).strip()]
    return out
