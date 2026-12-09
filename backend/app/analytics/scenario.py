"""Bull / base / bear illustrations from explicit assumptions.

These are mechanical what-if calculations, not forecasts or price targets; every assumption is listed.
"""
from __future__ import annotations


def _clip(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def build(fund: dict, years: int = 3) -> dict:
    if not fund.get("available"):
        return {"available": False, "reason": "fundamentals unavailable"}
    val = fund["valuation"]
    rows = fund["annual"]["rows"]
    price, pe, eps = val.get("price"), val.get("pe"), val.get("eps")
    rev = (rows.get("revenue") or [None])[-1]
    margins = [m for m in (rows.get("pat_margin") or []) if m is not None]
    if not (price and pe and eps and rev and margins) or pe <= 0 or eps <= 0:
        return {"available": False, "reason": "needs positive EPS, P/E, revenue and margin history"}

    g = fund.get("growth", {}).get("revenue", {})
    hist_growth = g.get("cagr_3y_pct") if g.get("cagr_3y_pct") is not None else (g.get("cagr_max") or {}).get("pct")
    base_growth = _clip(hist_growth if hist_growth is not None else 8.0, -5.0, 25.0)
    recent = margins[-3:]
    base_margin = sum(recent) / len(recent)
    last_margin = margins[-1]
    base_pe = _clip(pe, 5.0, 80.0)

    cases = {
        "bear": {"revenue_growth_pct": base_growth - 5, "pat_margin_pct": base_margin - 1.0, "exit_pe": base_pe * 0.75},
        "base": {"revenue_growth_pct": base_growth, "pat_margin_pct": base_margin, "exit_pe": base_pe},
        "bull": {"revenue_growth_pct": base_growth + 5, "pat_margin_pct": base_margin + 1.0, "exit_pe": base_pe * 1.15},
    }
    out_cases = {}
    for name, a in cases.items():
        rev_n = rev * (1 + a["revenue_growth_pct"] / 100) ** years
        # EPS scales with profit: today's EPS x (future PAT / today's PAT), share count assumed constant.
        pat_now = rev * last_margin / 100
        pat_n = rev_n * a["pat_margin_pct"] / 100
        eps_n = eps * (pat_n / pat_now) if pat_now > 0 else None
        implied = eps_n * a["exit_pe"] if eps_n and eps_n > 0 else None
        out_cases[name] = {
            "assumptions": {k: round(v, 2) for k, v in a.items()},
            f"revenue_year{years}_cr": round(rev_n, 0),
            f"pat_year{years}_cr": round(pat_n, 0),
            f"eps_year{years}": round(eps_n, 2) if eps_n else None,
            "implied_value_per_share": round(implied, 2) if implied else None,
            "implied_change_pct": round((implied / price - 1) * 100, 1) if implied else None,
            "implied_annualised_pct": round(((implied / price) ** (1 / years) - 1) * 100, 1) if implied and implied > 0 else None,
        }
    return {
        "available": True,
        "horizon_years": years,
        "starting_point": {"price": price, "eps": eps, "eps_basis": val.get("eps_basis"), "pe": pe,
                           "revenue_cr": rev, "pat_cr": round(rev * last_margin / 100, 0), "latest_fy": fund["coverage"]["last"]},
        "method": (f"Revenue compounds at the assumed rate for {years} years; PAT = revenue x assumed margin; "
                   "EPS moves with PAT (constant share count); implied value = EPS x exit P/E. "
                   "Base growth = historical revenue CAGR clipped to -5%..25%; base margin = average of last 3 years; "
                   "base P/E = current P/E clipped to 5..80; bull/bear shift growth by +/-5 points, margin by +/-1 point "
                   "and P/E by +15%/-25%."),
        "cases": out_cases,
        "caveat": "Illustrative arithmetic under stated assumptions; not a forecast, price target or recommendation.",
    }
