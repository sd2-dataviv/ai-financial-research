"""Prices, company info and financial statements from Yahoo Finance (via yfinance).

Statements are normalised into canonical metric names and INR crore so every downstream
calculation uses one vocabulary regardless of source (yfinance or a Screener upload).
"""
from __future__ import annotations

import logging
import math
import os
import tempfile
from datetime import date, datetime, timedelta, timezone

import pandas as pd
import yfinance as yf
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import FundamentalPoint, PriceBar
from app.providers import cache

log = logging.getLogger(__name__)

# yfinance keeps a SQLite timezone cache; one file per process avoids "database is locked" when the API, the workers
# and yfinance's own download threads hit it at the same time.
try:
    yf.set_tz_cache_location(os.path.join(tempfile.gettempdir(), f"yf-cache-{os.getpid()}"))
except Exception:  # pragma: no cover - older/newer yfinance without this hook
    pass

CRORE = 1e7
SOURCE = "yfinance"


def yahoo_ticker(symbol: str) -> str:
    if symbol.startswith("^") or "." in symbol:
        return symbol
    return f"{symbol}.NS"


def source_url(symbol: str) -> str:
    return f"https://finance.yahoo.com/quote/{yahoo_ticker(symbol)}"


# canonical metric -> (statement, candidate yfinance row labels, unit)
STATEMENT_MAP: dict[str, tuple[str, list[str], str]] = {
    "revenue": ("income", ["Total Revenue", "Operating Revenue"], "INR_CR"),
    "cost_of_revenue": ("income", ["Cost Of Revenue", "Reconciled Cost Of Revenue"], "INR_CR"),
    "gross_profit": ("income", ["Gross Profit"], "INR_CR"),
    "ebitda": ("income", ["EBITDA", "Normalized EBITDA"], "INR_CR"),
    "ebit": ("income", ["EBIT", "Operating Income"], "INR_CR"),
    "depreciation": ("income", ["Reconciled Depreciation", "Depreciation And Amortization In Income Statement"], "INR_CR"),
    "interest_expense": ("income", ["Interest Expense", "Interest Expense Non Operating"], "INR_CR"),
    "pbt": ("income", ["Pretax Income"], "INR_CR"),
    "tax": ("income", ["Tax Provision"], "INR_CR"),
    "pat": ("income", ["Net Income Common Stockholders", "Net Income", "Net Income From Continuing Operation Net Minority Interest"], "INR_CR"),
    "eps": ("income", ["Diluted EPS", "Basic EPS"], "INR"),
    "net_interest_income": ("income", ["Net Interest Income"], "INR_CR"),
    "total_assets": ("balance", ["Total Assets"], "INR_CR"),
    "total_equity": ("balance", ["Stockholders Equity", "Common Stock Equity"], "INR_CR"),
    "minority_interest": ("balance", ["Minority Interest"], "INR_CR"),
    "total_debt": ("balance", ["Total Debt"], "INR_CR"),
    "net_debt": ("balance", ["Net Debt"], "INR_CR"),
    "cash": ("balance", ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"], "INR_CR"),
    "current_assets": ("balance", ["Current Assets"], "INR_CR"),
    "current_liabilities": ("balance", ["Current Liabilities"], "INR_CR"),
    "inventory": ("balance", ["Inventory"], "INR_CR"),
    "receivables": ("balance", ["Accounts Receivable", "Receivables"], "INR_CR"),
    "shares_outstanding": ("balance", ["Ordinary Shares Number", "Share Issued"], "count"),
    "cfo": ("cashflow", ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"], "INR_CR"),
    "capex": ("cashflow", ["Capital Expenditure"], "INR_CR"),
    "fcf": ("cashflow", ["Free Cash Flow"], "INR_CR"),
    "dividends_paid": ("cashflow", ["Cash Dividends Paid"], "INR_CR"),
}


def _num(v) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def normalize_statements(frames: dict[str, pd.DataFrame], fx=None, period_days: int = 365) -> dict[str, dict[str, float]]:
    """frames: {'income': df, 'balance': df, 'cashflow': df} (yfinance layout: rows=items, cols=period ends).

    Returns {metric: {'YYYY-MM-DD': value}} with amounts in INR crore. `fx(statement, period_end, days)` converts
    statements reported in another currency (some Indian companies, e.g. Infosys, report to Yahoo in USD).
    """
    out: dict[str, dict[str, float]] = {}
    for metric, (stmt, labels, unit) in STATEMENT_MAP.items():
        df = frames.get(stmt)
        if df is None or df.empty:
            continue
        series: dict[str, float] = {}
        for label in labels:
            if label not in df.index:
                continue
            for col, v in df.loc[label].items():
                key = pd.Timestamp(col).date().isoformat()
                val = _num(v)
                if key in series or val is None:
                    continue
                if fx is not None and unit != "count":
                    val = val * fx(stmt, key, period_days)
                series[key] = round(val / CRORE, 4) if unit == "INR_CR" else val
        if series:
            out[metric] = dict(sorted(series.items()))
    return out


def fx_converter(currency: str):
    """Rates to INR: period-average for income/cash-flow items, period-end for balance-sheet items."""
    hist = yf.Ticker(f"{currency}INR=X").history(period="max", auto_adjust=False)["Close"].dropna()
    if hist.empty:
        raise ValueError(f"no FX history for {currency}INR")
    idx = pd.to_datetime(hist.index)
    hist.index = idx.tz_localize(None) if idx.tz is not None else idx

    def fx(stmt: str, period_end: str, days: int) -> float:
        end = pd.Timestamp(period_end)
        if stmt == "balance":
            s = hist[hist.index <= end]
            return float(s.iloc[-1]) if len(s) else float(hist.iloc[0])
        s = hist[(hist.index > end - pd.Timedelta(days=days)) & (hist.index <= end)]
        return float(s.mean()) if len(s) else float(hist[hist.index <= end].iloc[-1])

    return fx


@cache.cached("yf:statements:v2", cache.TTL_FUNDAMENTALS)
def fetch_statements(symbol: str) -> dict:
    t = yf.Ticker(yahoo_ticker(symbol))
    currency = (fetch_info(symbol).get("financialCurrency") or "INR").upper()
    fx, note = None, None
    if currency != "INR":
        fx = fx_converter(currency)
        note = (f"Reported to the data source in {currency}; converted to INR at the average {currency}/INR rate of "
                f"each period (income and cash flow) and the period-end rate (balance sheet).")
    annual = normalize_statements({"income": t.income_stmt, "balance": t.balance_sheet, "cashflow": t.cashflow}, fx, 365)
    quarterly = normalize_statements({
        "income": t.quarterly_income_stmt, "balance": t.quarterly_balance_sheet, "cashflow": t.quarterly_cashflow,
    }, fx, 91)
    return {"annual": annual, "quarterly": quarterly, "fetched_at": datetime.now(timezone.utc).isoformat(),
            "source": SOURCE, "source_url": source_url(symbol) + "/financials", "reported_currency": currency,
            "currency_note": note}


INFO_FIELDS = [
    "longName", "shortName", "sector", "industry", "website", "longBusinessSummary", "fullTimeEmployees",
    "marketCap", "enterpriseValue", "currentPrice", "previousClose", "fiftyTwoWeekHigh", "fiftyTwoWeekLow",
    "trailingPE", "forwardPE", "priceToBook", "enterpriseToEbitda", "enterpriseToRevenue", "pegRatio",
    "trailingPegRatio", "dividendYield", "payoutRatio", "beta", "bookValue", "trailingEps",
    "returnOnEquity", "returnOnAssets", "profitMargins", "operatingMargins", "debtToEquity", "currentRatio",
    "heldPercentInsiders", "heldPercentInstitutions", "sharesOutstanding", "currency", "financialCurrency",
    "companyOfficers", "averageVolume", "recommendationKey",
]


@cache.cached("yf:info", cache.TTL_INFO)
def fetch_info(symbol: str) -> dict:
    info = yf.Ticker(yahoo_ticker(symbol)).info or {}
    out = {k: info.get(k) for k in INFO_FIELDS if info.get(k) is not None}
    if "companyOfficers" in out:
        out["companyOfficers"] = [
            {k: o.get(k) for k in ("name", "title", "age", "yearBorn")} for o in out["companyOfficers"][:10]
        ]
    out["fetched_at"] = datetime.now(timezone.utc).isoformat()
    out["source_url"] = source_url(symbol)
    return out


def _history_frame(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = df.rename(columns=str.lower)[["open", "high", "low", "close", "volume"]]
    idx = pd.to_datetime(df.index)
    df.index = idx.tz_localize(None) if idx.tz is not None else idx
    df.index.name = "date"
    return df.dropna(subset=["close"])


@cache.cached("yf:history", cache.TTL_PRICES)
def _fetch_history_records(symbol: str, years: int) -> list[dict]:
    period = f"{max(1, years)}y" if years <= 10 else "max"
    df = _history_frame(yf.Ticker(yahoo_ticker(symbol)).history(period=period, auto_adjust=True))
    return [{"date": d.date().isoformat(), **{k: _num(v) for k, v in row.items()}} for d, row in df.iterrows()]


def get_history(symbol: str, years: int = 5, force: bool = False) -> pd.DataFrame:
    """Daily OHLCV, adjusted for splits and dividends. Index: naive dates."""
    recs = _fetch_history_records(symbol, years, force=force)
    if not recs:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df = pd.DataFrame(recs)
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date").sort_index()


def get_quotes(symbols: list[str]) -> dict[str, dict]:
    """Latest close, previous close and change for many symbols in one request (end-of-day / delayed)."""
    if not symbols:
        return {}
    tickers = [yahoo_ticker(s) for s in symbols]
    raw = yf.download(tickers, period="10d", interval="1d", progress=False, auto_adjust=True, group_by="ticker",
                      threads=True)
    out: dict[str, dict] = {}
    for sym, tk in zip(symbols, tickers):
        try:
            df = raw[tk] if isinstance(raw.columns, pd.MultiIndex) else raw
            df = df.dropna(subset=["Close"])
            if len(df) == 0:
                continue
            last, prev = df.iloc[-1], (df.iloc[-2] if len(df) > 1 else df.iloc[-1])
            close, pclose = _num(last["Close"]), _num(prev["Close"])
            out[sym] = {
                "date": pd.Timestamp(df.index[-1]).date().isoformat(),
                "close": close,
                "prev_close": pclose,
                "change": (close - pclose) if close and pclose else None,
                "change_pct": ((close / pclose - 1) * 100) if close and pclose else None,
                "volume": _num(last.get("Volume")),
            }
        except Exception as e:  # one bad ticker must not break the batch
            log.warning("quote %s: %s", sym, e)
    missing = [s for s in symbols if s not in out]
    if missing and len(symbols) > 1:  # batch downloads drop tickers on transient errors; retry those one by one
        for sym in missing:
            out.update(get_quotes([sym]))
    return out


def get_intraday(symbols: list[str], interval: str = "15m") -> dict[str, pd.DataFrame]:
    if not symbols:
        return {}
    tickers = [yahoo_ticker(s) for s in symbols]
    raw = yf.download(tickers, period="1d", interval=interval, progress=False, auto_adjust=True,
                      group_by="ticker", threads=True)
    out = {}
    for sym, tk in zip(symbols, tickers):
        try:
            df = raw[tk] if isinstance(raw.columns, pd.MultiIndex) else raw
            out[sym] = _history_frame(df)
        except Exception:
            continue
    return out


# --------------------------------------------------------------------------- persistence
def store_history(db: Session, symbol: str, df: pd.DataFrame) -> int:
    if df.empty:
        return 0
    rows = [
        {"symbol": symbol, "date": d.date(), "open": _num(r["open"]), "high": _num(r["high"]),
         "low": _num(r["low"]), "close": _num(r["close"]),
         "volume": int(r["volume"]) if _num(r["volume"]) is not None else None, "source": SOURCE}
        for d, r in df.iterrows()
    ]
    for i in range(0, len(rows), 1000):
        stmt = pg_insert(PriceBar).values(rows[i : i + 1000])
        stmt = stmt.on_conflict_do_update(
            index_elements=["symbol", "date"],
            set_={c: stmt.excluded[c] for c in ("open", "high", "low", "close", "volume", "source")},
        )
        db.execute(stmt)
    db.commit()
    return len(rows)


def store_statements(db: Session, symbol: str, statements: dict) -> int:
    rows = []
    for period_type in ("annual", "quarterly"):
        for metric, series in statements.get(period_type, {}).items():
            stmt_name, _, unit = STATEMENT_MAP.get(metric, ("other", [], "INR_CR"))
            for period_end, value in series.items():
                rows.append({
                    "symbol": symbol, "statement": stmt_name, "period_type": period_type,
                    "period_end": date.fromisoformat(period_end), "metric": metric, "value": value,
                    "unit": unit, "currency": "INR", "source": statements.get("source", SOURCE),
                    "source_url": statements.get("source_url"),
                })
    if not rows:
        return 0
    stmt = pg_insert(FundamentalPoint).values(rows)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_fundamental_point",
        set_={"value": stmt.excluded.value, "fetched_at": datetime.now(timezone.utc)},
    )
    db.execute(stmt)
    db.commit()
    return len(rows)


def last_trading_day_on_or_before(d: date) -> date:
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d
