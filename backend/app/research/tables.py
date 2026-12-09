"""Deterministic report tables built straight from the FactSheet (numbers never pass through the LLM)."""
from __future__ import annotations

from app.analytics.fundamentals import unit_of
from app.analytics.metrics_catalog import METRICS
from app.agents.news import CATEGORY_LABELS, SEVERITY_ORDER
from app.research.fmt import DASH, fmt


def T(tid: str, title: str, columns: list[str], rows: list[list[str]], note: str | None = None) -> dict:
    return {"id": tid, "title": title, "columns": columns, "rows": rows, "note": note}


def label(metric: str) -> str:
    return METRICS.get(metric, {}).get("label", metric.replace("_", " ").title())


def _statement_table(tid, title, block, metrics, note=None):
    if not block or not block.get("rows"):
        return None
    present = [m for m in metrics if m in block["rows"]]
    # drop periods with no data in any shown metric (the free source has gaps in quarterly history)
    keep = [i for i, _ in enumerate(block["periods"])
            if any(block["rows"][m][i] is not None for m in present if i < len(block["rows"][m]))]
    rows = [[label(m)] + [fmt(block["rows"][m][i], unit_of(m)) for i in keep] for m in present]
    return T(tid, title, ["Metric"] + [block["periods"][i] for i in keep], rows, note) if rows and keep else None


# --------------------------------------------------------------------------- company tables
def company_tables(f: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    fund, tech, prof = f.get("fundamentals", {}), f.get("technicals", {}), f.get("profile", {})
    val = fund.get("valuation", {}) if fund.get("available") else {}
    latest = fund.get("latest", {})

    def lv(m):
        return (latest.get(m) or {}).get("value")

    km = [
        ["Last price", fmt(val.get("price") or tech.get("close"), "INR"), tech.get("as_of") or DASH],
        ["Market capitalisation", fmt(val.get("market_cap_cr"), "INR_CR"), "Price x shares outstanding"],
        ["P/E", fmt(val.get("pe"), "x"), val.get("eps_basis") or DASH],
        ["P/B", fmt(val.get("pb"), "x"), "Latest FY equity"],
        ["EV / EBITDA", fmt(val.get("ev_ebitda"), "x"), val.get("ev_ebitda_basis") or DASH],
        ["ROE", fmt(lv("roe"), "pct"), fund.get("coverage", {}).get("last", DASH)],
        ["ROCE", fmt(lv("roce"), "pct"), fund.get("coverage", {}).get("last", DASH)],
        ["Debt / equity", fmt(lv("debt_equity"), "x"), fund.get("coverage", {}).get("last", DASH)],
        ["Dividend yield", fmt(val.get("dividend_yield_pct"), "pct", 2), "Trailing"],
        ["52-week high / low", f"{fmt((tech.get('week52') or {}).get('high'), 'INR')} / {fmt((tech.get('week52') or {}).get('low'), 'INR')}", DASH],
        ["1-year return", fmt((tech.get("returns_pct") or {}).get("1y"), "pct_signed"), "Price, adjusted"],
    ]
    if prof.get("is_bank"):
        km = [r for r in km if r[0] not in ("EV / EBITDA", "ROCE", "Debt / equity")]
    out["key_metrics"] = T("key_metrics", "Key metrics", ["Measure", "Value", "Basis / period"], km)

    if fund.get("available"):
        a = fund["annual"]
        t = _statement_table("annual_financials", "Annual financial summary (INR crore)", a,
                             ["revenue", "ebitda", "ebit", "pat", "eps", "ebitda_margin", "pat_margin"],
                             "Fiscal years end in March. EPS in INR.")
        if t:
            out["annual_financials"] = t
        t = _statement_table("ratios", "Returns, leverage and cash flow", a,
                             ["roe", "roce", "roa", "debt_equity", "net_debt", "net_debt_ebitda", "interest_coverage",
                              "current_ratio", "cfo", "capex", "fcf", "cash_conversion", "dividend_payout"])
        if t:
            out["ratios"] = t
        if fund.get("quarterly"):
            q = fund["quarterly"]
            qb = {"periods": q["periods"][-8:], "rows": {k: v[-8:] for k, v in q["rows"].items()}}
            t = _statement_table("quarterly", "Quarterly results (INR crore)", qb,
                                 ["revenue", "ebitda", "pat", "eps", "ebitda_margin", "pat_margin"])
            if t:
                out["quarterly"] = t
        g = fund.get("growth", {})
        rows = []
        for m, blk in g.items():
            rows.append([label(m), fmt(blk.get("yoy_pct"), "pct_signed"), fmt(blk.get("cagr_3y_pct"), "pct_signed"),
                         fmt(blk.get("cagr_5y_pct"), "pct_signed"),
                         f"{fmt((blk.get('cagr_max') or {}).get('pct'), 'pct_signed')} ({(blk.get('cagr_max') or {}).get('from', '')}-{(blk.get('cagr_max') or {}).get('to', '')})"])
        if rows:
            out["growth"] = T("growth", "Growth", ["Metric", "YoY", "3y CAGR", "5y CAGR", "Longest available"], rows)
        vrows = [["P/E", fmt(val.get("pe"), "x")], ["P/B", fmt(val.get("pb"), "x")],
                 ["EV / EBITDA", fmt(val.get("ev_ebitda"), "x")], ["PEG", fmt(val.get("peg"), "x")],
                 ["Earnings yield", fmt(val.get("earnings_yield_pct"), "pct")],
                 ["Dividend yield", fmt(val.get("dividend_yield_pct"), "pct", 2)],
                 ["Book value per share", fmt(val.get("book_value_per_share"), "INR")]]
        peers = f.get("peers")
        if peers:
            med = peers.get("medians", {})
            fr = peers.get("focus_ranks", {})
            colmap = {"P/E": "pe", "P/B": "pb", "EV / EBITDA": "ev_ebitda", "Dividend yield": "dividend_yield_pct"}
            for r in vrows:
                c = colmap.get(r[0])
                r.append(fmt(med.get(c), "pct" if c == "dividend_yield_pct" else "x") if c else DASH)
                rk = fr.get(c) if c else None
                r.append(f"{rk['rank']} of {rk['of']}" if rk else DASH)
            out["valuation"] = T("valuation", "Valuation", ["Measure", "Company", "Peer median", "Rank (1 = cheapest)"],
                                 vrows, "Multiples computed from last close and reported financials.")
        else:
            out["valuation"] = T("valuation", "Valuation", ["Measure", "Company"], vrows)
        yr = val.get("yahoo_reported") or {}
        if yr:
            out["valuation_crosscheck"] = T("valuation_crosscheck", "Cross-check: multiples reported by Yahoo Finance",
                                            ["Measure", "Reported"], [[k, fmt(v, "x")] for k, v in yr.items()])

    if tech.get("available"):
        sma, macd = tech["sma"], tech["macd"]
        rows = [
            ["Trend (price vs 50/200-day SMA)", tech["trend"].title()],
            ["SMA 20 / 50 / 200", f"{fmt(sma['sma20'], 'INR')} / {fmt(sma['sma50'], 'INR')} / {fmt(sma['sma200'], 'INR')}"],
            ["RSI (14)", fmt(tech["rsi14"], None, 1)],
            ["MACD / signal / histogram", f"{fmt(macd['macd'], None)} / {fmt(macd['signal'], None)} / {fmt(macd['hist'], None)}"],
            ["Bollinger (20, 2) upper / lower", f"{fmt(tech['bollinger']['upper'], 'INR')} / {fmt(tech['bollinger']['lower'], 'INR')}"],
            ["ATR (14)", f"{fmt(tech['atr14'], 'INR')} ({fmt(tech['atr_pct'], 'pct')} of price)"],
            ["ADX (14)", fmt(tech["adx14"]["adx"], None, 1)],
            ["VWAP (20-day rolling)", fmt(tech["vwap20"], "INR")],
            ["Volume vs 20-day average", fmt(tech["volume"]["ratio"], "x")],
            ["From 52-week high / low", f"{fmt(tech['week52']['from_high_pct'], 'pct_signed')} / {fmt(tech['week52']['from_low_pct'], 'pct_signed')}"],
            ["Volatility (1y, annualised)", fmt(tech.get("volatility_1y_pct"), "pct")],
            ["Max drawdown (1y)", fmt(tech.get("max_drawdown_1y_pct"), "pct")],
        ]
        if tech.get("beta_1y_vs_nifty50") is not None:
            rows.append(["Beta vs Nifty 50 (1y)", fmt(tech["beta_1y_vs_nifty50"], None)])
        out["technical_snapshot"] = T("technical_snapshot", f"Technical snapshot (as of {tech['as_of']})",
                                      ["Indicator", "Value"], rows)
        lv_rows = [[f"Support {i + 1}", fmt(s["level"], "INR"), fmt(s["distance_pct"], "pct_signed")]
                   for i, s in enumerate(tech["levels"]["supports"])]
        lv_rows += [[f"Resistance {i + 1}", fmt(s["level"], "INR"), fmt(s["distance_pct"], "pct_signed")]
                    for i, s in enumerate(tech["levels"]["resistances"])]
        fib = tech["fibonacci"]
        lv_rows += [[f"Fibonacci {lv['ratio'] * 100:.1f}%", fmt(lv["level"], "INR"), DASH] for lv in fib["levels"][1:-1]]
        out["levels"] = T("levels", "Price levels", ["Level", "Price", "Distance from last close"], lv_rows,
                          f"Fibonacci on the 1-year {fib['direction']} swing {fmt(fib['swing_low'], 'INR')} to {fmt(fib['swing_high'], 'INR')}.")
        ret = tech.get("returns_pct", {})
        rel = tech.get("relative_return_vs_nifty50_pct", {})
        rels = tech.get("relative_return_vs_sector_pct", {})
        out["returns"] = T("returns", "Price returns", ["Period", "Return", "vs Nifty 50", "vs sector index"],
                           [[k, fmt(v, "pct_signed"), fmt(rel.get(k), "pct_signed"), fmt(rels.get(k), "pct_signed")]
                            for k, v in ret.items()], "Relative = stock return minus index return (percentage points).")

    if f.get("peers"):
        out["peers"] = peer_table(f["peers"])
    sh = f.get("shareholding") or {}
    if sh.get("history"):
        out["shareholding"] = T("shareholding", "Shareholding pattern (NSE filings)", ["As of", "Promoter", "Public"],
                                [[h["as_of"], fmt(h["promoter_pct"], "pct", 2), fmt(h["public_pct"], "pct", 2)]
                                 for h in sh["history"][-8:]])
    elif sh.get("yahoo_snapshot"):
        s = sh["yahoo_snapshot"]
        out["shareholding"] = T("shareholding", "Holder breakdown", ["Holder group", "Share"],
                                [["Insiders / promoters", fmt(s["insiders_promoters_pct"], "pct", 2)],
                                 ["Institutions", fmt(s["institutions_pct"], "pct", 2)]], s["note"])
    if prof.get("officers"):
        out["officers"] = T("officers", "Key management (as listed by Yahoo Finance)", ["Name", "Title"],
                            [[o.get("name") or DASH, o.get("title") or DASH] for o in prof["officers"]])
    if f.get("governance_events"):
        out["governance_events"] = events_table("governance_events", "Governance-related exchange filings",
                                                f["governance_events"][:12])
    if f.get("news_classified"):
        out["news"] = news_table(f["news_classified"])
    if f.get("events"):
        out["filings"] = events_table("filings", "Recent exchange filings", f["events"][:15])
    if (f.get("scenario") or {}).get("available"):
        out["scenario"] = scenario_table(f["scenario"])
    return out


def peer_table(m: dict, title: str = "Peer comparison") -> dict:
    cols = m["columns"]
    rows = []
    for r in m["rows"]:
        name = r.get("name", r["symbol"])
        rows.append([f"{name} ({r['symbol']})" + (" *" if r["symbol"] == m.get("focus") else "")] +
                    [fmt(r.get(c["id"]), c["unit"]) for c in cols])
    rows.append(["Median"] + [fmt(m["medians"].get(c["id"]), c["unit"]) for c in cols])
    note = m.get("note", "")
    if m.get("focus"):
        note = "* = subject company. " + note
    return T("peers", title, ["Company"] + [c["label"] for c in cols], rows, note)


def events_table(tid: str, title: str, events: list[dict]) -> dict:
    return T(tid, title, ["Date", "Type", "Filing"],
             [[(e.get("published_at") or "")[:10], e["type"].replace("_", " "), e["title"][:160]] for e in events])


def news_table(items: list[dict], limit: int = 15) -> dict:
    rel = [i for i in items if i.get("relevant", True)]
    rel.sort(key=lambda i: (SEVERITY_ORDER.get(i.get("severity"), 3), -(len(i.get("published_at") or ""))))
    rows = [[(i.get("published_at") or "")[:10], (i.get("severity") or "").title(),
             CATEGORY_LABELS.get(i.get("category"), "Other"), (i.get("verification") or "").title(),
             (i.get("summary") or i.get("title") or "")[:180], f"[{i['source_id']}]" if i.get("source_id") else DASH]
            for i in rel[:limit]]
    return T("news", "News and developments (classified)", ["Date", "Severity", "Category", "Status", "Summary", "Source"],
             rows, "Severity: Critical / Important / Informational. Status: Verified = exchange or regulator filing; "
                   "Reported = media; Unconfirmed = rumour or speculation.")


def scenario_table(s: dict) -> dict:
    yrs = s["horizon_years"]
    rows = []
    for name in ("bear", "base", "bull"):
        c = s["cases"][name]
        a = c["assumptions"]
        rows.append([name.title(), fmt(a["revenue_growth_pct"], "pct"), fmt(a["pat_margin_pct"], "pct"),
                     fmt(a["exit_pe"], "x", 1), fmt(c.get(f"eps_year{yrs}"), "INR"),
                     fmt(c.get("implied_value_per_share"), "INR"), fmt(c.get("implied_annualised_pct"), "pct_signed")])
    return T("scenario", f"Scenario analysis ({yrs}-year illustration)",
             ["Case", "Revenue growth p.a.", "Net margin", "Exit P/E", f"EPS year {yrs}", "Implied value / share",
              "Implied p.a. change"], rows, s["caveat"])


# --------------------------------------------------------------------------- sector / comparison / portfolio
LEADER_MEASURES = [  # (key, label, unit)
    ("revenue_cr", "Revenue (latest FY)", "INR_CR"), ("revenue_yoy_pct", "Revenue YoY", "pct_signed"),
    ("revenue_cagr_3y_pct", "Revenue 3y CAGR", "pct_signed"), ("pat_yoy_pct", "PAT YoY", "pct_signed"),
    ("pat_cagr_3y_pct", "PAT 3y CAGR", "pct_signed"), ("pat_margin_pct", "Net margin", "pct"),
    ("roe_pct", "ROE", "pct"), ("roa_pct", "ROA", "pct"),
]


def leader_financials(f: dict) -> tuple[list[dict], dict]:
    """One flat row per leading company plus who leads and lags on each measure (computed here, not by the LLM)."""
    rows = []
    for sym, v in f.get("leader_profiles", {}).items():
        g, lt = v.get("growth") or {}, v.get("latest") or {}

        def latest(m):
            return (lt.get(m) or {}).get("value")

        rows.append({
            "symbol": sym, "name": " ".join(v["name"].split()), "fiscal_year": (lt.get("revenue") or {}).get("period"),
            "revenue_cr": latest("revenue"),
            "revenue_yoy_pct": (g.get("revenue") or {}).get("yoy_pct"),
            "revenue_cagr_3y_pct": (g.get("revenue") or {}).get("cagr_3y_pct"),
            "pat_yoy_pct": (g.get("pat") or {}).get("yoy_pct"),
            "pat_cagr_3y_pct": (g.get("pat") or {}).get("cagr_3y_pct"),
            "pat_margin_pct": latest("pat_margin"), "roe_pct": latest("roe"), "roa_pct": latest("roa"),
        })
    rows.sort(key=lambda r: -(r["revenue_cr"] or 0))
    extremes = {}
    for key, label_, _ in LEADER_MEASURES[1:]:
        have = [r for r in rows if r.get(key) is not None]
        if len(have) >= 2:
            hi, lo = max(have, key=lambda r: r[key]), min(have, key=lambda r: r[key])
            extremes[label_] = {"highest": f"{hi['name']} ({hi[key]:.1f}%)", "lowest": f"{lo['name']} ({lo[key]:.1f}%)",
                                "spread_pct_points": round(hi[key] - lo[key], 1)}
    return rows, extremes


def sector_tables(f: dict) -> dict[str, dict]:
    out = {}
    s = f["sector"]
    out["sector_summary"] = T("sector_summary", "Sector at a glance", ["Measure", "Value"], [
        ["Constituents tracked", str(s["constituent_count"])],
        ["Combined market cap", fmt(s["total_market_cap_cr"], "INR_CR")],
        ["Top-3 share of market cap", fmt(s["top3_share_of_market_cap_pct"], "pct")],
        ["Median ROE (leaders)", fmt(f["aggregates"].get("median_roe"), "pct")],
        ["Median P/E (leaders)", fmt(f["aggregates"].get("median_pe"), "x")],
        ["Median revenue CAGR (leaders)", fmt(f["aggregates"].get("median_revenue_cagr"), "pct")],
        ["Median 1-year return (leaders)", fmt(f["aggregates"].get("median_1y_return"), "pct_signed")],
    ])
    out["constituents"] = T("constituents", "Constituents by market capitalisation",
                            ["Company", "Market cap", "Share of group", "Industry"],
                            [[f"{c['name']} ({c['symbol']})", fmt(c["market_cap_cr"], "INR_CR"),
                              fmt(c["weight_in_group_pct"], "pct"), c.get("industry") or DASH]
                             for c in f["constituents"][:20]])
    out["peers"] = peer_table(f["peers"], "Leading companies compared")
    lrows, _ = leader_financials(f)
    if lrows:
        out["leaders_financials"] = T("leaders_financials", "Financial performance of leading companies",
                                      ["Company"] + [lab for _, lab, _ in LEADER_MEASURES],
                                      [[f"{r['name']} ({r['symbol']})"] + [fmt(r[k], u) for k, _, u in LEADER_MEASURES]
                                       for r in lrows], "Latest fiscal year per company; growth from reported statements.")
    it = f.get("index_technicals") or {}
    if it.get("available"):
        rel = it.get("relative_return_vs_nifty50_pct", {})
        out["returns"] = T("returns", f"Sector index returns ({s['index_ticker']})", ["Period", "Index", "vs Nifty 50"],
                           [[k, fmt(v, "pct_signed"), fmt(rel.get(k), "pct_signed")] for k, v in it["returns_pct"].items()])
    if f.get("news_classified"):
        out["news"] = news_table(f["news_classified"])
    if f.get("regulatory"):
        out["regulatory"] = T("regulatory", "Recent regulator releases (SEBI / RBI)", ["Date", "Title", "Source"],
                              [[(r.get("published_at") or "")[:10], r["title"][:160], f"[{r['source_id']}]"]
                               for r in f["regulatory"]])
    return out


def comparison_tables(f: dict) -> dict[str, dict]:
    out = {"peers": peer_table(f["peers"], "Side-by-side comparison")}
    rows = []
    for s, c in f["companies"].items():
        t = c.get("technicals", {})
        if t.get("available"):
            rows.append([f"{c['profile']['short_name']} ({s})", t["trend"].title(), fmt(t["rsi14"], None, 1),
                         fmt(t["returns_pct"].get("1y"), "pct_signed"), fmt(t.get("volatility_1y_pct"), "pct"),
                         fmt(t.get("beta_1y_vs_nifty50"), None)])
    if rows:
        out["technical_comparison"] = T("technical_comparison", "Technical comparison",
                                        ["Company", "Trend", "RSI (14)", "1y return", "Volatility", "Beta"], rows)
    growth_rows = []
    for s, c in f["companies"].items():
        g = c["fundamentals"].get("growth", {}) if c["fundamentals"].get("available") else {}
        growth_rows.append([f"{c['profile']['short_name']} ({s})",
                            fmt((g.get("revenue") or {}).get("yoy_pct"), "pct_signed"),
                            fmt((g.get("revenue") or {}).get("cagr_3y_pct"), "pct_signed"),
                            fmt((g.get("pat") or {}).get("yoy_pct"), "pct_signed"),
                            fmt((g.get("pat") or {}).get("cagr_3y_pct"), "pct_signed")])
    out["growth"] = T("growth", "Growth comparison", ["Company", "Revenue YoY", "Revenue 3y CAGR", "PAT YoY", "PAT 3y CAGR"],
                      growth_rows)
    if f.get("news_classified"):
        out["news"] = news_table(f["news_classified"])
    return out


def portfolio_tables(f: dict) -> dict[str, dict]:
    p = f["portfolio"]
    t = p["totals"]
    out = {
        "portfolio_summary": T("portfolio_summary", "Portfolio summary", ["Measure", "Value"], [
            ["Current value", fmt(t["value"], "INR")], ["Invested", fmt(t["cost"], "INR")],
            ["Unrealised P&L", f"{fmt(t['pnl'], 'INR')} ({fmt(t['pnl_pct'], 'pct_signed')})"],
            ["Day P&L", f"{fmt(t['day_pnl'], 'INR')} ({fmt(t['day_pnl_pct'], 'pct_signed')})"],
            ["Positions", str(t["positions"])],
            ["Largest position weight", fmt(p["concentration"]["top1_pct"], "pct")],
            ["Top-3 weight", fmt(p["concentration"]["top3_pct"], "pct")],
        ]),
        "positions": T("positions", "Holdings", ["Symbol", "Qty", "Avg cost", "Price", "Value", "Weight", "P&L", "Day"],
                       [[x["symbol"], fmt(x["quantity"], "count"), fmt(x["avg_price"], "INR"), fmt(x["price"], "INR"),
                         fmt(x["value"], "INR", 0), fmt(x["weight_pct"], "pct"), fmt(x["pnl_pct"], "pct_signed"),
                         fmt(x["day_change_pct"], "pct_signed")] for x in p["positions"]]),
        "allocation": T("allocation", "Sector allocation", ["Sector", "Value", "Weight"],
                        [[a["sector"], fmt(a["value"], "INR", 0), fmt(a["weight_pct"], "pct")] for a in p["allocation"]]),
    }
    rows = []
    for s, h in f["holdings"].items():
        tech = h["technicals"]
        rows.append([s, (tech.get("trend") or DASH).title(), fmt(tech.get("rsi14"), None, 1),
                     fmt((tech.get("returns_pct") or {}).get("1y"), "pct_signed"),
                     fmt((h["valuation"] or {}).get("pe"), "x"), fmt(((h["latest"] or {}).get("roe") or {}).get("value"), "pct")])
    out["holding_metrics"] = T("holding_metrics", "Holding metrics", ["Symbol", "Trend", "RSI", "1y return", "P/E", "ROE"], rows)
    if f.get("news_classified"):
        out["news"] = news_table(f["news_classified"], limit=25)
    return out


def build_tables(f: dict) -> dict[str, dict]:
    return {"company": company_tables, "sector": sector_tables, "comparison": comparison_tables,
            "portfolio": portfolio_tables}[f["type"]](f)
