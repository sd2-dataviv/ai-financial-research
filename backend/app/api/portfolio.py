from __future__ import annotations

import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics.portfolio import valuate
from app.db.models import Company, Holding, WatchlistItem
from app.db.session import get_db
from app.providers import market
from app.services.company_search import resolve_company

router = APIRouter(tags=["portfolio"])


class HoldingIn(BaseModel):
    symbol: str
    quantity: float = Field(gt=0)
    avg_price: float = Field(gt=0)
    buy_date: date | None = None
    notes: str | None = None


def _sym(db: Session, s: str) -> str:
    s = s.strip().upper().replace(".NS", "").replace(".BO", "")
    if s.endswith("-EQ") or s.endswith("-BE"):
        s = s[:-3]
    if db.get(Company, s):
        return s
    hit = resolve_company(db, s, min_score=90)
    if not hit:
        raise HTTPException(400, f"Unknown NSE symbol or company: {s}")
    return hit["symbol"]


def _h(h: Holding) -> dict:
    return {"id": h.id, "symbol": h.symbol, "quantity": h.quantity, "avg_price": h.avg_price, "buy_date": h.buy_date,
            "notes": h.notes}


@router.get("/portfolio")
def portfolio(db: Session = Depends(get_db)):
    hs = db.scalars(select(Holding).order_by(Holding.symbol)).all()
    syms = sorted({h.symbol for h in hs})
    quotes = market.get_quotes(syms) if syms else {}
    comps = {c.symbol: c for c in db.scalars(select(Company).where(Company.symbol.in_(syms)))}
    val = valuate([_h(h) for h in hs], quotes, {s: comps[s].sector if s in comps else None for s in syms})
    for p in val["positions"]:
        p["name"] = comps[p["symbol"]].name if p["symbol"] in comps else p["symbol"]
    return val


@router.post("/portfolio/holdings")
def add_holding(body: HoldingIn, db: Session = Depends(get_db)):
    h = Holding(symbol=_sym(db, body.symbol), quantity=body.quantity, avg_price=body.avg_price, buy_date=body.buy_date,
                notes=body.notes)
    db.add(h)
    db.commit()
    return _h(h)


@router.put("/portfolio/holdings/{hid}")
def update_holding(hid: int, body: HoldingIn, db: Session = Depends(get_db)):
    h = db.get(Holding, hid)
    if not h:
        raise HTTPException(404)
    h.symbol, h.quantity, h.avg_price, h.buy_date, h.notes = _sym(db, body.symbol), body.quantity, body.avg_price, body.buy_date, body.notes
    db.commit()
    return _h(h)


@router.delete("/portfolio/holdings/{hid}")
def delete_holding(hid: int, db: Session = Depends(get_db)):
    h = db.get(Holding, hid)
    if h:
        db.delete(h)
        db.commit()
    return {"ok": True}


SYMBOL_COLS = ("symbol", "instrument", "tradingsymbol", "trading symbol", "stock", "scrip", "stock symbol", "company")
QTY_COLS = ("quantity", "qty", "qty.", "quantity available", "shares", "units", "net qty")
AVG_COLS = ("avg_price", "avg price", "avg. cost", "avg cost", "average price", "average cost", "buy price",
            "cost price", "avg. price", "buy avg")


def parse_holdings_csv(text: str) -> list[dict]:
    """Zerodha (Kite/Console), most broker exports and a generic symbol,quantity,avg_price file."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    # some exports have title rows before the header
    start = next((i for i, ln in enumerate(lines) if any(c in ln.lower() for c in ("symbol", "instrument", "scrip"))), 0)
    reader = csv.DictReader(io.StringIO("\n".join(lines[start:])))
    norm = {f: f.strip().lower().replace('"', "") for f in reader.fieldnames or []}

    def col(options):
        return next((f for f, n in norm.items() if n in options), None)

    cs, cq, ca = col(SYMBOL_COLS), col(QTY_COLS), col(AVG_COLS)
    if not (cs and cq and ca):
        raise HTTPException(400, f"Could not find symbol, quantity and average price columns in: {list(norm.values())}")
    out = []
    for r in reader:
        try:
            q = float(str(r[cq]).replace(",", ""))
            a = float(str(r[ca]).replace(",", "").replace("₹", ""))
        except (TypeError, ValueError):
            continue
        if r.get(cs) and q > 0 and a > 0:
            out.append({"symbol": r[cs].strip(), "quantity": q, "avg_price": a})
    return out


@router.post("/portfolio/import")
async def import_holdings(file: UploadFile = File(...), mode: str = "merge", db: Session = Depends(get_db)):
    text = (await file.read()).decode("utf-8-sig", errors="replace")
    rows = parse_holdings_csv(text)
    imported, errors = [], []
    if mode == "replace":
        db.query(Holding).delete()
    for r in rows:
        try:
            sym = _sym(db, r["symbol"])
        except HTTPException as e:
            errors.append(e.detail)
            continue
        existing = db.scalar(select(Holding).where(Holding.symbol == sym)) if mode == "merge" else None
        if existing:
            existing.quantity, existing.avg_price = r["quantity"], r["avg_price"]
        else:
            db.add(Holding(symbol=sym, quantity=r["quantity"], avg_price=r["avg_price"]))
        imported.append(sym)
    db.commit()
    return {"imported": imported, "errors": errors}


# --------------------------------------------------------------------------- watchlist
class WatchIn(BaseModel):
    symbol: str
    notes: str | None = None


@router.get("/watchlist")
def watchlist(db: Session = Depends(get_db)):
    items = db.scalars(select(WatchlistItem).order_by(WatchlistItem.symbol)).all()
    syms = [i.symbol for i in items]
    quotes = market.get_quotes(syms) if syms else {}
    names = {c.symbol: (c.name, c.sector) for c in db.scalars(select(Company).where(Company.symbol.in_(syms)))}
    return [{"symbol": i.symbol, "name": names.get(i.symbol, (i.symbol, None))[0],
             "sector": names.get(i.symbol, (None, None))[1], "notes": i.notes, "added_at": i.added_at,
             **quotes.get(i.symbol, {})} for i in items]


@router.post("/watchlist")
def add_watch(body: WatchIn, db: Session = Depends(get_db)):
    sym = _sym(db, body.symbol)
    item = db.get(WatchlistItem, sym) or WatchlistItem(symbol=sym)
    item.notes = body.notes
    db.add(item)
    db.commit()
    return {"symbol": sym}


@router.delete("/watchlist/{symbol}")
def remove_watch(symbol: str, db: Session = Depends(get_db)):
    item = db.get(WatchlistItem, symbol.upper())
    if item:
        db.delete(item)
        db.commit()
    return {"ok": True}
