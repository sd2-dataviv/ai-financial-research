"""Check that numbers in LLM-written text exist in the FactSheet.

Each figure is matched against every number in the facts (with rounding tolerance and common unit
conversions). Figures that cannot be traced are flagged for the reader; they are not silently removed.
"""
from __future__ import annotations

import math
import re
from typing import Any, Iterable

# A number, optionally with Indian/Western thousands separators, sign and decimals.
NUM = re.compile(r"(?<![A-Za-z0-9.])([-−–]?\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|[-−–]?\d+(?:\.\d+)?)")

# Things that look like numbers but are labels, not data.
_SKIP_BEFORE = re.compile(r"(FY|Q|H|CY|FY'|Rank|rank|Nifty|NIFTY|RSI|SMA|EMA|ADX|ATR|MACD|Section|section|#)\s?\(?$")
_SKIP_AFTER = re.compile(
    r"^\s?(-|‑)?(day|days|week|weeks|month|months|year|years|yr|yrs|session|sessions|quarter|quarters|"
    r"peers|peer|companies|company|stocks|constituents|period|periods|indicators|times\b|sessions?|"
    r"-day|-week|-month|-year|-period)\b", re.IGNORECASE)
_INDICATOR_PARAMS = re.compile(r"\((\s*\d+\s*,)+\s*\d+\s*\)|\(\s*\d+\s*\)")  # (12, 26, 9) / (14)


# Valid Indian (12,34,567.8) or Western (1,234,567.8) digit grouping; anything else is a garbled figure.
_WELL_GROUPED = re.compile(r"^(\d{1,2}(,\d{2})*,\d{3}|\d{1,3}(,\d{3})+)(\.\d+)?$")


def _to_float(s: str) -> float:
    return float(s.replace(",", "").replace("−", "-").replace("–", "-"))


def fact_numbers(facts: Any) -> list[float]:
    """All numeric leaves of the fact sheet (+ simple derived forms)."""
    out: list[float] = []

    def walk(x):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            if not (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
                out.append(float(x))
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif isinstance(x, str):
            # numbers embedded in fact strings (signals, titles) are facts too
            for m in NUM.finditer(x):
                try:
                    out.append(_to_float(m.group(1)))
                except ValueError:
                    pass

    walk(facts)
    derived = []
    for v in out:
        derived.append(abs(v))
        if abs(v) < 5:
            derived.append(v * 100)  # fractions written as percentages
        if abs(v) >= 1000:
            derived += [v / 1e5, v / 100, v / 1000]  # crore -> lakh crore, -> INR billion, thousands
    return sorted(set(out + derived))


def _matches(x: float, pool: list[float]) -> bool:
    import bisect

    ax = abs(x)
    tol = max(0.015 * ax, 0.051)  # 1.5% or rounding to one decimal
    i = bisect.bisect_left(pool, ax - tol)
    return i < len(pool) and pool[i] <= ax + tol


def _is_label(text: str, start: int, end: int, raw: str) -> bool:
    before, after = text[max(0, start - 8):start], text[end:end + 14]
    if _SKIP_BEFORE.search(before):
        return True
    if _SKIP_AFTER.match(after):
        return True
    v = abs(_to_float(raw))
    if "." not in raw and "," not in raw:
        if 1990 <= v <= 2100:  # years
            return True
        if v <= 10 and not re.match(r"^\s?(%|x\b|×|crore|cr\b|per cent|percent)", after, re.IGNORECASE):
            return True  # small counts ("three peers", "2 quarters")
    return False


def check_text(text: str, pool: list[float]) -> list[dict]:
    issues = []
    masked = _INDICATOR_PARAMS.sub(lambda m: " " * len(m.group(0)), text)
    for m in NUM.finditer(masked):
        raw = m.group(1)
        if _is_label(masked, m.start(1), m.end(1), raw):
            continue
        try:
            val = _to_float(raw)
        except ValueError:
            continue
        if "," in raw and not _WELL_GROUPED.match(raw.lstrip("-−–")):
            s = max(0, text.rfind(".", 0, m.start()) + 1)
            e = text.find(".", m.end())
            issues.append({"value": raw, "context": text[s: e + 1 if e != -1 else len(text)].strip()[:300],
                           "kind": "malformed"})
            continue
        if not _matches(val, pool):
            s = max(0, text.rfind(".", 0, m.start()) + 1)
            e = text.find(".", m.end())
            issues.append({"value": raw, "context": text[s: e + 1 if e != -1 else len(text)].strip()[:300]})
    return issues


def validate_sections(sections: Iterable[dict], facts: dict) -> list[dict]:
    """sections: [{id, title, paragraphs:[{text}], key_points:[...]}] -> flags."""
    pool = fact_numbers(facts)
    flags = []
    for sec in sections:
        texts = [p["text"] for p in sec.get("paragraphs", [])] + list(sec.get("key_points", []))
        for t in texts:
            for issue in check_text(t, pool):
                msg = ("Figure has garbled digit grouping; check the number against the tables."
                       if issue.get("kind") == "malformed" else
                       "Figure not found in the computed data; treat as unverified.")
                flags.append({"section": sec["id"], "section_title": sec.get("title"), **issue, "message": msg})
    return flags
