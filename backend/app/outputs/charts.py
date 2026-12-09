"""Static report charts (PNG) for the PDF, deck and report viewer.

Design rules (dataviz method, reference palette, light mode):
- categorical hues in fixed order; one y-axis per plot (different units -> separate panels);
- 2px-equivalent lines, thin bars, hairline recessive grid, text in ink colors (never series colors);
- legend for >= 2 series plus selective end labels; every chart sits beside a table with the same data.
"""
from __future__ import annotations

import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from app.analytics import technicals as ta  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.research.fmt import indian_group  # noqa: E402

log = logging.getLogger(__name__)

SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
MUTED = "#c2c2c2"
INK, INK2 = "#191919", "#666666"
GRID, AXIS = "#e7e7e7", "#c2c2c2"
POS, NEG = "#257de0", "#ec4647"  # diverging poles (blue <-> red)

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": AXIS, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "axes.spines.top": False, "axes.spines.right": False, "axes.titlesize": 10, "axes.titlecolor": INK,
    "axes.titleweight": "bold", "axes.titlelocation": "left", "legend.frameon": False, "legend.fontsize": 8,
    "figure.facecolor": "white", "axes.facecolor": "white", "savefig.dpi": 160, "axes.axisbelow": True,
})
LW = 1.6


class ChartSet:
    def __init__(self, job_id: str):
        self.rel_dir = Path("charts") / job_id
        self.dir = get_settings().data_path / self.rel_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self.items: dict[str, dict] = {}

    def save(self, fig, cid: str, title: str, caption: str):
        fig.tight_layout()
        path = self.dir / f"{cid}.png"
        fig.savefig(path, bbox_inches="tight")
        plt.close(fig)
        self.items[cid] = {"path": (self.rel_dir / f"{cid}.png").as_posix(), "title": title, "caption": caption}


def _legend_top(ax, ncol: int):
    """Legend in a row above the plot area (never over the data); the title moves up to make room."""
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=ncol, frameon=False, borderaxespad=0.2,
              handlelength=1.6, columnspacing=1.2)
    title = ax.get_title(loc="left")  # titles are left-aligned (rcParams axes.titlelocation)
    if title:
        ax.set_title(title, loc="left", pad=24)


def _end_label(ax, x, y, text):
    ax.annotate(text, (x, y), xytext=(4, 0), textcoords="offset points", va="center", fontsize=8, color=INK)


def _crore_axis(ax):
    ax.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
        lambda v, _: f"{v / 1e5:.1f}L" if abs(v) >= 1e5 else indian_group(v)))


# --------------------------------------------------------------------------- price-based
def price_ma(cs: ChartSet, df: pd.DataFrame, name: str, cid="price_ma"):
    d = df.tail(504)
    if len(d) < 30:
        return
    ind = ta.compute_indicators(df).loc[d.index]
    fig, ax = plt.subplots(figsize=(8, 3.4))
    for col, lbl, color in (("close", "Close", SERIES[0]), ("sma50", "50-day SMA", SERIES[1]),
                            ("sma200", "200-day SMA", SERIES[2])):
        s = ind[col].dropna()
        if s.empty:
            continue
        ax.plot(s.index, s.values, color=color, lw=LW if col == "close" else LW * 0.8, label=lbl)
    last = ind["close"].iloc[-1]
    ax.scatter([ind.index[-1]], [last], s=24, color=SERIES[0], edgecolor="white", linewidth=1.2, zorder=3)
    _end_label(ax, ind.index[-1], last, f"₹{indian_group(last)}")
    ax.set_title(f"{name}: price and moving averages (2 years, INR)")
    _legend_top(ax, 3)
    cs.save(fig, cid, "Price with 50/200-day moving averages",
            f"Daily close adjusted for splits and dividends, last 2 years, to {d.index[-1].date()}.")


def rsi_macd(cs: ChartSet, df: pd.DataFrame, name: str):
    ind = ta.compute_indicators(df).tail(252)
    if ind["rsi14"].dropna().empty:
        return
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(8, 3.8), sharex=True, gridspec_kw={"height_ratios": [1, 1]})
    a1.plot(ind.index, ind["rsi14"], color=SERIES[0], lw=LW)
    for lvl in (30, 70):
        a1.axhline(lvl, color=INK2, lw=0.6)
        a1.annotate(str(lvl), (ind.index[0], lvl), xytext=(2, 2), textcoords="offset points", fontsize=7, color=INK2)
    a1.set_ylim(0, 100)
    a1.set_title("RSI (14)")
    colors = [POS if v >= 0 else NEG for v in ind["hist"].fillna(0)]
    a2.bar(ind.index, ind["hist"], color=colors, width=1.0, alpha=0.4, label="Histogram")
    a2.plot(ind.index, ind["macd"], color=SERIES[0], lw=LW * 0.8, label="MACD")
    a2.plot(ind.index, ind["signal"], color=SERIES[1], lw=LW * 0.8, label="Signal")
    a2.axhline(0, color=AXIS, lw=0.8)
    a2.set_title("MACD (12, 26, 9)")
    _legend_top(a2, 3)
    cs.save(fig, "rsi_macd", "Momentum: RSI and MACD", f"Last 12 months of {name}.")


def rebased(cs: ChartSet, series: dict[str, pd.Series], title: str, caption: str):
    """Lines indexed to 100 at the start (one axis, common base)."""
    clean = {k: v.dropna() for k, v in series.items() if v is not None and len(v.dropna()) > 20}
    if not clean:
        return
    start = max(v.index[0] for v in clean.values())
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ends = []
    for i, (lbl, s) in enumerate(list(clean.items())[:8]):
        s = s[s.index >= start]
        r = s / s.iloc[0] * 100
        ax.plot(r.index, r.values, color=SERIES[i], lw=LW, label=lbl)
        ends.append((r.iloc[-1], r.index[-1], lbl))
    if len(ends) <= 4:
        for y, x, lbl in ends:
            _end_label(ax, x, y, f"{y:.0f}")
    ax.axhline(100, color=AXIS, lw=0.8)
    ax.set_title(title)
    _legend_top(ax, min(4, len(ends)))
    cs.save(fig, "rebased", "Relative performance (rebased to 100)", caption)


# --------------------------------------------------------------------------- statements
def _periods_rows(fund: dict, metrics: list[str]) -> tuple[list[str], dict]:
    a = fund["annual"]
    return a["periods"], {m: a["rows"][m] for m in metrics if m in a["rows"]}


def revenue_pat(cs: ChartSet, fund: dict):
    periods, rows = _periods_rows(fund, ["revenue", "pat"])
    if not rows:
        return
    fig, axes = plt.subplots(1, len(rows), figsize=(8, 3.0))
    axes = [axes] if len(rows) == 1 else axes
    for ax, (m, vals) in zip(axes, rows.items()):
        v = [x if x is not None else 0 for x in vals]
        ax.bar(periods, v, color=SERIES[0], width=0.55)
        if vals[-1] is not None:
            ax.annotate(indian_group(vals[-1]), (len(periods) - 1, vals[-1]), xytext=(0, 3), textcoords="offset points",
                        ha="center", fontsize=8, color=INK)
        _crore_axis(ax)
        ax.set_title({"revenue": "Revenue", "pat": "Net profit (PAT)"}[m] + " (INR crore)")
        ax.grid(axis="x", visible=False)
    cs.save(fig, "revenue_pat", "Revenue and profit", "Annual, INR crore (L = lakh crore). Separate panels: different scales.")


def _lines(cs: ChartSet, cid: str, periods, rows: dict, labels: dict, title: str, unit: str, caption: str):
    rows = {k: v for k, v in rows.items() if any(x is not None for x in v)}
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(8, 3.0))
    for i, (m, vals) in enumerate(rows.items()):
        xs = [p for p, v in zip(periods, vals) if v is not None]
        ys = [v for v in vals if v is not None]
        ax.plot(xs, ys, color=SERIES[i], lw=LW, marker="o", ms=5, mec="white", mew=1.2, label=labels[m])
        _end_label(ax, xs[-1], ys[-1], f"{ys[-1]:.1f}{unit}")
    ax.set_title(title)
    if len(rows) > 1:
        _legend_top(ax, len(rows))
    cs.save(fig, cid, title, caption)


def margins(cs, fund):
    p, rows = _periods_rows(fund, ["ebitda_margin", "pat_margin", "gross_margin"])
    _lines(cs, "margins", p, rows, {"ebitda_margin": "EBITDA margin", "pat_margin": "Net margin",
                                    "gross_margin": "Gross margin"}, "Margins (%)", "%", "Annual margins.")


def returns_ratios(cs, fund):
    p, rows = _periods_rows(fund, ["roe", "roce", "roa"])
    _lines(cs, "returns_ratios", p, rows, {"roe": "ROE", "roce": "ROCE", "roa": "ROA"}, "Return ratios (%)", "%",
           "ROE and ROA on average equity/assets; ROCE on average capital employed.")


def leverage(cs, fund):
    p, rows = _periods_rows(fund, ["debt_equity", "net_debt"])
    rows = {k: v for k, v in rows.items() if any(x is not None for x in v)}
    if not rows:
        return
    fig, axes = plt.subplots(1, len(rows), figsize=(8, 3.0))
    axes = [axes] if len(rows) == 1 else axes
    for ax, (m, vals) in zip(axes, rows.items()):
        v = [x if x is not None else 0 for x in vals]
        ax.bar(p, v, color=[POS if x >= 0 else NEG for x in v], width=0.55)
        ax.axhline(0, color=AXIS, lw=0.8)
        ax.set_title("Debt / equity (x)" if m == "debt_equity" else "Net debt (INR crore)")
        if m == "net_debt":
            _crore_axis(ax)
        ax.grid(axis="x", visible=False)
    cs.save(fig, "leverage", "Leverage", "Separate panels: ratio and amount use different scales. Negative net debt = net cash.")


def cashflow(cs, fund):
    periods, rows = _periods_rows(fund, ["cfo", "fcf"])
    rows = {k: v for k, v in rows.items() if any(x is not None for x in v)}
    if not rows:
        return
    fig, ax = plt.subplots(figsize=(8, 3.0))
    w = 0.36
    for i, (m, vals) in enumerate(rows.items()):
        xs = [j + (i - 0.5) * (w + 0.02) for j in range(len(periods))]
        ax.bar(xs, [v or 0 for v in vals], width=w, color=SERIES[i], label={"cfo": "Operating cash flow", "fcf": "Free cash flow"}[m])
    ax.set_xticks(range(len(periods)), periods)
    ax.axhline(0, color=AXIS, lw=0.8)
    _crore_axis(ax)
    ax.grid(axis="x", visible=False)
    ax.set_title("Cash flow (INR crore)")
    _legend_top(ax, 2)
    cs.save(fig, "cashflow", "Cash generation", "Operating cash flow and free cash flow (CFO + capex), INR crore.")


# --------------------------------------------------------------------------- peers / sector / scenario
def peer_bars(cs: ChartSet, matrix: dict, metrics=(("roe", "ROE (%)"), ("pe", "P/E (x)"))):
    rows = matrix.get("rows", [])
    if len(rows) < 2:
        return
    metrics = [(m, t) for m, t in metrics if any(r.get(m) is not None for r in rows)]
    if not metrics:
        return
    fig, axes = plt.subplots(1, len(metrics), figsize=(8, 0.35 * len(rows) + 1.2))
    axes = [axes] if len(metrics) == 1 else axes
    for ax, (m, title) in zip(axes, metrics):
        data = sorted([(r.get("symbol"), r.get(m)) for r in rows if r.get(m) is not None], key=lambda x: x[1])
        colors = [SERIES[0] if s == matrix.get("focus") or not matrix.get("focus") else MUTED for s, _ in data]
        ax.barh([s for s, _ in data], [v for _, v in data], color=colors, height=0.6)
        for i, (_, v) in enumerate(data):
            ax.annotate(f"{v:.1f}", (v, i), xytext=(3 if v >= 0 else -3, 0), textcoords="offset points",
                        va="center", ha="left" if v >= 0 else "right", fontsize=7, color=INK)
        med = matrix.get("medians", {}).get(m)
        if med is not None:
            ax.axvline(med, color=INK2, lw=0.8)
            ax.annotate("median", (med, len(data) - 0.5), xytext=(3, 0), textcoords="offset points", fontsize=7, color=INK2)
        ax.set_title(title)
        ax.grid(axis="y", visible=False)
    cs.save(fig, "peer_bars", "Peer comparison", "Highlighted bar = subject company; vertical line = peer median.")


def peer_scatter(cs: ChartSet, matrix: dict, x="pe", y="roe"):
    pts = [(r["symbol"], r.get(x), r.get(y)) for r in matrix.get("rows", []) if r.get(x) and r.get(y) is not None and r.get(x) > 0]
    if len(pts) < 3:
        return
    fig, ax = plt.subplots(figsize=(8, 3.6))
    ax.scatter([p[1] for p in pts], [p[2] for p in pts], s=40, color=SERIES[0], edgecolor="white", linewidth=1.5, zorder=3)
    for s, px, py in pts:
        ax.annotate(s, (px, py), xytext=(5, 3), textcoords="offset points", fontsize=7, color=INK)
    ax.set_xlabel("P/E (x)")
    ax.set_ylabel("ROE (%)")
    ax.set_title("Returns versus valuation")
    cs.save(fig, "peer_scatter", "ROE versus P/E", "Each dot is a company; companies with negative earnings are omitted.")


def sector_mcap(cs: ChartSet, constituents: list[dict]):
    data = [(c["symbol"], c["market_cap_cr"]) for c in constituents[:12] if c.get("market_cap_cr")][::-1]
    if not data:
        return
    fig, ax = plt.subplots(figsize=(8, 0.32 * len(data) + 1.0))
    ax.barh([d[0] for d in data], [d[1] for d in data], color=SERIES[0], height=0.6)
    for i, (_, v) in enumerate(data):
        ax.annotate(f"{v / 1e5:.2f}L" if v >= 1e5 else indian_group(v), (v, i), xytext=(3, 0), textcoords="offset points",
                    va="center", fontsize=7, color=INK)
    _crore_axis(ax)
    ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda v, _: f"{v / 1e5:.0f}L" if v >= 1e5 else indian_group(v)))
    ax.grid(axis="y", visible=False)
    ax.set_title("Market capitalisation (INR crore; L = lakh crore)")
    cs.save(fig, "sector_mcap", "Largest companies by market cap", "Top constituents by market capitalisation.")


def scenario_chart(cs: ChartSet, sc: dict):
    if not sc.get("available"):
        return
    names = ["bear", "base", "bull"]
    vals = [sc["cases"][n].get("implied_value_per_share") for n in names]
    if any(v is None for v in vals):
        return
    price = sc["starting_point"]["price"]
    fig, ax = plt.subplots(figsize=(8, 2.4))
    ax.barh([n.title() for n in names], vals, color=[SERIES[7], SERIES[0], SERIES[5]], height=0.55)
    ax.axvline(price, color=INK, lw=1)
    ax.annotate(f"Current ₹{indian_group(price)}", (price, 2.45), xytext=(3, 0), textcoords="offset points", fontsize=7, color=INK)
    for i, v in enumerate(vals):
        ax.annotate(f"₹{indian_group(v)}", (v, i), xytext=(3, 0), textcoords="offset points", va="center", fontsize=8, color=INK)
    ax.grid(axis="y", visible=False)
    ax.set_title(f"Implied value per share after {sc['horizon_years']} years (illustrative)")
    cs.save(fig, "scenario", "Scenario illustration", sc["caveat"])


def allocation(cs: ChartSet, alloc: list[dict]):
    data = [(a["sector"], a["weight_pct"]) for a in alloc][::-1]
    if not data:
        return
    fig, ax = plt.subplots(figsize=(8, 0.34 * len(data) + 1.0))
    ax.barh([d[0] for d in data], [d[1] for d in data], color=SERIES[0], height=0.6)
    for i, (_, v) in enumerate(data):
        ax.annotate(f"{v:.1f}%", (v, i), xytext=(3, 0), textcoords="offset points", va="center", fontsize=8, color=INK)
    ax.grid(axis="y", visible=False)
    ax.set_title("Sector allocation (% of portfolio value)")
    cs.save(fig, "allocation", "Sector allocation", "Weights by current market value.")


def position_pnl(cs: ChartSet, positions: list[dict]):
    data = sorted([(p["symbol"], p["pnl_pct"]) for p in positions if p.get("pnl_pct") is not None], key=lambda x: x[1])
    if not data:
        return
    fig, ax = plt.subplots(figsize=(8, 0.32 * len(data) + 1.0))
    ax.barh([d[0] for d in data], [d[1] for d in data], color=[POS if v >= 0 else NEG for _, v in data], height=0.6)
    ax.axvline(0, color=AXIS, lw=0.8)
    for i, (_, v) in enumerate(data):
        ax.annotate(f"{v:+.1f}%", (v, i), xytext=(3 if v >= 0 else -3, 0), textcoords="offset points", va="center",
                    ha="left" if v >= 0 else "right", fontsize=7, color=INK)
    ax.grid(axis="y", visible=False)
    ax.set_title("Unrealised P&L by holding (%)")
    cs.save(fig, "position_pnl", "Unrealised P&L", "Return on cost per holding; blue = gain, red = loss.")


# --------------------------------------------------------------------------- entry point
def build_charts(job_id: str, facts: dict, frames: dict) -> dict[str, dict]:
    cs = ChartSet(job_id)
    t = facts["type"]

    def run(fn, *a):
        try:
            fn(cs, *a)
        except Exception:
            log.exception("chart %s failed", getattr(fn, "__name__", fn))

    bench = frames.get("bench")
    sector_idx = frames.get("sector_index")
    if t == "company":
        sym = facts["profile"]["symbol"]
        df = frames["price"].get(sym)
        name = facts["profile"]["short_name"]
        if df is not None and not df.empty:
            run(price_ma, df, name)
            run(rsi_macd, df, name)
            series = {name: df["close"].tail(252)}
            if bench is not None and not bench.empty:
                series["Nifty 50"] = bench["close"].tail(252)
            if sector_idx is not None and not sector_idx.empty and facts.get("sector_context"):
                series[f"Nifty {facts['sector_context']['name']}"] = sector_idx["close"].tail(252)
            run(rebased, series, "1-year performance, rebased to 100", "Price indices rebased to 100 one year ago.")
        fund = facts["fundamentals"]
        if fund.get("available"):
            for fn in (revenue_pat, margins, returns_ratios, leverage, cashflow):
                run(fn, fund)
        if facts.get("peers"):
            run(peer_bars, facts["peers"])
        if facts.get("scenario"):
            run(scenario_chart, facts["scenario"])
    elif t == "sector":
        if sector_idx is not None and not sector_idx.empty:
            run(price_ma, sector_idx, facts["sector"]["name"] + " index")
            series = {f"{facts['sector']['name']} index": sector_idx["close"].tail(252)}
            if bench is not None and not bench.empty:
                series["Nifty 50"] = bench["close"].tail(252)
            run(rebased, series, "Sector index vs Nifty 50, 1 year, rebased to 100", "Index levels rebased to 100.")
        run(sector_mcap, facts["constituents"])
        run(peer_bars, facts["peers"])
        run(peer_scatter, facts["peers"])
    elif t == "comparison":
        series = {c["profile"]["short_name"]: frames["price"][s]["close"].tail(252)
                  for s, c in facts["companies"].items() if s in frames["price"] and not frames["price"][s].empty}
        run(rebased, series, "1-year share price performance, rebased to 100", "Adjusted closes rebased to 100.")
        run(peer_bars, facts["peers"], (("revenue_cagr", "Revenue CAGR (%)"), ("roe", "ROE (%)")))
        run(peer_scatter, facts["peers"])
    elif t == "portfolio":
        p = facts["portfolio"]
        run(allocation, p["allocation"])
        run(position_pnl, p["positions"])
        series = {s: frames["price"][s]["close"].tail(252) for s in list(facts["holdings"])[:8]
                  if s in frames["price"] and not frames["price"][s].empty}
        run(rebased, series, "Holdings: 1-year price performance, rebased to 100", "Adjusted closes rebased to 100.")
    return cs.items
