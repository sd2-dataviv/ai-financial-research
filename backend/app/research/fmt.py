"""Number formatting with Indian conventions (₹, lakh/crore digit grouping)."""
from __future__ import annotations

import math

DASH = "–"


def _ok(v) -> bool:
    return v is not None and not (isinstance(v, float) and (math.isnan(v) or math.isinf(v)))


def indian_group(n: float, decimals: int = 0) -> str:
    """1234567.8 -> '12,34,567.8' (Indian grouping)."""
    neg = n < 0
    s = f"{abs(n):.{decimals}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return ("-" if neg else "") + whole + (f".{frac}" if frac else "")


def fmt(v, unit: str | None = None, decimals: int | None = None) -> str:
    if not _ok(v):
        return DASH
    if unit == "INR_CR":
        d = 0 if abs(v) >= 100 else (decimals if decimals is not None else 1)
        return f"{'-' if v < 0 else ''}₹{indian_group(abs(v), d)} cr"  # sign before the rupee symbol
    if unit == "INR":
        return f"{'-' if v < 0 else ''}₹{indian_group(abs(v), 2 if decimals is None else decimals)}"
    if unit == "pct":
        return f"{v:.{1 if decimals is None else decimals}f}%"
    if unit == "pct_signed":
        return f"{v:+.{1 if decimals is None else decimals}f}%"
    if unit == "x":
        return f"{v:.{2 if decimals is None else decimals}f}x"
    if unit == "count":
        return indian_group(v, 0)
    if isinstance(v, float):
        return f"{v:,.{2 if decimals is None else decimals}f}"
    return str(v)
