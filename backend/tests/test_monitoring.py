from datetime import datetime

import numpy as np
import pandas as pd
import pytest
from zoneinfo import ZoneInfo

from app.api.portfolio import parse_holdings_csv
from app.monitoring import signals
from app.monitoring.schedule import is_due
from app.providers.exchange import parse_feed, parse_fields
from app.providers.names import build_matcher, default_aliases, normalize

IST = ZoneInfo("Asia/Kolkata")
CFG = {"move_sigma": 2.5, "volume_multiple": 2.0, "gap_pct": 3.0, "rsi_high": 70, "rsi_low": 30}


def at(y, m, d, hh, mm):
    return datetime(y, m, d, hh, mm, tzinfo=IST)


# 2026-12-08 is a Tuesday, 2026-12-12 a Saturday
def test_daily_stage_runs_once_after_its_time_on_weekdays():
    cfg = {"enabled": True, "time": "08:30"}
    assert not is_due("premarket", cfg, at(2026, 12, 8, 8, 0), None)
    assert is_due("premarket", cfg, at(2026, 12, 8, 8, 31), None)
    assert not is_due("premarket", cfg, at(2026, 12, 8, 9, 0), at(2026, 12, 8, 8, 31))
    assert not is_due("premarket", cfg, at(2026, 12, 12, 8, 31), None)  # Saturday
    assert not is_due("premarket", cfg, at(2026, 12, 8, 13, 0), None)  # slot missed by >3h
    assert not is_due("premarket", {**cfg, "enabled": False}, at(2026, 12, 8, 8, 31), None)


def test_intraday_window_and_interval():
    cfg = {"enabled": True, "start": "09:15", "end": "15:30", "every_minutes": 15}
    assert not is_due("intraday", cfg, at(2026, 12, 8, 9, 0), None)
    assert is_due("intraday", cfg, at(2026, 12, 8, 10, 0), None)
    assert not is_due("intraday", cfg, at(2026, 12, 8, 10, 5), at(2026, 12, 8, 10, 0))
    assert is_due("intraday", cfg, at(2026, 12, 8, 10, 15), at(2026, 12, 8, 10, 0))
    assert not is_due("intraday", cfg, at(2026, 12, 8, 16, 0), None)


def _df(closes, volumes=None, opens=None):
    idx = pd.bdate_range("2025-01-01", periods=len(closes))
    c = pd.Series(closes, index=idx, dtype=float)
    return pd.DataFrame({"open": opens if opens is not None else c.shift(1).fillna(c), "high": c * 1.005,
                         "low": c * 0.995, "close": c,
                         "volume": volumes if volumes is not None else np.full(len(c), 1e6)})


def test_daily_signals_big_move_gap_and_volume():
    rng = np.random.default_rng(0)
    closes = list(100 * np.cumprod(1 + rng.normal(0, 0.005, 299)))
    closes.append(closes[-1] * 0.92)  # -8% day
    vols = np.full(300, 1e6)
    vols[-1] = 5e6
    opens = pd.Series(closes).shift(1).fillna(closes[0]).to_numpy(copy=True)
    opens[-1] = closes[-2] * 0.95  # -5% gap
    kinds = {s["kind"] for s in signals.daily_signals(_df(closes, vols, opens), CFG)}
    assert {"big_move", "volume_spike", "gap"} <= kinds


def test_quiet_day_has_no_alerting_signals():
    closes = list(np.linspace(100, 110, 300))
    sigs = signals.daily_signals(_df(closes), CFG)
    assert not {s["kind"] for s in sigs} & {"big_move", "gap", "volume_spike"}


def test_csv_zerodha_and_generic():
    zerodha = 'Instrument,Qty.,Avg. cost,LTP,Cur. val,P&L\n"INFY",10,1450.5,1500,15000,495\nTCS,5,3500,3600,18000,500\n'
    rows = parse_holdings_csv(zerodha)
    assert rows == [{"symbol": "INFY", "quantity": 10.0, "avg_price": 1450.5},
                    {"symbol": "TCS", "quantity": 5.0, "avg_price": 3500.0}]
    generic = "Portfolio export\nsymbol,quantity,avg_price\nRELIANCE,20,1250\n"
    assert parse_holdings_csv(generic)[0]["symbol"] == "RELIANCE"


def test_nse_rss_parsing():
    xml = b"""<rss version="2.0"><channel>
    <item><title>Patanjali Foods Limited - Ex-Date: 11-Dec-2026</title><link>https://x</link>
    <description>SERIES:EQ |PURPOSE:INTERIM DIVIDEND - RS 1.25 PER SHARE |RECORD DATE:11-Dec-2026</description>
    <pubDate>08-Dec-2026 06:12:01</pubDate></item></channel></rss>"""
    it = parse_feed("corporate_action", xml)[0]
    assert it["company_name"] == "Patanjali Foods Limited"
    assert it["event_date"].isoformat() == "2026-12-11"
    assert it["title"].startswith("Patanjali Foods Limited: INTERIM DIVIDEND")
    assert it["published_at"].hour == 6
    assert parse_fields("AS ON DATE : 30-Jun-2026 | PR_AND_PRGRP: 32.2")["PR_AND_PRGRP"] == "32.2"


def test_name_matching():
    assert normalize("Axis Bank Ltd.") == normalize("AXIS BANK LIMITED") == "axis bank"
    m = build_matcher({"TCS": default_aliases("TCS", "Tata Consultancy Services Limited"),
                       "IDEA": default_aliases("IDEA", "Vodafone Idea Limited")})
    assert m("TCS wins $1 bn deal") == ["TCS"]
    assert m("Tata Consultancy Services posts Q2 results") == ["TCS"]
    assert m("A good idea for investors") == []  # ambiguous ticker not used as alias
    assert m("Vodafone Idea raises funds") == ["IDEA"]
