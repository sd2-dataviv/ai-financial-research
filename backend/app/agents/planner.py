"""Research Planner: turns a free-text request into a ResearchSpec the user can review."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.analytics.metrics_catalog import PARAMETER_GROUPS
from app.llm.client import LLMClient
from app.research.spec import ResearchSpec
from app.services.company_search import resolve_company, resolve_sector


class PlannerOut(BaseModel):
    research_type: Literal["company", "sector", "comparison", "portfolio"] = Field(
        description="company = one company in depth; sector = an industry; comparison = two or more named "
                    "companies side by side; portfolio = the user's own holdings")
    entity_names: list[str] = Field(description="Company names/tickers or the sector name exactly as the user wrote them")
    history_years: Literal[3, 5, 10] = 5
    parameters: list[str] = Field(description="Parameter group ids to include")
    outputs: list[Literal["pdf", "pptx", "xlsx", "summary"]]
    instructions: str = Field(description="The user's specific focus areas or questions, restated briefly; empty if none")


SYSTEM = """You convert an investor's research request about Indian listed companies into a structured research plan.
Choose research_type carefully:
- "company": the request is about ONE company (e.g. "deep dive on Tata Steel"), even if it mentions comparing with peers.
- "sector": the request names an industry or sector (e.g. "Indian banking sector").
- "comparison": the request names TWO OR MORE specific companies to compare.
- "portfolio": the request is about "my portfolio" or "my holdings".
Parameter group ids (use only these):
{groups}
Rules: include the groups the user mentions; if the user gives no specifics, use the default groups
({defaults}) plus any obviously implied ones (e.g. "200 DMA" or "RSI" -> technicals; "competitors" -> peers;
"news" -> news; "promoter holding" -> shareholding; "quarterly" -> quarterly; "bull/bear" -> scenario).
Outputs: default ["pdf","pptx"]; add "xlsx" if Excel/spreadsheet/workbook is mentioned; "summary" only if asked.
history_years: 3, 5 or 10 (default 5; pick the closest to what the user says)."""


def plan(client: LLMClient, db: Session, text: str) -> dict:
    groups = "\n".join(f"- {g['id']}: {g['label']} ({g['description']})" for g in PARAMETER_GROUPS)
    defaults = ", ".join(g["id"] for g in PARAMETER_GROUPS if g["default"])
    out = client.structured("research_planner", SYSTEM.format(groups=groups, defaults=defaults),
                            f"Request: {text}", PlannerOut)
    resolved, unresolved = [], []
    if out.research_type == "sector":
        for name in out.entity_names[:1]:
            s = resolve_sector(db, name)
            (resolved.append({"id": s.slug, "name": s.name}) if s else unresolved.append(name))
    elif out.research_type != "portfolio":
        for name in out.entity_names:
            c = resolve_company(db, name)
            (resolved.append({"id": c["symbol"], "name": c["name"]}) if c else unresolved.append(name))
        if out.research_type == "company" and len(resolved) > 1:
            out.research_type = "comparison"
        if out.research_type == "comparison" and len(resolved) == 1:
            out.research_type = "company"
    spec = ResearchSpec(
        research_type=out.research_type, entities=[r["id"] for r in resolved], history_years=out.history_years,
        parameters=out.parameters or ResearchSpec().parameters, outputs=list(out.outputs) or ["pdf", "pptx"],
        instructions=out.instructions or None,
    )
    return {"spec": spec.model_dump(), "resolved": resolved, "unresolved": unresolved}
