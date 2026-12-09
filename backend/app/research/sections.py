"""Per-section facts, writing guidance and attached tables/charts, for each research type."""
from __future__ import annotations

from app.agents.news import SEVERITY_ORDER
from app.research.tables import leader_financials


def pick(d: dict | None, *keys) -> dict:
    d = d or {}
    return {k: d.get(k) for k in keys if d.get(k) is not None}


def _rows(fund: dict, metrics: list[str]) -> dict:
    if not fund.get("available"):
        return {"available": False, "reason": fund.get("reason")}
    a = fund["annual"]
    return {"periods": a["periods"], **{m: a["rows"][m] for m in metrics if m in a["rows"]}}


def _top_news(items: list[dict] | None, n: int = 12, severities=("critical", "important", "informational")) -> list[dict]:
    rel = [i for i in (items or []) if i.get("relevant", True) and i.get("severity") in severities]
    rel.sort(key=lambda i: (SEVERITY_ORDER.get(i.get("severity"), 3), i.get("published_at") or ""))
    return [pick(i, "published_at", "title", "publisher", "severity", "category", "verification", "summary",
                 "why_it_matters", "source_id") for i in rel[:n]]


def _tech_brief(t: dict) -> dict:
    if not t.get("available"):
        return {"available": False}
    return pick(t, "as_of", "close", "trend", "rsi14", "sma", "price_vs_sma_pct", "returns_pct",
                "relative_return_vs_nifty50_pct", "volatility_1y_pct", "beta_1y_vs_nifty50", "signals", "week52")


# --------------------------------------------------------------------------- company
def company_section(sid: str, f: dict, params: list[str]) -> tuple[str, dict]:
    prof, fund, tech = f["profile"], f["fundamentals"], f["technicals"]
    val = fund.get("valuation", {}) if fund.get("available") else {}
    lat = fund.get("latest", {}) if fund.get("available") else {}
    peers = f.get("peers") or {}
    news = f.get("news_classified") or []

    if sid == "company_overview":
        return ("Who the company is: what it does, where it sits in its industry, its size (market cap, revenue), "
                "listing and recent share-price performance.",
                {"profile": pick(prof, "name", "symbol", "nifty_sector", "sector", "industry", "website", "employees",
                                 "listing_date", "business_summary"),
                 "market_cap_cr": val.get("market_cap_cr"), "price": val.get("price"),
                 "latest_revenue": lat.get("revenue"), "returns_pct": tech.get("returns_pct"),
                 "sector_context": f.get("sector_context")})
    if sid == "business_model":
        return ("How the company makes money: products/services and customers as described in the business summary; "
                "the economics visible in margins and capital intensity (capex, asset turns). Segment data is not "
                "available from the data source; say so if relevant. Use model_background only for general industry "
                "context.",
                {"business_summary": prof.get("business_summary"), "industry": prof.get("industry"),
                 "is_bank": prof.get("is_bank"),
                 "economics": _rows(fund, ["revenue", "ebitda_margin", "pat_margin", "capex", "cfo"])})
    if sid == "industry":
        return ("The industry context: the company's sector index performance versus the Nifty 50, how the company "
                "ranks against sector peers on growth, returns and valuation, and notable industry developments.",
                {"sector": f.get("sector_context"), "sector_index_returns_pct": f.get("sector_index_returns_pct"),
                 "company_relative_to_sector_pct": tech.get("relative_return_vs_sector_pct"),
                 "peer_medians": peers.get("medians"), "company_ranks": peers.get("focus_ranks"),
                 "peers": [pick(r, "name", "market_cap_cr", "revenue_cagr", "roe", "pe") for r in peers.get("rows", [])],
                 "recent_news": _top_news(news, 6)})
    if sid == "financial_performance":
        d = {"annual": _rows(fund, ["revenue", "ebitda", "pat", "eps", "ebitda_margin", "pat_margin"]),
             "growth": fund.get("growth"), "coverage": fund.get("coverage"),
             "data_warnings": fund.get("data_warnings")}
        if "quarterly" in params and fund.get("quarterly"):
            q = fund["quarterly"]
            d["quarterly"] = {"periods": q["periods"][-6:], **{k: v[-6:] for k, v in q["rows"].items()}}
            d["quarterly_summary"] = fund.get("quarterly_summary")
        return ("Revenue, EBITDA, profit and EPS trends over the period; growth rates (YoY, CAGR); margin direction; "
                "the latest quarter versus the same quarter last year where available.", d)
    if sid == "fundamental_analysis":
        return ("Quality of the business from its returns (ROE, ROCE, ROA), balance sheet (debt/equity, net debt/EBITDA, "
                "interest coverage, liquidity) and cash generation (CFO, FCF, cash conversion, payout).",
                {"is_bank": prof.get("is_bank"),
                 "annual": _rows(fund, ["roe", "roce", "roa", "debt_equity", "net_debt", "net_debt_ebitda",
                                        "interest_coverage", "current_ratio", "cfo", "fcf", "cash_conversion",
                                        "dividend_payout"]),
                 "peer_medians": pick(peers.get("medians"), "roe", "roce", "roa", "debt_equity")})
    if sid == "technical_analysis":
        return ("Interpret the computed indicators: trend (moving averages), momentum (RSI, MACD), volatility "
                "(Bollinger, ATR), trend strength (ADX), volume, support/resistance and Fibonacci levels, and "
                "performance relative to the Nifty 50 and the sector. State the as-of date. Then add one sentence that "
                "combines the technical picture with the fundamental picture (growth and returns) given below.",
                {"technicals": tech, "fundamental_context": {"growth": fund.get("growth"),
                                                              "roe": lat.get("roe"), "pe": val.get("pe")}})
    if sid == "competitor_comparison":
        return ("Compare the company with its sector peers on size, growth, margins, returns, leverage and "
                "valuation; where it leads and lags (use ranks).",
                {"peers": peers.get("rows"), "medians": peers.get("medians"), "company_ranks": peers.get("focus_ranks"),
                 "note": peers.get("note")} if peers else {"available": False, "reason": "peer data not requested"})
    if sid == "management":
        mgmt_news = [n for n in news if n.get("category") == "management"]
        return ("The leadership team as listed, and any management changes or appointments seen in exchange filings "
                "or news. Do not judge individuals' quality without evidence; note what data is unavailable.",
                {"officers": prof.get("officers"), "governance_filings": f.get("governance_events", [])[:12],
                 "management_news": _top_news(mgmt_news, 8)})
    if sid == "corporate_governance":
        gov_news = [n for n in news if n.get("category") in ("legal_regulatory", "management", "financial_distress")]
        return ("Governance signals: promoter holding and changes, pledges if reported, governance-related filings "
                "(auditor, director or KMP changes, SEBI matters, insider trading disclosures) and related news. "
                "Related-party transaction details are not in the data; say so.",
                {"shareholding": f.get("shareholding"), "governance_filings": f.get("governance_events", [])[:15],
                 "related_news": _top_news(gov_news, 8)})
    if sid == "news":
        return ("The most important recent developments, ordered by importance (critical, then important, then "
                "informational). For each important item explain why it matters. Distinguish verified filings from "
                "media reports and unconfirmed reports.",
                {"classified_news": _top_news(news, 15),
                 "exchange_filings": [pick(e, "published_at", "type", "title") for e in f.get("events", [])[:10]],
                 "upcoming_events": f.get("upcoming_events")})
    if sid == "risk":
        return ("Key risks under four headings: business, financial (leverage, coverage, liquidity, cash flow), "
                "regulatory/legal, and governance; plus market risk (volatility, drawdown, beta) and valuation risk "
                "versus peers. Use the evidence given; mark general industry risks as model_background.",
                {"leverage": {m: lat.get(m) for m in ("debt_equity", "net_debt_ebitda", "interest_coverage",
                                                       "current_ratio", "cash_conversion") if lat.get(m)},
                 "market_risk": pick(tech, "volatility_1y_pct", "max_drawdown_1y_pct", "beta_1y_vs_nifty50", "trend"),
                 "valuation_vs_peers": {"pe": val.get("pe"), "peer_median_pe": (peers.get("medians") or {}).get("pe"),
                                        "pb": val.get("pb"), "peer_median_pb": (peers.get("medians") or {}).get("pb")},
                 "negative_or_material_news": _top_news(news, 8, ("critical", "important")),
                 "governance_filings": f.get("governance_events", [])[:8],
                 "shareholding_change": (f.get("shareholding") or {}).get("promoter_change_pct_points"),
                 "data_gaps": (fund.get("coverage") or {}).get("missing_metrics"), "is_bank": prof.get("is_bank"),
                 "data_warnings": fund.get("data_warnings")})
    if sid == "valuation":
        return ("Current valuation on P/E, P/B, EV/EBITDA and PEG, explained against growth and returns and against "
                "peer medians and ranks. Mention the EPS basis. Note any difference from Yahoo-reported multiples. "
                "No price targets.",
                {"valuation": val, "growth": pick(fund.get("growth"), "eps", "pat", "revenue"),
                 "data_warnings": fund.get("data_warnings"),
                 "roe": lat.get("roe"),
                 "peer_medians": pick(peers.get("medians"), "pe", "pb", "ev_ebitda", "dividend_yield_pct"),
                 "company_ranks": pick(peers.get("focus_ranks"), "pe", "pb", "ev_ebitda")})
    if sid == "scenario":
        return ("Explain the bull, base and bear illustrations: the assumptions, the method and the implied outcomes, "
                "and what would have to happen for each. Stress that these are illustrations, not forecasts or "
                "targets.", {"scenario": f.get("scenario")})
    raise KeyError(sid)


# --------------------------------------------------------------------------- sector
def sector_section(sid: str, f: dict, params: list[str]) -> tuple[str, dict]:
    s, agg, it = f["sector"], f["aggregates"], f.get("index_technicals", {})
    news = f.get("news_classified") or []
    leaders = [pick(c, "name", "symbol", "market_cap_cr", "weight_in_group_pct", "industry") for c in f["constituents"][:10]]
    if sid == "sector_overview":
        return ("Overview of the sector in India: what it covers, its listed universe (constituents, combined market "
                "cap, concentration), how the sector index has performed versus the Nifty 50, and its current trend. "
                "Market-size figures are not in the data; if you discuss market size use model_background and no "
                "figures.", {"sector": s, "aggregates": agg, "index": _tech_brief(it), "leaders": leaders})
    if sid == "economic_factors":
        return ("Growth drivers and industry-specific economic factors (demand, rates, commodity prices, consumption, "
                "investment cycle, exports) relevant to this sector, using the news and company data where possible "
                "and model_background otherwise.",
                {"sector": s["name"], "aggregates": agg, "recent_news": _top_news(news, 10),
                 "leader_summaries": {k: v["summary"][:300] for k, v in f["leader_profiles"].items()}})
    if sid == "policy_regulation":
        reg = [pick(r, "published_at", "title", "publisher", "source_id") for r in f.get("regulatory", [])]
        pol = [n for n in news if n.get("category") in ("government_policy", "legal_regulatory")]
        return ("Government policies, regulators and recent regulatory developments affecting the sector. Use the "
                "regulator releases and policy news given; describe the general regulatory framework as "
                "model_background.", {"sector": s["name"], "regulator_releases": reg, "policy_news": _top_news(pol, 8)})
    if sid == "major_companies":
        return ("The major listed companies, their scale and what distinguishes each (business mix, position).",
                {"leaders": leaders, "profiles": {k: pick(v, "name", "industry", "summary", "trend")
                                                  for k, v in f["leader_profiles"].items()}})
    if sid == "competitor_comparison":
        return ("Compare the leading companies on growth, margins, returns, leverage, valuation and 1-year return; "
                "who leads and lags on each measure.",
                {"peers": f["peers"]["rows"], "medians": f["peers"]["medians"]})
    if sid == "leaders_financials":
        rows, extremes = leader_financials(f)
        return ("Financial performance of the leading companies: growth, margins and returns. Cover the companies "
                "as a group (at least the five largest), using leads_and_lags for who is strongest and weakest on each "
                "measure. Write 3-4 paragraphs: growth, profitability and returns, then the spread across the group.",
                {"companies": rows, "leads_and_lags": extremes, "group_medians": agg})
    if sid == "technical_analysis":
        return ("The sector index's technical picture: trend, momentum, volatility and relative performance versus the "
                "Nifty 50, as of the date given.", {"index_technicals": it})
    if sid == "technology_disruption":
        return ("Emerging technologies and disruptive forces relevant to this sector in India. Use news items where "
                "available; otherwise model_background, stated generally.",
                {"sector": s["name"], "recent_news": _top_news(news, 10),
                 "leader_summaries": {k: v["summary"][:300] for k, v in f["leader_profiles"].items()}})
    if sid == "news":
        return ("Most important recent sector developments by importance, with why each matters.",
                {"classified_news": _top_news(news, 15),
                 "leader_filings": [pick(e, "symbol", "published_at", "type", "title") for e in f.get("events", [])[:15]]})
    if sid == "sector_risks":
        return ("Industry challenges and risks: cyclical, regulatory, competitive, financial (leverage in the group), "
                "and market risk of the index (volatility, drawdown).",
                {"aggregates": agg, "index_risk": pick(it, "volatility_1y_pct", "max_drawdown_1y_pct",
                                                        "beta_1y_vs_nifty50", "trend"),
                 "material_news": _top_news(news, 8, ("critical", "important")),
                 "regulator_releases": [pick(r, "title", "published_at") for r in f.get("regulatory", [])[:6]]})
    if sid == "outlook":
        return ("A balanced future growth outlook: what supports growth, what could hold it back, and what to monitor. "
                "No recommendations.", {"aggregates": agg, "index": _tech_brief(it), "recent_news": _top_news(news, 8)})
    raise KeyError(sid)


# --------------------------------------------------------------------------- comparison
def comparison_section(sid: str, f: dict, params: list[str]) -> tuple[str, dict]:
    cos = f["companies"]
    news = f.get("news_classified") or []
    if sid == "company_profiles":
        return ("A short profile of each company: business, scale and positioning.",
                {s: {**pick(c["profile"], "name", "industry", "nifty_sector"),
                     "business_summary": (c["profile"].get("business_summary") or "")[:600],
                     "market_cap_cr": c["fundamentals"].get("valuation", {}).get("market_cap_cr")}
                 for s, c in cos.items()})
    if sid == "financial_performance":
        return ("Compare revenue, profit and margin trends and growth rates across the companies.",
                {s: {"name": c["profile"]["short_name"], "growth": c["fundamentals"].get("growth"),
                     "annual": _rows(c["fundamentals"], ["revenue", "pat", "ebitda_margin", "pat_margin"])}
                 for s, c in cos.items()})
    if sid == "fundamental_analysis":
        return ("Compare return ratios, leverage and cash generation; who has the stronger balance sheet and "
                "economics.", {"matrix": f["peers"]["rows"], "medians": f["peers"]["medians"],
                               "ranks": f["peers"]["ranks"]})
    if sid == "valuation":
        return ("Compare valuation multiples in the light of growth and returns. No price targets.",
                {s: {"name": c["profile"]["short_name"], "valuation": c["fundamentals"].get("valuation"),
                     "eps_growth": (c["fundamentals"].get("growth") or {}).get("eps")} for s, c in cos.items()})
    if sid == "technical_analysis":
        return ("Compare trend, momentum and relative performance of the stocks as of the dates given.",
                {s: {"name": c["profile"]["short_name"], **_tech_brief(c["technicals"])} for s, c in cos.items()})
    if sid == "news":
        return ("The most important recent developments for each company, by importance, with why each matters.",
                {"classified_news": _top_news(news, 15)})
    if sid == "risk":
        return ("Compare the main risks of each company: financial, business, regulatory/governance and market risk.",
                {s: {"name": c["profile"]["short_name"],
                     "leverage": {m: (c["fundamentals"].get("latest") or {}).get(m)
                                  for m in ("debt_equity", "interest_coverage", "net_debt_ebitda")},
                     "market": pick(c["technicals"], "volatility_1y_pct", "max_drawdown_1y_pct", "beta_1y_vs_nifty50"),
                     "material_news": _top_news([n for n in news if s in (n.get("symbols") or [s])], 4,
                                                ("critical", "important"))}
                 for s, c in cos.items()})
    raise KeyError(sid)


# --------------------------------------------------------------------------- portfolio
def portfolio_section(sid: str, f: dict, params: list[str]) -> tuple[str, dict]:
    p = f["portfolio"]
    news = f.get("news_classified") or []
    if sid == "portfolio_overview":
        return ("Portfolio value, P&L, allocation by sector and concentration; diversification observations. No advice "
                "to buy or sell.", {"totals": p["totals"], "allocation": p["allocation"],
                                    "concentration": p["concentration"],
                                    "positions": [pick(x, "symbol", "weight_pct", "pnl_pct", "sector") for x in p["positions"]]})
    if sid == "holding_reviews":
        return ("For each holding, two or three sentences: business momentum (growth), quality (ROE), valuation, "
                "technical trend and any material news. One paragraph per holding (or per small group).",
                {s: {"name": h["name"], "growth": pick(h["growth"], "revenue", "pat"),
                     "roe": (h["latest"].get("roe") or {}).get("value"), "pe": (h["valuation"] or {}).get("pe"),
                     "trend": h["technicals"].get("trend"), "returns_1y": (h["technicals"].get("returns_pct") or {}).get("1y"),
                     "position": next((pick(x, "weight_pct", "pnl_pct") for x in p["positions"] if x["symbol"] == s), {})}
                 for s, h in f["holdings"].items()})
    if sid == "technical_analysis":
        return ("Technical state of the holdings: which are in uptrends/downtrends, momentum extremes and notable "
                "signals.", {s: {"name": h["name"], **{k: v for k, v in h["technicals"].items() if k != "events"}}
                             for s, h in f["holdings"].items()})
    if sid == "news":
        return ("Important recent developments across the holdings, by importance, with why each matters.",
                {"classified_news": _top_news(news, 20)})
    if sid == "risk":
        return ("Portfolio risks: concentration (position and sector), holdings with weak balance sheets or "
                "negative trends, and material news.",
                {"concentration": p["concentration"], "allocation": p["allocation"],
                 "holdings": {s: {"debt_equity": (h["latest"].get("debt_equity") or {}).get("value"),
                                  "trend": h["technicals"].get("trend")} for s, h in f["holdings"].items()},
                 "material_news": _top_news(news, 10, ("critical", "important"))})
    raise KeyError(sid)


SECTION_FACTS = {"company": company_section, "sector": sector_section, "comparison": comparison_section,
                 "portfolio": portfolio_section}

# Tables and charts attached to each section (ids from tables.build_tables / charts.build_charts).
ASSETS: dict[str, dict[str, dict]] = {
    "company": {
        "executive_summary": {"tables": ["key_metrics"], "charts": ["price_ma"]},
        "company_overview": {"tables": ["key_metrics"], "charts": []},
        "industry": {"tables": [], "charts": ["rebased"]},
        "financial_performance": {"tables": ["annual_financials", "growth", "quarterly"], "charts": ["revenue_pat", "margins"]},
        "fundamental_analysis": {"tables": ["ratios"], "charts": ["returns_ratios", "leverage", "cashflow"]},
        "technical_analysis": {"tables": ["technical_snapshot", "levels", "returns"], "charts": ["price_ma", "rsi_macd"]},
        "competitor_comparison": {"tables": ["peers"], "charts": ["peer_bars"]},
        "management": {"tables": ["officers"], "charts": []},
        "corporate_governance": {"tables": ["shareholding", "governance_events"], "charts": []},
        "news": {"tables": ["news", "filings"], "charts": []},
        "risk": {"tables": [], "charts": []},
        "valuation": {"tables": ["valuation", "valuation_crosscheck"], "charts": []},
        "scenario": {"tables": ["scenario"], "charts": ["scenario"]},
    },
    "sector": {
        "executive_summary": {"tables": ["sector_summary"], "charts": ["rebased"]},
        "sector_overview": {"tables": ["sector_summary", "returns"], "charts": ["rebased"]},
        "major_companies": {"tables": ["constituents"], "charts": ["sector_mcap"]},
        "competitor_comparison": {"tables": ["peers"], "charts": ["peer_bars"]},
        "leaders_financials": {"tables": ["leaders_financials"], "charts": ["peer_scatter"]},
        "policy_regulation": {"tables": ["regulatory"], "charts": []},
        "technical_analysis": {"tables": ["returns"], "charts": ["price_ma"]},
        "news": {"tables": ["news"], "charts": []},
    },
    "comparison": {
        "executive_summary": {"tables": ["peers"], "charts": ["rebased"]},
        "financial_performance": {"tables": ["growth"], "charts": ["peer_bars"]},
        "fundamental_analysis": {"tables": ["peers"], "charts": ["peer_scatter"]},
        "technical_analysis": {"tables": ["technical_comparison"], "charts": ["rebased"]},
        "news": {"tables": ["news"], "charts": []},
    },
    "portfolio": {
        "executive_summary": {"tables": ["portfolio_summary"], "charts": ["allocation"]},
        "portfolio_overview": {"tables": ["positions", "allocation"], "charts": ["allocation", "position_pnl"]},
        "holding_reviews": {"tables": ["holding_metrics"], "charts": []},
        "technical_analysis": {"tables": ["holding_metrics"], "charts": ["rebased"]},
        "news": {"tables": ["news"], "charts": []},
    },
}


def summary_facts(f: dict) -> dict:
    """Headline numbers for the executive summary and conclusion."""
    t = f["type"]
    if t == "company":
        fund, tech = f["fundamentals"], f["technicals"]
        return {"company": pick(f["profile"], "name", "symbol", "industry"),
                "valuation": pick(fund.get("valuation"), "price", "market_cap_cr", "pe", "pb", "ev_ebitda", "peg"),
                "growth": fund.get("growth"), "latest": pick(fund.get("latest"), "roe", "roce", "debt_equity", "pat_margin"),
                "technical": pick(tech, "as_of", "trend", "rsi14", "returns_pct"),
                "peer_ranks": (f.get("peers") or {}).get("focus_ranks"),
                "scenario_base": ((f.get("scenario") or {}).get("cases") or {}).get("base")}
    if t == "sector":
        return {"sector": f["sector"], "aggregates": f["aggregates"], "index": _tech_brief(f.get("index_technicals", {}))}
    if t == "comparison":
        return {"matrix": f["peers"]["rows"], "medians": f["peers"]["medians"]}
    return {"totals": f["portfolio"]["totals"], "concentration": f["portfolio"]["concentration"]}
