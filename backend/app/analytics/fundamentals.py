"""Fundamental analysis from normalised statements ({metric: {period_end_iso: value}}, INR crore).

Every output value states its unit and period; methods are documented in metrics_catalog.
"""
from __future__ import annotations

import math
from datetime import date

# metrics shown in the annual table, in display order
ANNUAL_ROWS = [
    "revenue", "ebitda", "ebit", "pat", "eps", "ebitda_margin", "pat_margin", "gross_margin",
    "roe", "roce", "roa", "total_debt", "cash", "net_debt", "total_equity", "debt_equity",
    "net_debt_ebitda", "interest_coverage", "current_ratio", "cfo", "capex", "fcf",
    "cash_conversion", "dividend_payout", "net_interest_income",
]
QUARTERLY_ROWS = ["revenue", "ebitda", "pat", "eps", "ebitda_margin", "pat_margin"]

BANK_SKIP = {"ebitda", "ebitda_margin", "gross_margin", "roce", "debt_equity", "net_debt", "net_debt_ebitda",
             "interest_coverage", "current_ratio", "cash_conversion", "capex", "fcf"}

UNITS = {
    "eps": "INR", "ebitda_margin": "pct", "pat_margin": "pct", "gross_margin": "pct", "roe": "pct", "roce": "pct",
    "roa": "pct", "debt_equity": "x", "net_debt_ebitda": "x", "interest_coverage": "x", "current_ratio": "x",
    "cash_conversion": "x", "dividend_payout": "pct",
}


def unit_of(metric: str) -> str:
    return UNITS.get(metric, "INR_CR")


def fy_label(d: date | str, quarterly: bool = False) -> str:
    """Indian fiscal labels: 2026-03-31 -> FY26; quarter 2026-09-30 -> Q2 FY27."""
    if isinstance(d, str):
        d = date.fromisoformat(d)
    fy = d.year + 1 if d.month > 3 else d.year
    if quarterly:
        q = {6: 1, 9: 2, 12: 3, 3: 4}.get(d.month)
        return f"Q{q} FY{fy % 100:02d}" if q else d.isoformat()
    return f"FY{fy % 100:02d}" if d.month == 3 else d.isoformat()


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def _r(x, nd=2):
    return round(float(x), nd) if _ok(x) else None


def _div(a, b, scale: float = 1.0):
    if not _ok(a) or not _ok(b) or b == 0:
        return None
    return a / b * scale


def _avg(cur, prev):
    if _ok(cur) and _ok(prev):
        return (cur + prev) / 2
    return cur if _ok(cur) else None


def cagr(start, end, years: float) -> float | None:
    if not _ok(start) or not _ok(end) or start <= 0 or end <= 0 or years <= 0:
        return None
    return ((end / start) ** (1 / years) - 1) * 100


def derive_ratios(raw: dict[str, dict[str, float]], periods: list[str]) -> dict[str, dict[str, float | None]]:
    """Ratio series per period; uses average balances where the prior period is present."""
    g = lambda m, p: raw.get(m, {}).get(p)  # noqa: E731
    out: dict[str, dict[str, float | None]] = {k: {} for k in (
        "ebitda_margin", "pat_margin", "gross_margin", "roe", "roce", "roa", "debt_equity", "net_debt_ebitda",
        "interest_coverage", "current_ratio", "cash_conversion", "dividend_payout", "fcf", "net_debt")}
    for i, p in enumerate(periods):
        prev = periods[i - 1] if i > 0 else None
        rev, ebitda, ebit, pat = g("revenue", p), g("ebitda", p), g("ebit", p), g("pat", p)
        out["ebitda_margin"][p] = _div(ebitda, rev, 100)
        out["pat_margin"][p] = _div(pat, rev, 100)
        out["gross_margin"][p] = _div(g("gross_profit", p), rev, 100)
        eq = _avg(g("total_equity", p), g("total_equity", prev) if prev else None)
        out["roe"][p] = _div(pat, eq, 100)
        ce_now = (g("total_assets", p) - g("current_liabilities", p)) if _ok(g("total_assets", p)) and _ok(g("current_liabilities", p)) else None
        ce_prev = None
        if prev and _ok(g("total_assets", prev)) and _ok(g("current_liabilities", prev)):
            ce_prev = g("total_assets", prev) - g("current_liabilities", prev)
        out["roce"][p] = _div(ebit, _avg(ce_now, ce_prev), 100)
        out["roa"][p] = _div(pat, _avg(g("total_assets", p), g("total_assets", prev) if prev else None), 100)
        out["debt_equity"][p] = _div(g("total_debt", p), g("total_equity", p))
        nd = g("net_debt", p)
        if not _ok(nd) and _ok(g("total_debt", p)) and _ok(g("cash", p)):
            nd = g("total_debt", p) - g("cash", p)
        out["net_debt"][p] = nd
        out["net_debt_ebitda"][p] = _div(nd, ebitda)
        ie = g("interest_expense", p)
        out["interest_coverage"][p] = _div(ebit, abs(ie)) if _ok(ie) and ie != 0 else None
        out["current_ratio"][p] = _div(g("current_assets", p), g("current_liabilities", p))
        out["cash_conversion"][p] = _div(g("cfo", p), pat) if _ok(pat) and pat > 0 else None
        div = g("dividends_paid", p)
        out["dividend_payout"][p] = _div(abs(div), pat, 100) if _ok(div) and _ok(pat) and pat > 0 else None
        fcf = g("fcf", p)
        if not _ok(fcf) and _ok(g("cfo", p)) and _ok(g("capex", p)):
            fcf = g("cfo", p) + g("capex", p)  # capex is reported negative
        out["fcf"][p] = fcf
    return out


def _table(raw: dict, ratios: dict, periods: list[str], rows: list[str], quarterly: bool, is_bank: bool) -> dict:
    data = {**raw, **{k: v for k, v in ratios.items() if v}}
    table_rows = {}
    for m in rows:
        if is_bank and m in BANK_SKIP:
            continue
        vals = [_r(data.get(m, {}).get(p)) for p in periods]
        if any(v is not None for v in vals):
            table_rows[m] = vals
    return {"periods": [fy_label(p, quarterly) for p in periods], "period_ends": periods, "rows": table_rows}


def growth_block(series: dict[str, float], periods: list[str]) -> dict:
    vals = [(p, series.get(p)) for p in periods if _ok(series.get(p))]
    if len(vals) < 2:
        return {}
    (p_last, v_last), (p_prev, v_prev) = vals[-1], vals[-2]
    out: dict = {"yoy_pct": _r(_div(v_last - v_prev, abs(v_prev), 100)) if v_prev else None,
                 "latest_period": fy_label(p_last)}
    for n in (3, 5, 10):
        if len(vals) > n:
            out[f"cagr_{n}y_pct"] = _r(cagr(vals[-1 - n][1], v_last, n))
    n_max = len(vals) - 1
    out["cagr_max"] = {"years": n_max, "pct": _r(cagr(vals[0][1], v_last, n_max)),
                       "from": fy_label(vals[0][0]), "to": fy_label(p_last)}
    return out


def _consecutive_quarters(periods: list[str], n: int = 4) -> list[str] | None:
    """Last n quarter ends if they are consecutive (about 3 months apart)."""
    if len(periods) < n:
        return None
    last = [date.fromisoformat(p) for p in periods[-n:]]
    for a, b in zip(last, last[1:]):
        if not 80 <= (b - a).days <= 100:
            return None
    return periods[-n:]


def _same_quarter_last_year(periods: list[str]) -> tuple[str, str] | None:
    if not periods:
        return None
    last = date.fromisoformat(periods[-1])
    for p in periods[:-1]:
        if 355 <= (last - date.fromisoformat(p)).days <= 375:
            return p, periods[-1]
    return None


def derive_eps(annual_raw: dict, q_raw: dict, info: dict) -> tuple[dict, dict, bool]:
    """Fill EPS where the source omits it (common for Indian listings): PAT (crore) x 1e7 / shares outstanding.

    Quarterly EPS uses the latest known annual share count. Returns copies and whether anything was derived.
    """
    annual_raw = {k: dict(v) for k, v in annual_raw.items()}
    q_raw = {k: dict(v) for k, v in q_raw.items()}
    shares = annual_raw.get("shares_outstanding", {})
    latest_shares = shares[max(shares)] if shares else info.get("sharesOutstanding")
    derived = False
    for raw, use_latest in ((annual_raw, False), (q_raw, True)):
        eps = raw.setdefault("eps", {})
        for p, pat in raw.get("pat", {}).items():
            if _ok(eps.get(p)) or not _ok(pat):
                continue
            sh = latest_shares if use_latest else shares.get(p, latest_shares)
            if _ok(sh) and sh > 0:
                eps[p] = pat * 1e7 / sh
                derived = True
        if not eps:
            raw.pop("eps")
    return annual_raw, q_raw, derived


def analyze(statements: dict, info: dict, price: float | None, is_bank: bool = False) -> dict:
    annual_raw, q_raw, eps_derived = derive_eps(statements.get("annual") or {}, statements.get("quarterly") or {},
                                                info)
    # drop periods where every metric is missing (yfinance pads with empty columns)
    a_periods = sorted({p for s in annual_raw.values() for p, v in s.items() if _ok(v)})
    q_periods = sorted({p for s in q_raw.values() for p, v in s.items() if _ok(v)})
    if not a_periods:
        return {"available": False, "reason": "no annual financial statements available from the data source"}

    a_ratios = derive_ratios(annual_raw, a_periods)
    q_ratios = derive_ratios(q_raw, q_periods) if q_periods else {}
    annual = _table(annual_raw, a_ratios, a_periods, ANNUAL_ROWS, False, is_bank)
    quarterly = _table(q_raw, q_ratios, q_periods, QUARTERLY_ROWS, True, is_bank) if q_periods else None

    growth = {m: growth_block(annual_raw.get(m, {}), a_periods)
              for m in ("revenue", "ebitda", "pat", "eps", "net_interest_income")
              if annual_raw.get(m) and not (is_bank and m == "ebitda") and not (m == "net_interest_income" and not is_bank)}
    growth = {k: v for k, v in growth.items() if v}

    latest_fy = a_periods[-1]
    g = lambda m: annual_raw.get(m, {}).get(latest_fy)  # noqa: E731

    # ---- valuation (price-based; computed here, Yahoo's own figures kept for cross-checking)
    eps_basis, eps = "annual", g("eps")
    qs = _consecutive_quarters([p for p in q_periods if _ok(q_raw.get("eps", {}).get(p))])
    if qs:
        eps = sum(q_raw["eps"][p] for p in qs)
        eps_basis = f"TTM ({fy_label(qs[0], True)} to {fy_label(qs[-1], True)})"
    shares = g("shares_outstanding") or info.get("sharesOutstanding")
    mcap_cr = price * shares / 1e7 if _ok(price) and _ok(shares) else (
        info["marketCap"] / 1e7 if info.get("marketCap") else None)
    ebitda_ttm, ebitda_basis = g("ebitda"), "annual"
    qe = _consecutive_quarters([p for p in q_periods if _ok(q_raw.get("ebitda", {}).get(p))])
    if qe:
        ebitda_ttm, ebitda_basis = sum(q_raw["ebitda"][p] for p in qe), "TTM"
    ev_cr = None
    if _ok(mcap_cr):
        ev_cr = mcap_cr + (g("total_debt") or 0) - (g("cash") or 0) + (g("minority_interest") or 0)
    pe = _div(price, eps) if _ok(eps) and eps > 0 else None
    eps_cagr = (growth.get("eps") or {}).get("cagr_3y_pct") or ((growth.get("eps") or {}).get("cagr_max") or {}).get("pct")
    dy = info.get("dividendYield")
    valuation = {
        "price": _r(price),
        "market_cap_cr": _r(mcap_cr, 0),
        "enterprise_value_cr": None if is_bank else _r(ev_cr, 0),
        "eps": _r(eps), "eps_basis": eps_basis + (" (derived: PAT / shares outstanding)" if eps_derived else ""),
        "pe": _r(pe),
        "pb": _r(_div(mcap_cr, g("total_equity"))),
        "ev_ebitda": None if is_bank else _r(_div(ev_cr, ebitda_ttm) if _ok(ebitda_ttm) and ebitda_ttm > 0 else None),
        "ev_ebitda_basis": ebitda_basis,
        "peg": _r(pe / eps_cagr) if pe and eps_cagr and eps_cagr > 0 else None,
        "earnings_yield_pct": _r(_div(1, pe, 100)) if pe else None,
        "dividend_yield_pct": _r(dy) if _ok(dy) else None,
        "book_value_per_share": _r(_div(g("total_equity") * 1e7, shares)) if _ok(g("total_equity")) and _ok(shares) else None,
        "yahoo_reported": {k: _r(info.get(k)) for k in ("trailingPE", "forwardPE", "priceToBook", "enterpriseToEbitda")
                           if info.get(k) is not None},
    }

    latest = {}
    for m, vals in annual["rows"].items():
        if vals and vals[-1] is not None:
            latest[m] = {"value": vals[-1], "unit": unit_of(m), "period": annual["periods"][-1]}

    q_summary = None
    if quarterly:
        q_summary = {"latest_quarter": quarterly["periods"][-1]}
        pair = _same_quarter_last_year(q_periods)
        if pair:
            a, b = pair
            for m in ("revenue", "pat", "ebitda"):
                va, vb = q_raw.get(m, {}).get(a), q_raw.get(m, {}).get(b)
                if _ok(va) and _ok(vb) and va:
                    q_summary[f"{m}_yoy_pct"] = _r((vb - va) / abs(va) * 100)
            q_summary["yoy_compared_with"] = fy_label(a, True)
        if len(q_periods) >= 2:
            a, b = q_periods[-2], q_periods[-1]
            for m in ("revenue", "pat"):
                va, vb = q_raw.get(m, {}).get(a), q_raw.get(m, {}).get(b)
                if _ok(va) and _ok(vb) and va:
                    q_summary[f"{m}_qoq_pct"] = _r((vb - va) / abs(va) * 100)

    missing = [m for m in ("revenue", "pat", "total_equity", "total_debt", "cfo") if m not in annual_raw]

    # Data-quality guard: our multiples should be in the same ballpark as the source's own.
    warnings: list[str] = []
    if statements.get("currency_note"):
        warnings.append(statements["currency_note"])
    for ours, theirs, label in ((valuation["pe"], info.get("trailingPE"), "P/E"),
                                (valuation["pb"], info.get("priceToBook"), "P/B")):
        if _ok(ours) and _ok(theirs) and theirs > 0 and not 0.4 <= ours / theirs <= 2.5:
            warnings.append(f"Computed {label} ({ours:.2f}) differs sharply from the source-reported {label} "
                            f"({theirs:.2f}); the statements may be incomplete or in a different unit. Verify before use.")
    return {
        "available": True,
        "is_bank": is_bank,
        "currency": "INR",
        "unit_note": "Amounts in INR crore unless stated; EPS and price in INR; ratios in % or x.",
        "annual": annual,
        "quarterly": quarterly,
        "quarterly_summary": q_summary,
        "latest": latest,
        "growth": growth,
        "valuation": valuation,
        "coverage": {
            "annual_years": len(a_periods), "first": fy_label(a_periods[0]), "last": fy_label(latest_fy),
            "quarters": len(q_periods), "missing_metrics": missing,
        },
        "data_warnings": warnings,
        "source": statements.get("source"),
        "source_url": statements.get("source_url"),
        "fetched_at": statements.get("fetched_at"),
    }
