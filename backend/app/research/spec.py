"""ResearchSpec (what the user asked for) and the report section plan derived from it."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, ValidationInfo, field_validator

from app.analytics.metrics_catalog import GROUP_IDS, PARAMETER_GROUPS

ResearchType = Literal["company", "sector", "comparison", "portfolio"]


class ResearchSpec(BaseModel):
    research_type: ResearchType = "company"
    entities: list[str] = Field(default_factory=list, description="NSE symbols, or one sector slug")
    history_years: Literal[3, 5, 10] = 5
    parameters: list[str] = Field(default_factory=lambda: [g["id"] for g in PARAMETER_GROUPS if g["default"]])
    outputs: list[str] = Field(default_factory=lambda: ["pdf", "pptx"])
    sections: list[str] | None = None  # None -> derived from parameters
    instructions: str | None = None
    title: str | None = None

    @field_validator("entities", mode="before")
    @classmethod
    def _entities(cls, v, info: ValidationInfo):
        """Accept a list or a comma-separated string ("ITC, TCS"), as API callers and AI agents send it.
        NSE symbols are upper case; a sector slug is lower case."""
        items = v.split(",") if isinstance(v, str) else (v or [])
        sector = info.data.get("research_type") == "sector"
        out = [str(x).strip() for x in items if str(x).strip()]
        return [x.lower() if sector else x.upper() for x in out]

    @field_validator("parameters")
    @classmethod
    def _known_params(cls, v: list[str]) -> list[str]:
        return [p for p in v if p in GROUP_IDS]

    @field_validator("outputs")
    @classmethod
    def _known_outputs(cls, v: list[str]) -> list[str]:
        return [o for o in v if o in ("pdf", "pptx", "xlsx", "summary")]


# section id -> title, writing agent, parameter groups that switch it on (None = always), research types
SECTION_DEFS: dict[str, dict] = {
    # ---- company deep dive (the 15-section structure)
    "executive_summary": {"title": "Executive Summary", "agent": "report_writer", "requires": None},
    "company_overview": {"title": "Company Overview", "agent": "company_analyst", "requires": None},
    "industry": {"title": "Industry and Sector", "agent": "sector_analyst", "requires": ["peers", "news"]},
    "business_model": {"title": "Business Model", "agent": "company_analyst", "requires": None},
    "financial_performance": {"title": "Financial Performance", "agent": "company_analyst",
                              "requires": ["growth", "quarterly"]},
    "fundamental_analysis": {"title": "Fundamental Analysis", "agent": "fundamental_analyst",
                             "requires": ["returns", "debt_cashflow"]},
    "technical_analysis": {"title": "Technical Analysis", "agent": "technical_analyst", "requires": ["technicals"]},
    "competitor_comparison": {"title": "Competitor Comparison", "agent": "sector_analyst", "requires": ["peers"]},
    "management": {"title": "Management", "agent": "company_analyst", "requires": ["governance"]},
    "corporate_governance": {"title": "Corporate Governance", "agent": "risk_analyst",
                             "requires": ["governance", "shareholding"]},
    "news": {"title": "News and Recent Developments", "agent": "news_analyst", "requires": ["news"]},
    "risk": {"title": "Risk Assessment", "agent": "risk_analyst", "requires": ["risk"]},
    "valuation": {"title": "Valuation Analysis", "agent": "fundamental_analyst", "requires": ["valuation"]},
    "scenario": {"title": "Scenario Analysis", "agent": "fundamental_analyst", "requires": ["scenario"]},
    "conclusion": {"title": "Research Conclusion", "agent": "report_writer", "requires": None},
    # ---- sector research
    "sector_overview": {"title": "Sector Overview", "agent": "sector_analyst", "requires": None},
    "policy_regulation": {"title": "Government Policy and Regulation", "agent": "sector_analyst", "requires": None},
    "economic_factors": {"title": "Growth Drivers and Economic Factors", "agent": "sector_analyst", "requires": None},
    "major_companies": {"title": "Major Companies", "agent": "sector_analyst", "requires": None},
    "leaders_financials": {"title": "Financial Performance of Leading Companies", "agent": "fundamental_analyst",
                           "requires": None},
    "technology_disruption": {"title": "Emerging Technologies and Disruption", "agent": "sector_analyst",
                              "requires": None},
    "sector_risks": {"title": "Industry Challenges and Risks", "agent": "risk_analyst", "requires": None},
    "outlook": {"title": "Future Growth Outlook", "agent": "sector_analyst", "requires": None},
    # ---- comparison
    "company_profiles": {"title": "Company Profiles", "agent": "company_analyst", "requires": None},
    # ---- portfolio
    "portfolio_overview": {"title": "Portfolio Overview and Allocation", "agent": "portfolio_agent", "requires": None},
    "holding_reviews": {"title": "Holding-by-Holding Review", "agent": "portfolio_agent", "requires": None},
}

SECTION_ORDER: dict[str, list[str]] = {
    "company": ["executive_summary", "company_overview", "industry", "business_model", "financial_performance",
                "fundamental_analysis", "technical_analysis", "competitor_comparison", "management",
                "corporate_governance", "news", "risk", "valuation", "scenario", "conclusion"],
    "sector": ["executive_summary", "sector_overview", "economic_factors", "policy_regulation", "major_companies",
               "competitor_comparison", "leaders_financials", "technical_analysis", "technology_disruption", "news",
               "sector_risks", "outlook", "conclusion"],
    "comparison": ["executive_summary", "company_profiles", "financial_performance", "fundamental_analysis",
                   "valuation", "technical_analysis", "news", "risk", "conclusion"],
    "portfolio": ["executive_summary", "portfolio_overview", "holding_reviews", "technical_analysis", "news", "risk",
                  "conclusion"],
}

# In sector/comparison/portfolio reports these sections are gated by parameters too.
_GATED_IN_ALL = {"technical_analysis": ["technicals"], "news": ["news"], "risk": ["risk"],
                 "valuation": ["valuation"], "financial_performance": ["growth", "quarterly"],
                 "fundamental_analysis": ["returns", "debt_cashflow"], "competitor_comparison": ["peers"]}


def resolve_sections(spec: ResearchSpec) -> list[str]:
    order = SECTION_ORDER[spec.research_type]
    if spec.sections:
        chosen = set(spec.sections)
        return [s for s in order if s in chosen or SECTION_DEFS[s]["requires"] is None and s in
                ("executive_summary", "conclusion")]
    params = set(spec.parameters)
    out = []
    for s in order:
        req = SECTION_DEFS[s]["requires"]
        if spec.research_type != "company" and s in _GATED_IN_ALL:
            req = _GATED_IN_ALL[s]
            if spec.research_type == "sector" and s == "competitor_comparison":
                req = None  # the peer table is the heart of a sector report
        if req is None or params & set(req):
            out.append(s)
    return out


def default_title(spec: ResearchSpec, names: list[str]) -> str:
    label = {"company": "Company Deep Dive", "sector": "Sector Research", "comparison": "Competitor Comparison",
             "portfolio": "Portfolio Research"}[spec.research_type]
    if spec.research_type == "portfolio":
        return label
    return f"{' vs '.join(names) if names else ''} - {label}".strip(" -")
