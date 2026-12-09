import pytest

from app.analytics import fundamentals as f
from app.analytics import peers, scenario
from app.analytics.portfolio import valuate

YEARS = ["2022-03-31", "2023-03-31", "2024-03-31", "2025-03-31", "2026-03-31"]


def series(*vals):
    return dict(zip(YEARS, vals))


STATEMENTS = {
    "annual": {
        "revenue": series(1000, 1100, 1210, 1331, 1464.1),  # +10% a year
        "ebitda": series(200, 220, 242, 266.2, 292.82),
        "ebit": series(150, 165, 181.5, 199.65, 219.6),
        "pat": series(100, 110, 121, 133.1, 146.41),
        "eps": series(10, 11, 12.1, 13.31, 14.641),
        "total_equity": series(500, 600, 700, 800, 900),
        "total_assets": series(1500, 1600, 1700, 1800, 1900),
        "current_liabilities": series(300, 300, 300, 300, 300),
        "total_debt": series(400, 400, 300, 200, 100),
        "cash": series(50, 50, 50, 50, 50),
        "interest_expense": series(-20, -20, -15, -10, -5),
        "cfo": series(120, 130, 140, 150, 160),
        "capex": series(-50, -50, -50, -50, -50),
        "dividends_paid": series(-20, -22, -24, -26, -28),
        "shares_outstanding": series(1e8, 1e8, 1e8, 1e8, 1e8),
    },
    "quarterly": {
        "eps": {"2025-06-30": 3.5, "2025-09-30": 3.6, "2025-12-31": 3.7, "2026-03-31": 4.0},
        "revenue": {"2025-03-31": 350, "2025-06-30": 360, "2025-09-30": 365, "2025-12-31": 370, "2026-03-31": 385},
        "pat": {"2025-03-31": 35, "2025-06-30": 36, "2025-09-30": 36, "2025-12-31": 37, "2026-03-31": 40},
    },
    "source": "test",
}


def test_fy_labels():
    assert f.fy_label("2026-03-31") == "FY26"
    assert f.fy_label("2026-09-30", quarterly=True) == "Q2 FY27"
    assert f.fy_label("2026-03-31", quarterly=True) == "Q4 FY26"


def test_cagr():
    assert f.cagr(100, 146.41, 4) == pytest.approx(10.0)
    assert f.cagr(-5, 10, 3) is None


def test_analyze_ratios_growth_valuation():
    a = f.analyze(STATEMENTS, {}, price=300.0)
    assert a["available"]
    rows = a["annual"]["rows"]
    assert a["annual"]["periods"][-1] == "FY26"
    # ROE uses average equity: 146.41 / ((800 + 900) / 2)
    assert rows["roe"][-1] == pytest.approx(146.41 / 850 * 100, abs=0.01)
    # ROCE: EBIT / avg(TA - CL) = 219.6 / avg(1500, 1600)
    assert rows["roce"][-1] == pytest.approx(219.6 / 1550 * 100, abs=0.01)
    assert rows["debt_equity"][-1] == pytest.approx(100 / 900, abs=0.01)
    assert rows["interest_coverage"][-1] == pytest.approx(219.6 / 5, abs=0.01)
    assert rows["fcf"][-1] == pytest.approx(110)
    assert rows["dividend_payout"][-1] == pytest.approx(28 / 146.41 * 100, abs=0.01)
    assert a["growth"]["revenue"]["yoy_pct"] == pytest.approx(10.0)
    assert a["growth"]["revenue"]["cagr_3y_pct"] == pytest.approx(10.0)
    assert a["growth"]["revenue"]["cagr_max"]["years"] == 4
    v = a["valuation"]
    assert v["eps"] == pytest.approx(14.8)  # TTM from four consecutive quarters
    assert v["eps_basis"].startswith("TTM")
    assert v["pe"] == pytest.approx(300 / 14.8, abs=0.01)
    assert v["market_cap_cr"] == pytest.approx(3000)  # 300 x 1e8 / 1e7
    assert v["pb"] == pytest.approx(3000 / 900, abs=0.01)
    assert v["enterprise_value_cr"] == pytest.approx(3000 + 100 - 50)
    q = a["quarterly_summary"]
    assert q["revenue_yoy_pct"] == pytest.approx((385 / 350 - 1) * 100, abs=0.01)
    assert q["yoy_compared_with"] == "Q4 FY25"


def test_ttm_falls_back_when_quarters_gap():
    st = {**STATEMENTS, "quarterly": {"eps": {"2025-03-31": 3, "2025-09-30": 3, "2025-12-31": 3, "2026-03-31": 3}}}
    a = f.analyze(st, {}, price=300.0)
    assert a["valuation"]["eps_basis"] == "annual"
    assert a["valuation"]["eps"] == pytest.approx(14.64, abs=0.01)


def test_bank_skips_non_meaningful_ratios():
    a = f.analyze(STATEMENTS, {}, price=300.0, is_bank=True)
    assert "roce" not in a["annual"]["rows"]
    assert "roe" in a["annual"]["rows"]
    assert a["valuation"]["ev_ebitda"] is None


def test_no_data():
    assert f.analyze({"annual": {}}, {}, 100)["available"] is False


def test_peer_matrix_ranks():
    rows = [
        {"symbol": "A", "name": "A", "roe": 20, "pe": 15, "market_cap_cr": 100},
        {"symbol": "B", "name": "B", "roe": 10, "pe": -5, "market_cap_cr": 300},
        {"symbol": "C", "name": "C", "roe": 15, "pe": 30, "market_cap_cr": 200},
    ]
    m = peers.build_matrix(rows, focus="A")
    assert m["focus_ranks"]["roe"]["rank"] == 1
    assert m["ranks"]["A"]["pe"]["rank"] == 1  # lower P/E ranks better
    assert "pe" not in m["ranks"]["B"]  # negative multiple unranked
    assert m["rows"][0]["symbol"] == "B"  # sorted by market cap
    assert m["medians"]["roe"] == 15


def test_scenario_base_case_math():
    a = f.analyze(STATEMENTS, {}, price=300.0)
    s = scenario.build(a, years=3)
    assert s["available"]
    base = s["cases"]["base"]
    assert base["assumptions"]["revenue_growth_pct"] == pytest.approx(10.0)
    assert s["cases"]["bull"]["implied_value_per_share"] > base["implied_value_per_share"] > s["cases"]["bear"]["implied_value_per_share"]


def test_portfolio_valuation():
    out = valuate(
        [{"symbol": "X", "quantity": 10, "avg_price": 100}, {"symbol": "Y", "quantity": 5, "avg_price": 200}],
        {"X": {"close": 110, "prev_close": 100, "change_pct": 10, "date": "2026-12-08"},
         "Y": {"close": 180, "prev_close": 180, "change_pct": 0, "date": "2026-12-08"}},
        {"X": "IT", "Y": None},
    )
    t = out["totals"]
    assert t["cost"] == 2000 and t["value"] == 2000 and t["pnl"] == 0
    assert t["day_pnl"] == 100
    assert {a["sector"] for a in out["allocation"]} == {"IT", "Unclassified"}
    assert out["concentration"]["top1_pct"] == 55.0


def test_eps_derived_when_source_omits_it():
    annual = {k: v for k, v in STATEMENTS["annual"].items() if k != "eps"}
    st = {"annual": annual, "quarterly": {"pat": STATEMENTS["quarterly"]["pat"]}}
    a = f.analyze(st, {}, price=300.0)
    # PAT 146.41 crore x 1e7 / 1e8 shares = 14.641
    assert a["annual"]["rows"]["eps"][-1] == pytest.approx(14.64, abs=0.01)
    assert "derived" in a["valuation"]["eps_basis"]
    assert a["valuation"]["pe"] is not None


def test_foreign_currency_statements_converted_to_inr_crore():
    import pandas as pd
    from app.providers.market import normalize_statements

    inc = pd.DataFrame({pd.Timestamp("2026-03-31"): [20e9]}, index=["Total Revenue"])
    bal = pd.DataFrame({pd.Timestamp("2026-03-31"): [5e9, 1e9]}, index=["Stockholders Equity", "Ordinary Shares Number"])
    rates = {"income": 85.0, "balance": 88.0}
    out = normalize_statements({"income": inc, "balance": bal}, fx=lambda stmt, d, days: rates[stmt])
    assert out["revenue"]["2026-03-31"] == pytest.approx(20e9 * 85 / 1e7)  # period-average rate
    assert out["total_equity"]["2026-03-31"] == pytest.approx(5e9 * 88 / 1e7)  # period-end rate
    assert out["shares_outstanding"]["2026-03-31"] == 1e9  # counts are never converted
