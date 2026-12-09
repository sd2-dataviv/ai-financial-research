"""Registry of research parameters (for the Custom Research Builder) and metric definitions
(for the report's methodology appendix and the planner agent)."""
from __future__ import annotations

PARAMETER_GROUPS: list[dict] = [
    {"id": "growth", "label": "Revenue & profit growth", "default": True,
     "description": "Revenue, EBITDA, PAT and EPS trends, YoY growth and CAGR."},
    {"id": "returns", "label": "ROE / ROCE / ROA & margins", "default": True,
     "description": "Return ratios and operating, net and gross margins."},
    {"id": "valuation", "label": "P/E and valuation", "default": True,
     "description": "P/E, P/B, EV/EBITDA, PEG, dividend and earnings yield."},
    {"id": "debt_cashflow", "label": "Debt and cash flow", "default": True,
     "description": "Debt/equity, net debt/EBITDA, interest coverage, CFO, FCF, cash conversion."},
    {"id": "governance", "label": "Management and governance", "default": True,
     "description": "Key managerial persons, exchange filings on management changes, pledges, auditor events."},
    {"id": "quarterly", "label": "Quarterly results", "default": False,
     "description": "Last 4-8 quarters, YoY and QoQ comparison."},
    {"id": "shareholding", "label": "Shareholding pattern", "default": False,
     "description": "Promoter, public, FII/DII holdings and changes where available."},
    {"id": "technicals", "label": "Technical indicators", "default": False,
     "description": "Moving averages, RSI, MACD, Bollinger, ATR, ADX, VWAP, support/resistance, Fibonacci, beta."},
    {"id": "peers", "label": "Competitor benchmarking", "default": False,
     "description": "Peer table from the company's Nifty sector index with ranks and percentiles."},
    {"id": "news", "label": "News and developments", "default": False,
     "description": "Recent exchange filings and news, classified by importance."},
    {"id": "risk", "label": "Risk assessment", "default": True,
     "description": "Business, financial, regulatory and governance risks from the data and filings."},
    {"id": "scenario", "label": "Scenario analysis", "default": False,
     "description": "Bull/base/bear illustrations from explicit growth, margin and multiple assumptions."},
]

GROUP_IDS = [g["id"] for g in PARAMETER_GROUPS]

RESEARCH_TYPES = [
    {"id": "company", "label": "Company deep dive", "description": "One listed company analysed in depth."},
    {"id": "sector", "label": "Sector research", "description": "An industry and its leading listed companies."},
    {"id": "comparison", "label": "Competitor comparison", "description": "Two or more named companies side by side."},
    {"id": "portfolio", "label": "Portfolio research", "description": "Review of the user's current holdings."},
]

OUTPUT_FORMATS = [
    {"id": "pdf", "label": "Detailed PDF report", "default": True},
    {"id": "pptx", "label": "PowerPoint presentation", "default": True},
    {"id": "xlsx", "label": "Excel financial analysis", "default": False},
    {"id": "summary", "label": "Executive summary only", "default": False},
]

# Metric definitions: label, unit, formula/method. Used in the methodology appendix.
METRICS: dict[str, dict] = {
    "revenue": {"label": "Revenue", "unit": "INR_CR", "method": "Total revenue (operating revenue where total is unavailable)."},
    "ebitda": {"label": "EBITDA", "unit": "INR_CR", "method": "Earnings before interest, tax, depreciation and amortisation, as reported by the data source."},
    "ebit": {"label": "EBIT", "unit": "INR_CR", "method": "Operating profit (earnings before interest and tax)."},
    "pat": {"label": "Net profit (PAT)", "unit": "INR_CR", "method": "Net income attributable to shareholders."},
    "eps": {"label": "EPS (diluted)", "unit": "INR", "method": "Diluted earnings per share; TTM = sum of last four consecutive quarters."},
    "ebitda_margin": {"label": "EBITDA margin", "unit": "pct", "method": "EBITDA / revenue x 100."},
    "pat_margin": {"label": "Net margin", "unit": "pct", "method": "PAT / revenue x 100."},
    "gross_margin": {"label": "Gross margin", "unit": "pct", "method": "Gross profit / revenue x 100."},
    "roe": {"label": "ROE", "unit": "pct", "method": "PAT / average shareholders' equity (opening and closing) x 100."},
    "roce": {"label": "ROCE", "unit": "pct", "method": "EBIT / average capital employed x 100; capital employed = total assets - current liabilities."},
    "roa": {"label": "ROA", "unit": "pct", "method": "PAT / average total assets x 100."},
    "debt_equity": {"label": "Debt / equity", "unit": "x", "method": "Total debt / shareholders' equity (year end)."},
    "net_debt": {"label": "Net debt", "unit": "INR_CR", "method": "Total debt - cash and short-term investments."},
    "net_debt_ebitda": {"label": "Net debt / EBITDA", "unit": "x", "method": "Net debt / EBITDA."},
    "interest_coverage": {"label": "Interest coverage", "unit": "x", "method": "EBIT / interest expense."},
    "current_ratio": {"label": "Current ratio", "unit": "x", "method": "Current assets / current liabilities."},
    "cfo": {"label": "Operating cash flow", "unit": "INR_CR", "method": "Cash flow from operating activities."},
    "capex": {"label": "Capex", "unit": "INR_CR", "method": "Capital expenditure (shown negative as reported)."},
    "fcf": {"label": "Free cash flow", "unit": "INR_CR", "method": "Operating cash flow + capital expenditure (capex is negative)."},
    "cash_conversion": {"label": "Cash conversion", "unit": "x", "method": "Operating cash flow / PAT."},
    "dividend_payout": {"label": "Dividend payout", "unit": "pct", "method": "Dividends paid / PAT x 100."},
    "total_debt": {"label": "Total debt", "unit": "INR_CR", "method": "Short- and long-term borrowings incl. lease liabilities, as reported."},
    "cash": {"label": "Cash & investments", "unit": "INR_CR", "method": "Cash, equivalents and short-term investments."},
    "total_equity": {"label": "Shareholders' equity", "unit": "INR_CR", "method": "Equity attributable to shareholders."},
    "net_interest_income": {"label": "Net interest income", "unit": "INR_CR", "method": "Interest earned - interest expended (banks)."},
    "pe": {"label": "P/E", "unit": "x", "method": "Last close / EPS (TTM where four consecutive quarters exist, else latest FY)."},
    "pb": {"label": "P/B", "unit": "x", "method": "Market capitalisation / latest shareholders' equity."},
    "ev_ebitda": {"label": "EV / EBITDA", "unit": "x", "method": "(Market cap + debt + minority interest - cash) / EBITDA (TTM where available)."},
    "peg": {"label": "PEG", "unit": "x", "method": "P/E / 3-year EPS CAGR (longest available if shorter)."},
    "dividend_yield": {"label": "Dividend yield", "unit": "pct", "method": "Trailing dividend yield as reported by the data source."},
    "cagr": {"label": "CAGR", "unit": "pct", "method": "(end / start)^(1/years) - 1; not computed when either value is zero or negative."},
    "sma": {"label": "Simple moving average", "unit": "INR", "method": "Mean close of the last 20/50/200 sessions."},
    "rsi14": {"label": "RSI (14)", "unit": "index", "method": "Wilder's RSI over 14 sessions; >= 70 overbought, <= 30 oversold."},
    "macd": {"label": "MACD (12, 26, 9)", "unit": "INR", "method": "EMA12 - EMA26; signal = EMA9 of MACD."},
    "bollinger": {"label": "Bollinger Bands (20, 2)", "unit": "INR", "method": "SMA20 +/- 2 standard deviations."},
    "atr14": {"label": "ATR (14)", "unit": "INR", "method": "Wilder average of true range over 14 sessions."},
    "adx14": {"label": "ADX (14)", "unit": "index", "method": "Wilder's average directional index; >= 25 indicates a strong trend."},
    "vwap20": {"label": "VWAP (20-day rolling)", "unit": "INR", "method": "Sum(typical price x volume) / sum(volume) over 20 sessions (daily bars)."},
    "support_resistance": {"label": "Support / resistance", "unit": "INR", "method": "Clusters (within 1.5%) of swing highs/lows over the last year."},
    "fibonacci": {"label": "Fibonacci retracement", "unit": "INR", "method": "23.6/38.2/50/61.8/78.6% retracements of the 1-year swing."},
    "beta": {"label": "Beta vs Nifty 50", "unit": "x", "method": "Covariance of daily returns with Nifty 50 / variance of Nifty 50 returns, 1 year."},
    "volatility": {"label": "Volatility (1y)", "unit": "pct", "method": "Annualised standard deviation of daily returns."},
    "max_drawdown": {"label": "Max drawdown (1y)", "unit": "pct", "method": "Largest peak-to-trough fall in the last year."},
}


def catalog() -> dict:
    return {"research_types": RESEARCH_TYPES, "parameter_groups": PARAMETER_GROUPS, "output_formats": OUTPUT_FORMATS,
            "history_years": [3, 5, 10]}
