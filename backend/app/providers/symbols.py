"""Symbol master (NSE EQUITY_L.csv) and sector lists (Nifty sector index constituents)."""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Company, Sector, SectorMember
from app.providers.http import FetchError, fetch_text
from app.providers.names import default_aliases

log = logging.getLogger(__name__)

EQUITY_LIST_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
NIFTY_CSV = "https://niftyindices.com/IndexConstituent/ind_{}list.csv"

# slug, display name, niftyindices csv name, Yahoo ticker of the index
NIFTY_SECTORS: list[tuple[str, str, str, str]] = [
    ("banking", "Banking", "niftybank", "^NSEBANK"),
    ("psu-banks", "PSU Banks", "niftypsubank", "^CNXPSUBANK"),
    ("financial-services", "Financial Services", "niftyfinance", "NIFTY_FIN_SERVICE.NS"),
    ("it", "Information Technology", "niftyit", "^CNXIT"),
    ("auto", "Automobile", "niftyauto", "^CNXAUTO"),
    ("pharma", "Pharmaceuticals", "niftypharma", "^CNXPHARMA"),
    ("healthcare", "Healthcare", "niftyhealthcare", "NIFTY_HEALTHCARE.NS"),
    ("fmcg", "FMCG", "niftyfmcg", "^CNXFMCG"),
    ("energy", "Energy", "niftyenergy", "^CNXENERGY"),
    ("oil-gas", "Oil & Gas", "niftyoilgas", "NIFTY_OIL_AND_GAS.NS"),
    ("infrastructure", "Infrastructure", "niftyinfra", "^CNXINFRA"),
    ("metals", "Metals & Mining", "niftymetal", "^CNXMETAL"),
    ("realty", "Real Estate", "niftyrealty", "^CNXREALTY"),
    ("media", "Media", "niftymedia", "^CNXMEDIA"),
    ("consumer-durables", "Consumer Durables", "niftyconsumerdurables", "NIFTY_CONSR_DURBL.NS"),
    ("pse", "Public Sector Enterprises", "niftypse", "^CNXPSE"),
    ("cpse", "Central PSEs", "niftycpse", "NIFTY_CPSE.NS"),
]

# Sectors without a published Nifty constituent file. Editable in the UI.
CUSTOM_SECTORS: dict[str, dict] = {
    "defence": {
        "name": "Defence",
        "index_ticker": "^CRSLDX",  # benchmark: Nifty 500
        "symbols": ["HAL", "BEL", "BDL", "MAZDOCK", "COCHINSHIP", "GRSE", "BEML", "DATAPATTNS",
                    "SOLARINDS", "PARAS", "ASTRAMICRO", "MIDHANI", "ZENTEC"],
        "description": "Custom list of listed defence manufacturers and suppliers (edit as needed).",
    },
}

BENCHMARK = "^NSEI"  # Nifty 50
BROAD_MARKET = "^CRSLDX"  # Nifty 500


def _parse_date(s: str):
    try:
        return datetime.strptime(s.strip(), "%d-%b-%Y").date()
    except Exception:
        return None


def refresh_companies(db: Session) -> int:
    text = fetch_text(EQUITY_LIST_URL)
    rows = list(csv.DictReader(io.StringIO(text)))
    existing = {c.symbol: c for c in db.scalars(select(Company))}
    for r in rows:
        r = {k.strip(): (v or "").strip() for k, v in r.items()}
        sym, name = r["SYMBOL"], r["NAME OF COMPANY"]
        c = existing.get(sym)
        if c is None:
            c = Company(symbol=sym, name=name, aliases=default_aliases(sym, name))
            db.add(c)
        c.name = name
        c.isin = r.get("ISIN NUMBER")
        c.series = r.get("SERIES")
        c.listing_date = _parse_date(r.get("DATE OF LISTING", ""))
        if not c.aliases:
            c.aliases = default_aliases(sym, name)
    db.commit()
    return len(rows)


def _nifty_rows(csv_name: str) -> list[dict]:
    text = fetch_text(NIFTY_CSV.format(csv_name))
    if not text.lstrip().startswith("Company Name"):
        raise FetchError(f"{csv_name}: unexpected content")
    return [{k.strip(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]


def refresh_sectors(db: Session) -> dict[str, int]:
    counts: dict[str, int] = {}
    # Broad sector ("Industry" column) for the Nifty 500 universe.
    try:
        n500 = _nifty_rows("nifty500")
        companies = {c.symbol: c for c in db.scalars(select(Company))}
        for r in n500:
            c = companies.get(r["Symbol"])
            if c:
                c.sector = r["Industry"]
                c.in_nifty500 = True
        db.commit()
        counts["nifty500"] = len(n500)
    except FetchError as e:
        log.warning("nifty500 list: %s", e)

    for slug, name, csv_name, ticker in NIFTY_SECTORS:
        try:
            rows = _nifty_rows(csv_name)
        except FetchError as e:
            log.warning("sector %s: %s", slug, e)
            continue
        sector = db.get(Sector, slug) or Sector(slug=slug, name=name, source="nifty")
        sector.name, sector.index_ticker = name, ticker
        db.add(sector)
        db.flush()
        db.query(SectorMember).filter(SectorMember.sector_slug == slug).delete()
        for r in rows:
            db.add(SectorMember(sector_slug=slug, symbol=r["Symbol"]))
        counts[slug] = len(rows)
    db.commit()

    known = {s for (s,) in db.execute(select(Company.symbol))}
    for slug, cfg in CUSTOM_SECTORS.items():
        if db.get(Sector, slug):
            continue  # never overwrite the user's edits
        db.add(Sector(slug=slug, name=cfg["name"], index_ticker=cfg["index_ticker"], source="custom",
                      description=cfg["description"]))
        db.flush()
        for sym in cfg["symbols"]:
            if sym in known:
                db.add(SectorMember(sector_slug=slug, symbol=sym))
        counts[slug] = len(cfg["symbols"])
    db.commit()
    return counts


def sector_members(db: Session, slug: str) -> list[str]:
    return [m for (m,) in db.execute(select(SectorMember.symbol).where(SectorMember.sector_slug == slug))]


def sector_of(db: Session, symbol: str) -> Sector | None:
    """Most specific Nifty sector index the company belongs to (first match in NIFTY_SECTORS order)."""
    slugs = {s for (s,) in db.execute(select(SectorMember.sector_slug).where(SectorMember.symbol == symbol))}
    for slug, *_ in NIFTY_SECTORS:
        if slug in slugs:
            return db.get(Sector, slug)
    for slug in slugs:
        return db.get(Sector, slug)
    return None
