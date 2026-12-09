"""First-run setup: symbol master, sector lists and default alert rules. Safe to run on every start."""
from __future__ import annotations

import logging

from sqlalchemy import func, select

from app.db.models import AlertRule, Company, Sector
from app.db.session import session_scope
from app.providers import symbols

log = logging.getLogger("bootstrap")

DEFAULT_RULES = [
    {"name": "Critical news on any tracked company", "kind": "news_severity",
     "params": {"min_severity": "critical"}, "scope": "all"},
    {"name": "Important news on a holding", "kind": "news_severity",
     "params": {"min_severity": "important"}, "scope": "holdings"},
    {"name": "Promoter holding changed", "kind": "shareholding_change",
     "params": {"min_change_pct_points": 0.5}, "scope": "all"},
    {"name": "Price crossed below 200-day average", "kind": "signal",
     "params": {"kinds": ["death_cross_200", "below_sma200"]}, "scope": "all"},
    {"name": "RSI extreme", "kind": "signal", "params": {"kinds": ["rsi_overbought", "rsi_oversold"]},
     "scope": "holdings"},
    {"name": "Unusual price or volume move", "kind": "signal",
     "params": {"kinds": ["big_move", "volume_spike", "gap"]}, "scope": "all"},
    {"name": "Results / board meeting within 3 days", "kind": "event_upcoming",
     "params": {"days": 3, "event_types": ["board_meeting", "corporate_action"]}, "scope": "all"},
]


def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    with session_scope() as db:
        if db.scalar(select(func.count()).select_from(Company)) == 0:
            try:
                n = symbols.refresh_companies(db)
                log.info("loaded %d NSE symbols", n)
            except Exception as e:  # network down: app still starts; retry from Settings
                log.warning("symbol master not loaded: %s", e)
        if db.scalar(select(func.count()).select_from(Sector)) == 0:
            try:
                log.info("sectors: %s", symbols.refresh_sectors(db))
            except Exception as e:
                log.warning("sectors not loaded: %s", e)
        if db.scalar(select(func.count()).select_from(AlertRule)) == 0:
            for r in DEFAULT_RULES:
                db.add(AlertRule(**r))
            log.info("created %d default alert rules", len(DEFAULT_RULES))


if __name__ == "__main__":
    run()
