"""Daily and intraday price/volume/technical signals for tracked stocks."""
from __future__ import annotations

import math

import pandas as pd

from app.analytics import technicals as ta

MIN_MOVE_PCT = 1.5  # ignore "unusual" moves smaller than this, however calm the stock has been


def _r(x, nd=2):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


def daily_signals(df: pd.DataFrame, cfg: dict) -> list[dict]:
    """Signals for the latest session. df: daily OHLCV (index = dates)."""
    if df is None or len(df) < 60:
        return []
    ind = ta.compute_indicators(df)
    last, prev = ind.iloc[-1], ind.iloc[-2]
    bar, pbar = df.iloc[-1], df.iloc[-2]
    day = df.index[-1].date()
    out: list[dict] = []

    def add(kind, severity, message, **detail):
        out.append({"date": day, "kind": kind, "severity": severity, "message": message, "detail": detail})

    rets = df["close"].pct_change().dropna()
    ret = rets.iloc[-1] * 100
    sd = rets.iloc[-61:-1].std() * 100
    if sd and abs(ret) >= cfg["move_sigma"] * sd and abs(ret) >= MIN_MOVE_PCT:
        add("big_move", "important", f"Closed {ret:+.2f}% ({abs(ret) / sd:.1f}x its usual daily move).",
            change_pct=_r(ret), sigma=_r(abs(ret) / sd, 1))
    if last["vol_avg20"] and not pd.isna(last["vol_avg20"]) and bar["volume"] >= cfg["volume_multiple"] * prev["vol_avg20"]:
        mult = bar["volume"] / prev["vol_avg20"]
        add("volume_spike", "informational", f"Volume {mult:.1f}x its 20-day average.", multiple=_r(mult, 1))
    gap = (bar["open"] / pbar["close"] - 1) * 100
    if abs(gap) >= cfg["gap_pct"]:
        add("gap", "important", f"Opened with a {gap:+.2f}% gap.", gap_pct=_r(gap))

    def crossed(a, b):  # a crossed above b on the last bar: +1, below: -1
        if any(pd.isna(x) for x in (last[a], last[b], prev[a], prev[b])):
            return 0
        if prev[a] <= prev[b] and last[a] > last[b]:
            return 1
        if prev[a] >= prev[b] and last[a] < last[b]:
            return -1
        return 0

    c = crossed("close", "sma200")
    if c == -1:
        add("below_sma200", "important", f"Closed below its 200-day SMA ({_r(last['sma200'])}).", sma200=_r(last["sma200"]))
    elif c == 1:
        add("above_sma200", "informational", f"Closed above its 200-day SMA ({_r(last['sma200'])}).", sma200=_r(last["sma200"]))
    c = crossed("sma50", "sma200")
    if c == 1:
        add("golden_cross_200", "informational", "50-day SMA crossed above the 200-day SMA (golden cross).")
    elif c == -1:
        add("death_cross_200", "important", "50-day SMA crossed below the 200-day SMA (death cross).")
    if not pd.isna(last["rsi14"]) and not pd.isna(prev["rsi14"]):
        if last["rsi14"] >= cfg["rsi_high"] > prev["rsi14"]:
            add("rsi_overbought", "informational", f"RSI(14) rose to {last['rsi14']:.1f} (overbought zone).", rsi=_r(last["rsi14"]))
        if last["rsi14"] <= cfg["rsi_low"] < prev["rsi14"]:
            add("rsi_oversold", "informational", f"RSI(14) fell to {last['rsi14']:.1f} (oversold zone).", rsi=_r(last["rsi14"]))
    c = crossed("macd", "signal")
    if c:
        add("macd_cross", "informational", f"MACD crossed {'above' if c == 1 else 'below'} its signal line.")
    yr = df.iloc[-253:-1]
    if len(yr) > 200:
        if bar["high"] > yr["high"].max():
            add("high_52w", "informational", f"New 52-week high ({_r(bar['high'])}).", high=_r(bar["high"]))
        if bar["low"] < yr["low"].min():
            add("low_52w", "important", f"New 52-week low ({_r(bar['low'])}).", low=_r(bar["low"]))
    return out


def intraday_signals(daily: pd.DataFrame, bars: pd.DataFrame, cfg: dict) -> list[dict]:
    """During market hours: move versus previous close, and volume pace versus the 20-day average."""
    if daily is None or len(daily) < 30 or bars is None or bars.empty:
        return []
    day = bars.index[-1].date()
    hist = daily[daily.index.date < day]
    if len(hist) < 30:
        return []
    prev_close = hist["close"].iloc[-1]
    price = bars["close"].iloc[-1]
    move = (price / prev_close - 1) * 100
    sd = hist["close"].pct_change().iloc[-60:].std() * 100
    out = []
    if sd and abs(move) >= cfg["move_sigma"] * sd and abs(move) >= MIN_MOVE_PCT:
        out.append({"date": day, "kind": "big_move", "severity": "important",
                    "message": f"Trading {move:+.2f}% vs previous close ({abs(move) / sd:.1f}x usual daily move; delayed data).",
                    "detail": {"change_pct": _r(move), "intraday": True}})
    avg20 = hist["volume"].iloc[-20:].mean()
    elapsed = min(1.0, max(0.05, len(bars) / 25))  # ~25 fifteen-minute bars per session
    vol = bars["volume"].sum()
    if avg20 and vol >= cfg["volume_multiple"] * avg20 * elapsed:
        out.append({"date": day, "kind": "volume_spike", "severity": "informational",
                    "message": f"Volume running at {vol / (avg20 * elapsed):.1f}x the normal pace (delayed data).",
                    "detail": {"multiple": _r(vol / (avg20 * elapsed), 1), "intraday": True}})
    return out
