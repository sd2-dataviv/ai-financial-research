"""Portfolio valuation, P&L and allocation."""
from __future__ import annotations


def valuate(holdings: list[dict], quotes: dict[str, dict], sectors: dict[str, str | None]) -> dict:
    """holdings: [{symbol, quantity, avg_price}]; quotes: market.get_quotes output; sectors: symbol -> sector."""
    positions = []
    total_cost = total_value = day_pnl = 0.0
    for h in holdings:
        q = quotes.get(h["symbol"], {})
        price, prev = q.get("close"), q.get("prev_close")
        cost = h["quantity"] * h["avg_price"]
        value = h["quantity"] * price if price else None
        pos = {
            **h,
            "price": price,
            "price_date": q.get("date"),
            "day_change_pct": round(q["change_pct"], 2) if q.get("change_pct") is not None else None,
            "cost": round(cost, 2),
            "value": round(value, 2) if value is not None else None,
            "pnl": round(value - cost, 2) if value is not None else None,
            "pnl_pct": round((value / cost - 1) * 100, 2) if value is not None and cost else None,
            "day_pnl": round(h["quantity"] * (price - prev), 2) if price and prev else None,
            "sector": sectors.get(h["symbol"]) or "Unclassified",
        }
        positions.append(pos)
        total_cost += cost
        if value is not None:
            total_value += value
        if pos["day_pnl"] is not None:
            day_pnl += pos["day_pnl"]

    for p in positions:
        p["weight_pct"] = round(p["value"] / total_value * 100, 2) if p["value"] and total_value else None

    alloc: dict[str, float] = {}
    for p in positions:
        if p["value"]:
            alloc[p["sector"]] = alloc.get(p["sector"], 0) + p["value"]
    allocation = sorted(
        [{"sector": k, "value": round(v, 2), "weight_pct": round(v / total_value * 100, 2)} for k, v in alloc.items()],
        key=lambda x: -x["value"],
    ) if total_value else []

    weights = sorted([p["weight_pct"] or 0 for p in positions], reverse=True)
    prev_value = total_value - day_pnl
    return {
        "positions": sorted(positions, key=lambda p: -(p["value"] or 0)),
        "totals": {
            "cost": round(total_cost, 2),
            "value": round(total_value, 2),
            "pnl": round(total_value - total_cost, 2),
            "pnl_pct": round((total_value / total_cost - 1) * 100, 2) if total_cost else None,
            "day_pnl": round(day_pnl, 2),
            "day_pnl_pct": round(day_pnl / prev_value * 100, 2) if prev_value else None,
            "positions": len(positions),
        },
        "allocation": allocation,
        "concentration": {
            "top1_pct": weights[0] if weights else None,
            "top3_pct": round(sum(weights[:3]), 2) if weights else None,
            "largest_sector_pct": allocation[0]["weight_pct"] if allocation else None,
        },
    }
