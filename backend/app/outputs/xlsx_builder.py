"""Financial analysis workbook: raw data, ratios as live Excel formulas, peers, prices and sources."""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

from app.analytics.metrics_catalog import METRICS
from app.config import DISCLAIMER, get_settings
from app.db.models import PriceBar, Report
from app.db.session import session_scope

HEAD = Font(bold=True, color="666666")
TITLE = Font(bold=True, size=14)
FILL = PatternFill("solid", fgColor="F4F8FD")
NUMFMT = {"INR_CR": "#,##0;[Red]-#,##0", "INR": "#,##0.00", "pct": "0.0", "x": "0.00", "count": "#,##0"}

RAW_ROWS = ["revenue", "ebitda", "ebit", "pat", "eps", "total_equity", "total_debt", "cash", "cfo", "capex"]


def _label(m):
    return METRICS.get(m, {}).get("label", m.replace("_", " ").title())


def _autowidth(ws, min_w=10, max_w=60):
    for col in ws.columns:
        width = max((len(str(c.value)) for c in col if c.value is not None), default=min_w)
        ws.column_dimensions[get_column_letter(col[0].column)].width = max(min_w, min(max_w, width + 2))


def _header(ws, row, values):
    for j, v in enumerate(values, start=1):
        c = ws.cell(row=row, column=j, value=v)
        c.font, c.fill = HEAD, FILL


def financials_sheet(wb, title: str, block: dict, quarterly: bool = False):
    ws = wb.create_sheet(title)
    periods = block["periods"]
    ws["A1"] = f"{title} (INR crore unless stated)"
    ws["A1"].font = TITLE
    _header(ws, 3, ["Metric", "Unit"] + periods)
    rows = block["rows"]
    pos: dict[str, int] = {}
    r = 4
    for m in RAW_ROWS:
        if m not in rows:
            continue
        unit = "INR" if m == "eps" else "INR_CR"
        ws.cell(r, 1, _label(m))
        ws.cell(r, 2, "INR" if m == "eps" else "INR crore")
        for j, v in enumerate(rows[m], start=3):
            c = ws.cell(r, j, v)
            c.number_format = NUMFMT[unit]
        pos[m] = r
        r += 1
    r += 1
    ws.cell(r, 1, "Ratios (Excel formulas)").font = HEAD
    r += 1

    def formula_row(name, unit, expr):
        nonlocal r
        ws.cell(r, 1, name)
        ws.cell(r, 2, unit)
        for j in range(len(periods)):
            col = get_column_letter(3 + j)
            c = ws.cell(r, 3 + j, expr(col))
            c.number_format = "0.0" if unit == "%" else "0.00"
        r += 1

    def ref(m, col):
        return f"{col}{pos[m]}"

    if {"ebitda", "revenue"} <= pos.keys():
        formula_row("EBITDA margin", "%", lambda c: f'=IFERROR({ref("ebitda", c)}/{ref("revenue", c)}*100,"")')
    if {"pat", "revenue"} <= pos.keys():
        formula_row("Net margin", "%", lambda c: f'=IFERROR({ref("pat", c)}/{ref("revenue", c)}*100,"")')
    if {"total_debt", "total_equity"} <= pos.keys():
        formula_row("Debt / equity", "x", lambda c: f'=IFERROR({ref("total_debt", c)}/{ref("total_equity", c)},"")')
    if {"cfo", "capex"} <= pos.keys():
        formula_row("Free cash flow", "INR crore", lambda c: f'=IFERROR({ref("cfo", c)}+{ref("capex", c)},"")')
    if {"cfo", "pat"} <= pos.keys():
        formula_row("Cash conversion (CFO / PAT)", "x", lambda c: f'=IFERROR({ref("cfo", c)}/{ref("pat", c)},"")')

    computed = [m for m in ("roe", "roce", "roa", "net_debt_ebitda", "interest_coverage", "current_ratio",
                            "dividend_payout") if m in rows]
    if computed and not quarterly:
        r += 1
        ws.cell(r, 1, "Computed by the application (average balances; see Methodology)").font = HEAD
        r += 1
        for m in computed:
            ws.cell(r, 1, _label(m))
            ws.cell(r, 2, "%" if m in ("roe", "roce", "roa", "dividend_payout") else "x")
            for j, v in enumerate(rows[m], start=3):
                ws.cell(r, j, v).number_format = "0.00"
            r += 1
    ws.freeze_panes = "C4"
    _autowidth(ws)


def table_sheet(wb, title: str, columns: list[str], rows: list[list]):
    ws = wb.create_sheet(title[:31])
    _header(ws, 1, columns)
    for i, row in enumerate(rows, start=2):
        for j, v in enumerate(row, start=1):
            ws.cell(i, j, v)
    ws.freeze_panes = "B2"
    _autowidth(ws)
    return ws


def peers_sheet(wb, matrix: dict, title="Peers"):
    cols = matrix["columns"]
    rows = [[r.get("name"), r["symbol"]] + [r.get(c["id"]) for c in cols] for r in matrix["rows"]]
    rows.append(["Median", ""] + [matrix["medians"].get(c["id"]) for c in cols])
    table_sheet(wb, title, ["Company", "Symbol"] + [f"{c['label']} ({c['unit'].replace('INR_CR', 'INR cr')})" for c in cols], rows)


def prices_sheet(wb, symbol: str, years: int):
    with session_scope() as db:
        bars = db.scalars(select(PriceBar).where(PriceBar.symbol == symbol).order_by(PriceBar.date)).all()
        rows = [[b.date, b.open, b.high, b.low, b.close, b.volume] for b in bars][-252 * years:]
    if rows:
        ws = table_sheet(wb, f"Prices {symbol}", ["Date", "Open", "High", "Low", "Close (adjusted)", "Volume"], rows)
        for row in ws.iter_rows(min_row=2, max_col=1):
            row[0].number_format = "yyyy-mm-dd"


def build(report: Report, facts: dict) -> str:
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = report.title
    ws["A1"].font = TITLE
    ws["A2"] = f"Generated {report.created_at:%d %b %Y %H:%M} UTC"
    ws["A4"] = DISCLAIMER
    ws["A4"].alignment = Alignment(wrap_text=True)
    ws.column_dimensions["A"].width = 120
    r = 6
    for sec in report.sections:
        if sec["id"] == "executive_summary":
            for k in sec.get("key_points", []):
                ws.cell(r, 1, "• " + k)
                r += 1
    r += 1
    for k, v in (report.appendix or {}).get("data_dates", {}).items():
        ws.cell(r, 1, f"{k}: {v}")
        r += 1

    t = facts.get("type")
    if t == "company":
        fund = facts["fundamentals"]
        if fund.get("available"):
            financials_sheet(wb, "Annual", fund["annual"])
            if fund.get("quarterly"):
                financials_sheet(wb, "Quarterly", fund["quarterly"], quarterly=True)
            val = fund["valuation"]
            table_sheet(wb, "Valuation", ["Measure", "Value"], [[k, v] for k, v in val.items()
                                                                 if not isinstance(v, (dict, list))])
        tech = facts.get("technicals", {})
        if tech.get("available"):
            flat = [["As of", tech["as_of"]], ["Trend", tech["trend"]], ["RSI (14)", tech["rsi14"]]]
            flat += [[k.upper(), v] for k, v in tech["sma"].items()]
            flat += [[f"Return {k} (%)", v] for k, v in tech["returns_pct"].items()]
            flat += [["Beta vs Nifty 50", tech.get("beta_1y_vs_nifty50")], ["Volatility 1y (%)", tech.get("volatility_1y_pct")]]
            table_sheet(wb, "Technicals", ["Indicator", "Value"], flat)
        if facts.get("peers"):
            peers_sheet(wb, facts["peers"])
        if (facts.get("scenario") or {}).get("available"):
            sc = facts["scenario"]
            rows = [[n.title(), c["assumptions"]["revenue_growth_pct"], c["assumptions"]["pat_margin_pct"],
                     c["assumptions"]["exit_pe"], c.get(f"eps_year{sc['horizon_years']}"), c.get("implied_value_per_share")]
                    for n, c in sc["cases"].items()]
            table_sheet(wb, "Scenario", ["Case", "Revenue growth %", "Net margin %", "Exit P/E", "EPS", "Implied value"], rows)
        prices_sheet(wb, facts["profile"]["symbol"], facts.get("history_years", 5))
    elif t == "sector":
        peers_sheet(wb, facts["peers"], "Leaders")
        table_sheet(wb, "Constituents", ["Symbol", "Name", "Market cap (INR cr)", "Share of group %", "Industry"],
                    [[c["symbol"], c["name"], c["market_cap_cr"], c["weight_in_group_pct"], c.get("industry")]
                     for c in facts["constituents"]])
    elif t == "comparison":
        peers_sheet(wb, facts["peers"], "Comparison")
        for s, c in facts["companies"].items():
            if c["fundamentals"].get("available"):
                financials_sheet(wb, f"{s} annual"[:31], c["fundamentals"]["annual"])
    elif t == "portfolio":
        p = facts["portfolio"]
        table_sheet(wb, "Positions", ["Symbol", "Quantity", "Avg price", "Price", "Value", "Weight %", "P&L", "P&L %", "Sector"],
                    [[x["symbol"], x["quantity"], x["avg_price"], x["price"], x["value"], x["weight_pct"], x["pnl"],
                      x["pnl_pct"], x["sector"]] for x in p["positions"]])
        table_sheet(wb, "Allocation", ["Sector", "Value", "Weight %"],
                    [[a["sector"], a["value"], a["weight_pct"]] for a in p["allocation"]])

    table_sheet(wb, "Sources", ["#", "Title", "Publisher", "As of", "URL", "Accessed"],
                [[s["id"], s["title"], s.get("publisher"), s.get("as_of"), s.get("url"), s.get("accessed")]
                 for s in report.sources])
    table_sheet(wb, "Methodology", ["Measure", "Definition"],
                [[m["metric"], m["method"]] for m in (report.appendix or {}).get("methodology", [])])

    data = get_settings().data_path
    rel = Path("reports") / report.id / "financial_analysis.xlsx"
    out = data / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return rel.as_posix()
