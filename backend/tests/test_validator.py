from app.research.validator import check_text, fact_numbers, validate_sections

FACTS = {
    "fundamentals": {"valuation": {"pe": 21.87, "pb": 1.99, "market_cap_cr": 1795894.0},
                     "growth": {"revenue": {"cagr_3y_pct": 6.39, "yoy_pct": 9.59}},
                     "latest": {"roe": {"value": 9.25}, "debt_equity": {"value": 0.42}}},
    "technicals": {"rsi14": 49.81, "signals": [{"text": "Price is above its 200-day SMA (1316.16)."}]},
}
POOL = fact_numbers(FACTS)


def test_known_numbers_pass_with_rounding():
    t = "The stock trades at a P/E of 21.9x with ROE of 9.25% and revenue CAGR of 6.4% over 3 years."
    assert check_text(t, POOL) == []


def test_unit_conversions_pass():
    # 17,95,894 crore written as lakh crore, and D/E 0.42 as 42%
    assert check_text("Market cap is about ₹17.96 lakh crore.", POOL) == []
    assert check_text("Debt is 42% of equity.", POOL) == []
    assert check_text("Market capitalisation of ₹17,95,894 crore.", POOL) == []


def test_labels_are_ignored():
    t = "In FY26 the 200-day SMA stayed above the 50-day; RSI(14) and MACD (12, 26, 9) were neutral in 2026."
    assert check_text(t, POOL) == []


def test_invented_number_is_flagged():
    issues = check_text("Revenue grew 23.4% last year.", POOL)
    assert [i["value"] for i in issues] == ["23.4"]
    assert "23.4" in issues[0]["context"]


def test_validate_sections_reports_section():
    flags = validate_sections(
        [{"id": "valuation", "title": "Valuation", "paragraphs": [{"text": "P/E is 35.2x."}], "key_points": []}],
        FACTS)
    assert flags and flags[0]["section"] == "valuation"


def test_malformed_digit_grouping_is_flagged():
    from app.research.validator import check_text, fact_numbers

    pool = fact_numbers({"ebitda": 37061.08, "revenue": 1057219.0})
    bad = check_text("EBITDA rose to ₹3,70,61.08 crore.", pool)
    assert bad and bad[0]["kind"] == "malformed"
    assert check_text("EBITDA rose to ₹37,061.08 crore and revenue to ₹10,57,219 crore.", pool) == []
    assert check_text("Revenue was ₹1,057,219 crore.", pool) == []  # Western grouping is fine


def test_prompt_numbers_are_preformatted():
    from app.agents.base import compact

    out = compact({"rev": 1057219.0, "ebitda": 37061.08, "pe": 21.87, "year": 2026})
    assert '"10,57,219"' in out and '"37,061.08"' in out and "21.87" in out and "2026" in out and "2,026" not in out


def test_leaked_basis_labels_are_stripped():
    from app.agents.base import strip_labels

    assert strip_labels("ROE of 31.1% (verified_fact).") == "ROE of 31.1%."
    assert strip_labels("upside (scenario_base). However") == "upside. However"
    assert strip_labels("EPS (diluted) rose; RSI (14) is 42") == "EPS (diluted) rose; RSI (14) is 42"


def test_research_spec_entities_from_text_or_list():
    from app.research.spec import ResearchSpec
    assert ResearchSpec(research_type="company", entities="itc").entities == ["ITC"]
    assert ResearchSpec(research_type="comparison", entities="ITC, tcs ,, INFY").entities == ["ITC", "TCS", "INFY"]
    assert ResearchSpec(research_type="comparison", entities=["itc", " TCS "]).entities == ["ITC", "TCS"]
    assert ResearchSpec(research_type="sector", entities="Banking").entities == ["banking"]
    assert ResearchSpec().entities == []
