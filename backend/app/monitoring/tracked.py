from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Holding, WatchlistItem


def holding_symbols(db: Session) -> set[str]:
    return {s for (s,) in db.execute(select(Holding.symbol))}


def watchlist_symbols(db: Session) -> set[str]:
    return {s for (s,) in db.execute(select(WatchlistItem.symbol))}


def tracked_symbols(db: Session) -> list[str]:
    return sorted(holding_symbols(db) | watchlist_symbols(db))


def scope_symbols(db: Session, scope: str) -> set[str]:
    if scope == "holdings":
        return holding_symbols(db)
    if scope == "watchlist":
        return watchlist_symbols(db)
    return holding_symbols(db) | watchlist_symbols(db)
