"""Peer comparison matrix with ranks and percentiles."""
from __future__ import annotations

import math

# column id -> (label, unit, higher_is_better or None when ranking makes no sense)
PEER_COLUMNS: dict[str, tuple[str, str, bool | None]] = {
    "market_cap_cr": ("Market cap", "INR_CR", None),
    "revenue": ("Revenue (latest FY)", "INR_CR", None),
    "revenue_cagr": ("Revenue CAGR", "pct", True),
    "pat_cagr": ("PAT CAGR", "pct", True),
    "pat_margin": ("Net margin", "pct", True),
    "ebitda_margin": ("EBITDA margin", "pct", True),
    "roe": ("ROE", "pct", True),
    "roce": ("ROCE", "pct", True),
    "roa": ("ROA", "pct", True),
    "debt_equity": ("Debt / equity", "x", False),
    "pe": ("P/E", "x", False),
    "pb": ("P/B", "x", False),
    "ev_ebitda": ("EV / EBITDA", "x", False),
    "dividend_yield_pct": ("Dividend yield", "pct", True),
    "return_1y_pct": ("1-year return", "pct", True),
}

BANK_COLUMNS = ["market_cap_cr", "revenue", "revenue_cagr", "pat_cagr", "pat_margin", "roe", "roa", "pb", "pe",
                "dividend_yield_pct", "return_1y_pct"]
DEFAULT_COLUMNS = ["market_cap_cr", "revenue", "revenue_cagr", "pat_cagr", "ebitda_margin", "pat_margin", "roe",
                   "roce", "debt_equity", "pe", "pb", "ev_ebitda", "return_1y_pct"]


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def peer_row(symbol: str, name: str, fundamentals: dict, technical: dict | None) -> dict:
    """Flatten one company's analysis into the peer columns."""
    row = {"symbol": symbol, "name": name}
    if not fundamentals.get("available"):
        return row
    latest = fundamentals.get("latest", {})
    val = fundamentals.get("valuation", {})
    growth = fundamentals.get("growth", {})

    def cagr_of(m):
        g = growth.get(m) or {}
        return g.get("cagr_3y_pct") if g.get("cagr_3y_pct") is not None else (g.get("cagr_max") or {}).get("pct")

    row.update({
        "market_cap_cr": val.get("market_cap_cr"),
        "revenue": (latest.get("revenue") or {}).get("value"),
        "revenue_cagr": cagr_of("revenue"),
        "pat_cagr": cagr_of("pat"),
        "pat_margin": (latest.get("pat_margin") or {}).get("value"),
        "ebitda_margin": (latest.get("ebitda_margin") or {}).get("value"),
        "roe": (latest.get("roe") or {}).get("value"),
        "roce": (latest.get("roce") or {}).get("value"),
        "roa": (latest.get("roa") or {}).get("value"),
        "debt_equity": (latest.get("debt_equity") or {}).get("value"),
        "pe": val.get("pe"),
        "pb": val.get("pb"),
        "ev_ebitda": val.get("ev_ebitda"),
        "dividend_yield_pct": val.get("dividend_yield_pct"),
        "latest_fy": fundamentals.get("coverage", {}).get("last"),
    })
    if technical and technical.get("available"):
        row["return_1y_pct"] = technical.get("returns_pct", {}).get("1y")
    return row


def _median(xs: list[float]) -> float | None:
    xs = sorted(x for x in xs if _ok(x))
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def build_matrix(rows: list[dict], focus: str | None = None, is_bank: bool = False) -> dict:
    """rows: output of peer_row. Adds rank (1 = best) and percentile per rankable column, and medians."""
    columns = BANK_COLUMNS if is_bank else DEFAULT_COLUMNS
    columns = [c for c in columns if any(_ok(r.get(c)) for r in rows)]
    ranks: dict[str, dict[str, dict]] = {r["symbol"]: {} for r in rows}
    medians: dict[str, float | None] = {}
    for col in columns:
        _, _, better = PEER_COLUMNS[col]
        vals = [(r["symbol"], r.get(col)) for r in rows if _ok(r.get(col))]
        medians[col] = round(_median([v for _, v in vals]), 2) if vals else None
        if better is None or len(vals) < 2:
            continue
        # P/E-type multiples: negative values are not "cheap"; leave them unranked.
        if better is False:
            vals = [(s, v) for s, v in vals if v > 0]
        ordered = sorted(vals, key=lambda x: x[1], reverse=better)
        n = len(ordered)
        for i, (sym, _) in enumerate(ordered):
            ranks[sym][col] = {"rank": i + 1, "of": n, "percentile": round(100 * (n - 1 - i) / (n - 1), 0) if n > 1 else 100}
    rows_sorted = sorted(rows, key=lambda r: r.get("market_cap_cr") or 0, reverse=True)
    return {
        "columns": [{"id": c, "label": PEER_COLUMNS[c][0], "unit": PEER_COLUMNS[c][1],
                     "higher_is_better": PEER_COLUMNS[c][2]} for c in columns],
        "rows": rows_sorted,
        "ranks": ranks,
        "medians": medians,
        "focus": focus,
        "focus_ranks": ranks.get(focus, {}) if focus else {},
        "note": "Rank 1 = best on that measure among peers with data; multiples rank lower-is-better and ignore negatives.",
    }
