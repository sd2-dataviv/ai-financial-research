import numpy as np
import pandas as pd
import pytest

from app.analytics import technicals as t

# Classic 14-period RSI worked example (Wilder smoothing), as published by StockCharts.
RSI_CLOSES = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28,
              46.28, 46.00, 46.03, 46.41, 46.22, 45.64, 46.21, 46.25, 45.71, 46.45, 45.78, 45.35, 44.03, 44.18,
              44.22, 44.57, 43.42, 42.66, 43.13]
RSI_EXPECTED = [70.53, 66.32, 66.55, 69.41, 66.36, 57.97, 62.93, 63.26, 56.06, 62.38, 54.71, 50.42, 39.99, 41.46,
                41.87, 45.46, 37.30, 33.08, 37.77]


def make_ohlcv(closes, seed=0):
    rng = np.random.default_rng(seed)
    c = pd.Series(closes, index=pd.bdate_range("2024-01-01", periods=len(closes)), dtype=float)
    spread = np.abs(rng.normal(0, 0.01, len(c))) * c
    return pd.DataFrame({"open": c.shift(1).fillna(c), "high": c + spread, "low": c - spread, "close": c,
                         "volume": rng.integers(1e5, 1e6, len(c)).astype(float)})


def test_rsi_matches_published_example():
    r = t.rsi(pd.Series(RSI_CLOSES), 14)
    got = r.dropna().round(2).tolist()
    assert len(got) == len(RSI_EXPECTED)
    # The published table rounds its intermediate averages (giving 70.53); exact arithmetic
    # (as in TA-Lib) gives 70.46. Allow that rounding drift against the table...
    assert got == pytest.approx(RSI_EXPECTED, abs=0.1)
    # ...and pin the exact first value.
    assert got[0] == pytest.approx(70.46, abs=0.005)


def test_rsi_all_gains_is_100():
    r = t.rsi(pd.Series(np.arange(1, 40, dtype=float)), 14)
    assert r.dropna().iloc[-1] == 100.0


def test_wilder_seed_and_recursion():
    s = pd.Series([1, 2, 3, 4, 5, 6], dtype=float)
    w = t.wilder(s, 3)
    assert np.isnan(w.iloc[1])
    assert w.iloc[2] == pytest.approx(2.0)
    assert w.iloc[3] == pytest.approx((2.0 * 2 + 4) / 3)


def test_sma_ema_and_macd_shapes():
    closes = list(np.linspace(100, 200, 300))
    df = make_ohlcv(closes)
    assert t.sma(df["close"], 200).iloc[-1] == pytest.approx(np.mean(closes[-200:]))
    m = t.macd(df["close"])
    # steady uptrend: fast EMA above slow EMA
    assert m["macd"].iloc[-1] > 0
    assert m["hist"].iloc[-1] == pytest.approx(m["macd"].iloc[-1] - m["signal"].iloc[-1])


def test_bollinger_constant_series_has_zero_width():
    bb = t.bollinger(pd.Series([10.0] * 30))
    assert bb["upper"].iloc[-1] == bb["lower"].iloc[-1] == 10.0


def test_atr_and_adx_bounds():
    rng = np.random.default_rng(1)
    closes = 100 + np.cumsum(rng.normal(0, 1, 300))
    df = make_ohlcv(closes)
    a = t.atr(df).dropna()
    assert (a > 0).all()
    d = t.adx(df).dropna()
    assert ((d["adx"] >= 0) & (d["adx"] <= 100)).all()


def test_fibonacci_up_move_levels():
    closes = list(np.linspace(100, 200, 260))
    f = t.fibonacci(make_ohlcv(closes))
    assert f["direction"] == "up"
    levels = {lv["ratio"]: lv["level"] for lv in f["levels"]}
    assert levels[0.0] == pytest.approx(f["swing_high"])
    assert levels[1.0] == pytest.approx(f["swing_low"])
    assert levels[0.5] == pytest.approx((f["swing_high"] + f["swing_low"]) / 2, abs=0.01)


def test_beta_of_series_with_itself_is_one():
    rng = np.random.default_rng(2)
    closes = 100 * np.cumprod(1 + rng.normal(0, 0.01, 300))
    s = pd.Series(closes, index=pd.bdate_range("2024-01-01", periods=300))
    assert t.beta(s, s) == pytest.approx(1.0)
    doubled = s.pct_change().fillna(0).mul(2).add(1).cumprod() * 100
    assert t.beta(doubled, s) == pytest.approx(2.0, rel=1e-6)


def test_summary_uptrend_and_signals():
    closes = list(np.linspace(100, 300, 400))
    s = t.summarize(make_ohlcv(closes), bench=make_ohlcv(list(np.linspace(100, 150, 400))))
    assert s["available"] and s["trend"] == "uptrend"
    kinds = {x["kind"] for x in s["signals"]}
    assert "vs_sma200" in kinds and "rsi_overbought" in kinds
    assert s["relative_return_vs_nifty50_pct"]["1y"] > 0
    assert s["week52"]["from_high_pct"] <= 0


def test_summary_needs_history():
    assert t.summarize(make_ohlcv([1.0] * 10))["available"] is False
