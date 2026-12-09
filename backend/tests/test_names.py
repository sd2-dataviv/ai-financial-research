from app.providers.names import build_matcher

M = build_matcher({"ITC": ["ITC"], "SBIN": ["SBI", "State Bank of India"]})


def test_itc_input_tax_credit_is_not_the_company():
    assert M("GSTAT rules ITC cannot be denied without determining ineligible credit") == []
    assert M("Interest on wrongly availed ITC restricted to actual utilisation") == []


def test_itc_company_mentions_still_match():
    assert M("ITC shares rise after Q2 results") == ["ITC"]
    assert M("ITC Hotels demerger: what it means") == ["ITC"]
    assert M("ITC's cigarette volumes grow 6%") == ["ITC"]
    assert M("ITC Ltd faces GST demand of Rs 100 crore") == ["ITC"]  # company form wins over tax context


def test_other_companies_unaffected():
    assert M("SBI raises lending rates") == ["SBIN"]


def test_bank_tax_tribunal_context():
    m = build_matcher({"SBIN": ["SBI", "State Bank of India"]})
    assert m("ITAT remands addition of Rs 31.74 lakh cash deposits in SBI account u/s 69A for fresh verification") == []
    assert m("SBI shares rise after Q2 net profit beats estimates") == ["SBIN"]
    assert m("SBI cuts lending rates by 10 bps") == ["SBIN"]


def test_tcs_and_itc_other_meanings():
    m = build_matcher({"TCS": ["TCS", "Tata Consultancy Services"], "ITC": ["ITC"]})
    assert m("No Transfer Pricing Adjustment for Brand Royalty Where Assessee Does Not Own Brand - ITAT; TCS u/s 206C") == []
    assert m("TCS rate on foreign remittance under LRS cut to 2%") == []
    assert m("TCS shares rise after Mistral AI partnership") == ["TCS"]
    assert m("High Court grants bail to man running 42 fake firms in Rs 178 crore ITC fraud") == []
    assert m("Economic Analysis of Trade focus of US International Trade Commission (ITC) inquiry") == []
    assert m("ITC shareholders approve final dividend") == ["ITC"]
