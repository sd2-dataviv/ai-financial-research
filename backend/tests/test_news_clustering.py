import math

from app.monitoring.news_pipeline import _lexical, _words


def _idf(titles):
    df = {}
    for t in titles:
        for w in _words(t):
            df[w] = df.get(w, 0) + 1
    return {w: math.log((len(titles) + 1) / (c + 1)) for w, c in df.items()}


TITLES = [
    "Infosys and TITAN Group enter strategic collaboration on AI",
    "Infosys signs AI deal with infra firm Titan",
    "Infosys founder Narayana Murthy cautions IT firms about job cuts",
    "Infosys shares rise 3% as Nifty IT rallies",
    "HDFC Bank senior executive Rakesh Singh resigns",
    "HDFC Bank to stop SMS alerts for small UPI payments",
]
# Background headlines: in a real feed, words like "deal", "signs", "group", "firm" and "strategic" are common.
BACKGROUND = [
    "Wipro signs multi-year deal with European bank", "TCS enters strategic partnership with UK retailer",
    "Adani Group firm signs power deal", "L&T bags infra order from state firm", "Tata Group enters chip deal",
    "HCL Tech signs strategic deal with US insurer", "Mahindra Group firm enters EV collaboration",
    "Bharti Airtel signs deal for satellite services", "JSW Group firm signs infra pact",
    "Tech Mahindra enters collaboration with telecom group", "Paytm signs deal with fintech firm",
    "Vedanta Group firm signs mining deal", "NTPC enters strategic collaboration on green hydrogen",
]
IDF = _idf(TITLES + BACKGROUND)
OWN = _words("Infosys Limited") | {"infy"}


def test_stopwords_and_short_words_removed():
    w = _words("Infosys shares rise 3% as Nifty IT rallies")
    assert "shares" not in w and "nifty" not in w and "as" not in w
    assert "infosys" in w and "rallies" in w


def test_same_event_scores_well_above_different_event():
    same = _lexical(_words(TITLES[0]) - OWN, _words(TITLES[1]) - OWN, IDF)  # both about the Titan deal
    other = _lexical(_words(TITLES[1]) - OWN, _words(TITLES[2]) - OWN, IDF)  # Titan deal vs founder's remarks
    assert same > 0.25 and other < 0.1 and same > 3 * other


def test_no_overlap_is_zero():
    assert _lexical(_words(TITLES[4]), _words(TITLES[5]) - {"hdfc", "bank"}, IDF) == 0.0
