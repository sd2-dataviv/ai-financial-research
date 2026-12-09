"""Technical indicators on daily OHLCV (pandas/numpy only; Wilder smoothing where the indicator defines it).

Input frames have columns open, high, low, close, volume and a DatetimeIndex.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

TRADING_DAYS = 252


# --------------------------------------------------------------------------- primitives
def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def wilder(s: pd.Series, n: int) -> pd.Series:
    """Wilder's smoothing: seed with the simple mean of the first n values, then
    avg_t = (avg_{t-1} * (n - 1) + x_t) / n."""
    x = s.to_numpy(dtype=float)
    out = np.full(len(x), np.nan)
    valid = np.where(~np.isnan(x))[0]
    if len(valid) < n:
        return pd.Series(out, index=s.index)
    start = valid[0]
    if start + n > len(x):
        return pd.Series(out, index=s.index)
    out[start + n - 1] = np.nanmean(x[start : start + n])
    for i in range(start + n, len(x)):
        xi = 0.0 if np.isnan(x[i]) else x[i]
        out[i] = (out[i - 1] * (n - 1) + xi) / n
    return pd.Series(out, index=s.index)


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = wilder(delta.clip(lower=0), n)
    loss = wilder((-delta).clip(lower=0), n)
    rs = gain / loss
    out = 100 - 100 / (1 + rs)
    out[(loss == 0) & gain.notna()] = 100.0
    return out


def macd(close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0) -> pd.DataFrame:
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    upper, lower = mid + k * sd, mid - k * sd
    return pd.DataFrame({
        "mid": mid, "upper": upper, "lower": lower,
        "pct_b": (close - lower) / (upper - lower), "bandwidth": (upper - lower) / mid,
    })


def true_range(df: pd.DataFrame) -> pd.Series:
    prev = df["close"].shift(1)
    return pd.concat([df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()], axis=1).max(axis=1)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    tr = true_range(df)
    tr.iloc[0] = np.nan  # first bar has no previous close
    return wilder(tr, n)


def adx(df: pd.DataFrame, n: int = 14) -> pd.DataFrame:
    up = df["high"].diff()
    down = -df["low"].diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    plus_dm.iloc[0] = minus_dm.iloc[0] = np.nan
    tr = true_range(df)
    tr.iloc[0] = np.nan
    atr_ = wilder(tr, n)
    plus_di = 100 * wilder(plus_dm, n) / atr_
    minus_di = 100 * wilder(minus_dm, n) / atr_
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di)
    return pd.DataFrame({"adx": wilder(dx, n), "plus_di": plus_di, "minus_di": minus_di})


def rolling_vwap(df: pd.DataFrame, n: int = 20) -> pd.Series:
    """Rolling n-day VWAP from daily bars (typical price x volume). Daily data cannot give intraday VWAP."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = (tp * df["volume"]).rolling(n, min_periods=n).sum()
    vol = df["volume"].rolling(n, min_periods=n).sum()
    return pv / vol.replace(0, np.nan)


# --------------------------------------------------------------------------- levels
def swing_points(df: pd.DataFrame, window: int = 5) -> tuple[pd.Series, pd.Series]:
    """Swing highs/lows: bars that are the extreme of a centred (2*window+1) window."""
    w = 2 * window + 1
    highs = df["high"][df["high"] == df["high"].rolling(w, center=True).max()]
    lows = df["low"][df["low"] == df["low"].rolling(w, center=True).min()]
    return highs, lows


def _cluster(levels: list[float], tol: float) -> list[tuple[float, int]]:
    """Merge levels within `tol` (fraction) of each other; returns (level, touches)."""
    out: list[list[float]] = []
    for lv in sorted(levels):
        if out and abs(lv - np.mean(out[-1])) / np.mean(out[-1]) <= tol:
            out[-1].append(lv)
        else:
            out.append([lv])
    return [(float(np.mean(c)), len(c)) for c in out]


def support_resistance(df: pd.DataFrame, lookback: int = TRADING_DAYS, window: int = 5, tol: float = 0.015,
                       count: int = 3) -> dict:
    d = df.tail(lookback)
    if len(d) < 2 * window + 2:
        return {"supports": [], "resistances": []}
    highs, lows = swing_points(d, window)
    price = float(d["close"].iloc[-1])
    levels = _cluster(list(highs.values) + list(lows.values), tol)
    supports = sorted([lv for lv in levels if lv[0] < price], key=lambda x: price - x[0])[:count]
    resist = sorted([lv for lv in levels if lv[0] > price], key=lambda x: x[0] - price)[:count]
    fmt = lambda xs: [{"level": round(l, 2), "touches": t, "distance_pct": round((l / price - 1) * 100, 2)} for l, t in xs]
    return {"supports": fmt(supports), "resistances": fmt(resist)}


FIB_RATIOS = (0.0, 0.236, 0.382, 0.5, 0.618, 0.786, 1.0)


def fibonacci(df: pd.DataFrame, lookback: int = TRADING_DAYS) -> dict:
    """Retracement levels of the swing between the lookback high and low.

    If the high came after the low (up-move), retracements are measured down from the high; otherwise up from the low.
    """
    d = df.tail(lookback)
    hi_idx, lo_idx = d["high"].idxmax(), d["low"].idxmin()
    hi, lo = float(d["high"].max()), float(d["low"].min())
    up_move = hi_idx > lo_idx
    levels = []
    for r in FIB_RATIOS:
        price = hi - (hi - lo) * r if up_move else lo + (hi - lo) * r
        levels.append({"ratio": r, "level": round(price, 2)})
    return {"direction": "up" if up_move else "down", "swing_high": round(hi, 2), "swing_low": round(lo, 2),
            "swing_high_date": hi_idx.date().isoformat(), "swing_low_date": lo_idx.date().isoformat(),
            "levels": levels}


# --------------------------------------------------------------------------- relative
def daily_returns(close: pd.Series) -> pd.Series:
    return close.pct_change()


def beta(stock: pd.Series, bench: pd.Series, window: int = TRADING_DAYS) -> float | None:
    r = pd.concat([daily_returns(stock), daily_returns(bench)], axis=1, join="inner").dropna().tail(window)
    if len(r) < 60:
        return None
    var = r.iloc[:, 1].var()
    return float(r.iloc[:, 0].cov(r.iloc[:, 1]) / var) if var else None


def period_return(close: pd.Series, days: int) -> float | None:
    c = close.dropna()
    if len(c) <= days:
        return None
    return float((c.iloc[-1] / c.iloc[-1 - days] - 1) * 100)


RETURN_PERIODS = {"1m": 21, "3m": 63, "6m": 126, "1y": 252, "3y": 756, "5y": 1260}


def returns_table(close: pd.Series) -> dict[str, float | None]:
    return {k: _r(period_return(close, n)) for k, n in RETURN_PERIODS.items()}


def annualized_volatility(close: pd.Series, window: int = TRADING_DAYS) -> float | None:
    r = daily_returns(close).dropna().tail(window)
    return float(r.std() * math.sqrt(TRADING_DAYS) * 100) if len(r) > 20 else None


def max_drawdown(close: pd.Series, window: int = TRADING_DAYS) -> float | None:
    c = close.dropna().tail(window)
    if c.empty:
        return None
    return float(((c / c.cummax()) - 1).min() * 100)


# --------------------------------------------------------------------------- summary
def _r(x, nd: int = 2):
    if x is None:
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else round(f, nd)


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """All indicator series in one frame (used by charts and the summary)."""
    c = df["close"]
    out = pd.DataFrame(index=df.index)
    out["close"] = c
    for n in (20, 50, 200):
        out[f"sma{n}"] = sma(c, n)
        out[f"ema{n}"] = ema(c, n)
    out["rsi14"] = rsi(c, 14)
    out = out.join(macd(c))
    bb = bollinger(c)
    out = out.join(bb.add_prefix("bb_"))
    out["atr14"] = atr(df, 14)
    out = out.join(adx(df, 14))
    out["vwap20"] = rolling_vwap(df, 20)
    out["vol_avg20"] = df["volume"].rolling(20, min_periods=20).mean()
    out["volume"] = df["volume"]
    return out


def _last_cross(fast: pd.Series, slow: pd.Series, within: int) -> str | None:
    diff = (fast - slow).dropna().tail(within + 1)
    if len(diff) < 2:
        return None
    sign = np.sign(diff)
    changes = sign.diff().fillna(0)
    if (changes > 0).any():
        return "bullish"
    if (changes < 0).any():
        return "bearish"
    return None


def summarize(df: pd.DataFrame, bench: pd.DataFrame | None = None, sector: pd.DataFrame | None = None,
              rsi_high: float = 70, rsi_low: float = 30) -> dict:
    """Latest technical state with plain-language signals. All numbers are computed, never estimated."""
    if df is None or len(df) < 30:
        return {"available": False, "reason": "not enough price history"}
    ind = compute_indicators(df)
    last = ind.iloc[-1]
    close = float(last["close"])
    c = df["close"]
    yr = df.tail(TRADING_DAYS)
    hi52, lo52 = float(yr["high"].max()), float(yr["low"].min())

    def above(col):
        v = last.get(col)
        return None if pd.isna(v) else bool(close > v)

    trend = "insufficient data"
    if not pd.isna(last["sma50"]) and not pd.isna(last["sma200"]):
        if close > last["sma50"] > last["sma200"]:
            trend = "uptrend"
        elif close < last["sma50"] < last["sma200"]:
            trend = "downtrend"
        else:
            trend = "mixed"

    adx_v = _r(last["adx"])
    rsi_v = _r(last["rsi14"])
    signals: list[dict] = []

    def sig(kind, text, tone):
        signals.append({"kind": kind, "text": text, "tone": tone})

    if above("sma200") is not None:
        sig("vs_sma200", f"Price is {'above' if above('sma200') else 'below'} its 200-day SMA "
            f"({_r(last['sma200'])}).", "positive" if above("sma200") else "negative")
    if above("sma50") is not None:
        sig("vs_sma50", f"Price is {'above' if above('sma50') else 'below'} its 50-day SMA ({_r(last['sma50'])}).",
            "positive" if above("sma50") else "negative")
    cross = _last_cross(ind["sma50"], ind["sma200"], 10)
    if cross:
        sig("golden_cross" if cross == "bullish" else "death_cross",
            f"50-day SMA crossed {'above' if cross == 'bullish' else 'below'} the 200-day SMA in the last 10 sessions.",
            "positive" if cross == "bullish" else "negative")
    if rsi_v is not None:
        if rsi_v >= rsi_high:
            sig("rsi_overbought", f"RSI(14) is {rsi_v}, in overbought territory (>= {rsi_high}).", "caution")
        elif rsi_v <= rsi_low:
            sig("rsi_oversold", f"RSI(14) is {rsi_v}, in oversold territory (<= {rsi_low}).", "caution")
        else:
            sig("rsi_neutral", f"RSI(14) is {rsi_v} (neutral range).", "neutral")
    mcross = _last_cross(ind["macd"], ind["signal"], 5)
    if mcross:
        sig("macd_cross", f"MACD crossed {'above' if mcross == 'bullish' else 'below'} its signal line in the last 5 sessions.",
            "positive" if mcross == "bullish" else "negative")
    if adx_v is not None:
        strength = "strong" if adx_v >= 25 else "weak or absent"
        sig("adx", f"ADX(14) is {adx_v}: trend strength is {strength}.", "neutral")
    vol_ratio = None
    if not pd.isna(last["vol_avg20"]) and last["vol_avg20"]:
        vol_ratio = _r(last["volume"] / last["vol_avg20"])
        if vol_ratio and vol_ratio >= 2:
            sig("volume_spike", f"Volume is {vol_ratio}x its 20-day average.", "caution")

    out = {
        "available": True,
        "as_of": df.index[-1].date().isoformat(),
        "close": _r(close),
        "trend": trend,
        "sma": {f"sma{n}": _r(last[f"sma{n}"]) for n in (20, 50, 200)},
        "ema": {f"ema{n}": _r(last[f"ema{n}"]) for n in (20, 50, 200)},
        "price_vs_sma_pct": {f"sma{n}": _r((close / last[f"sma{n}"] - 1) * 100) if not pd.isna(last[f"sma{n}"]) else None
                             for n in (20, 50, 200)},
        "rsi14": rsi_v,
        "macd": {"macd": _r(last["macd"]), "signal": _r(last["signal"]), "hist": _r(last["hist"])},
        "bollinger": {"upper": _r(last["bb_upper"]), "mid": _r(last["bb_mid"]), "lower": _r(last["bb_lower"]),
                      "pct_b": _r(last["bb_pct_b"]), "bandwidth_pct": _r(last["bb_bandwidth"] * 100)},
        "atr14": _r(last["atr14"]),
        "atr_pct": _r(last["atr14"] / close * 100) if not pd.isna(last["atr14"]) else None,
        "adx14": {"adx": adx_v, "plus_di": _r(last["plus_di"]), "minus_di": _r(last["minus_di"])},
        "vwap20": _r(last["vwap20"]),
        "volume": {"last": _r(last["volume"], 0), "avg20": _r(last["vol_avg20"], 0), "ratio": vol_ratio},
        "week52": {"high": _r(hi52), "low": _r(lo52), "from_high_pct": _r((close / hi52 - 1) * 100),
                   "from_low_pct": _r((close / lo52 - 1) * 100)},
        "levels": support_resistance(df),
        "fibonacci": fibonacci(df),
        "returns_pct": returns_table(c),
        "volatility_1y_pct": _r(annualized_volatility(c)),
        "max_drawdown_1y_pct": _r(max_drawdown(c)),
        "signals": signals,
    }
    if bench is not None and len(bench) > 60:
        out["beta_1y_vs_nifty50"] = _r(beta(c, bench["close"]))
        out["relative_return_vs_nifty50_pct"] = {
            k: _r(a - b) if a is not None and b is not None else None
            for (k, a), b in zip(returns_table(c).items(), returns_table(bench["close"]).values())
        }
    if sector is not None and len(sector) > 60:
        out["relative_return_vs_sector_pct"] = {
            k: _r(a - b) if a is not None and b is not None else None
            for (k, a), b in zip(returns_table(c).items(), returns_table(sector["close"]).values())
        }
    return out
