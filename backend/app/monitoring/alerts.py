"""Turn classified news, signals, upcoming events and shareholding changes into alerts, per the user's rules."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.db.models import Alert, AlertRule, CorporateEvent, NewsCluster, NewsItem, Shareholding, Signal
from app.monitoring.tracked import scope_symbols
from app.db.session import inserted

SEV_RANK = {"critical": 3, "important": 2, "informational": 1}


def _add(db: Session, key: str, rule: AlertRule, symbol: str | None, severity: str, title: str, message: str | None,
         links: list[dict], ref: dict) -> int:
    stmt = pg_insert(Alert).values(dedupe_key=key[:128], rule_id=rule.id, symbol=symbol, severity=severity,
                                   title=title[:1000], message=message, links=links, ref=ref
                                   ).on_conflict_do_nothing(constraint="uq_alert_dedupe")
    return inserted(db, stmt)


def evaluate(db: Session, lookback_days: int = 2) -> int:
    since = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    created = 0
    for rule in db.scalars(select(AlertRule).where(AlertRule.enabled)):
        scope = scope_symbols(db, rule.scope)
        if not scope:
            continue
        p = rule.params or {}
        if rule.kind == "news_severity":
            min_rank = SEV_RANK.get(p.get("min_severity", "critical"), 3)
            for cl in db.scalars(select(NewsCluster).where(NewsCluster.classified_at >= since)):
                if SEV_RANK.get(cl.severity or "", 0) < min_rank:
                    continue
                for sym in set(cl.symbols or []) & scope:
                    items = db.scalars(select(NewsItem).where(NewsItem.cluster_id == cl.id).limit(3)).all()
                    links = [{"title": i.title, "url": i.url, "publisher": i.publisher} for i in items]
                    created += _add(db, f"news:{rule.id}:{cl.id}:{sym}", rule, sym, cl.severity,
                                    f"{sym}: {cl.summary or cl.title}",
                                    (f"Why it matters: {cl.why_it_matters} " if cl.why_it_matters else "") +
                                    f"Status: {cl.verification or 'reported'}.", links, {"cluster_id": cl.id})
        elif rule.kind == "signal":
            kinds = set(p.get("kinds", []))
            for s in db.scalars(select(Signal).where(Signal.created_at >= since, Signal.symbol.in_(scope))):
                if kinds and s.kind not in kinds:
                    continue
                created += _add(db, f"signal:{rule.id}:{s.id}", rule, s.symbol, s.severity, f"{s.symbol}: {s.message}",
                                None, [], {"signal_id": s.id})
        elif rule.kind == "event_upcoming":
            days = int(p.get("days", 3))
            types = p.get("event_types") or ["board_meeting", "corporate_action"]
            today = date.today()
            evs = db.scalars(select(CorporateEvent).where(CorporateEvent.symbol.in_(scope), CorporateEvent.event_type.in_(types),
                                                          CorporateEvent.event_date >= today,
                                                          CorporateEvent.event_date <= today + timedelta(days=days)))
            for e in evs:
                created += _add(db, f"event:{rule.id}:{e.id}", rule, e.symbol, "informational",
                                f"{e.symbol}: {e.event_type.replace('_', ' ')} on {e.event_date:%d %b %Y}",
                                e.title, [{"title": "NSE filing", "url": e.url}] if e.url else [], {"event_id": e.id})
        elif rule.kind == "shareholding_change":
            th = float(p.get("min_change_pct_points", 0.5))
            for sym in scope:
                rows = db.scalars(select(Shareholding).where(Shareholding.symbol == sym)
                                  .order_by(Shareholding.as_of.desc()).limit(2)).all()
                if len(rows) == 2 and rows[0].promoter_pct is not None and rows[1].promoter_pct is not None:
                    d = rows[0].promoter_pct - rows[1].promoter_pct
                    if abs(d) >= th:
                        created += _add(db, f"sh:{rule.id}:{sym}:{rows[0].as_of}", rule, sym,
                                        "important" if d < 0 else "informational",
                                        f"{sym}: promoter holding {'fell' if d < 0 else 'rose'} {abs(d):.2f} points to "
                                        f"{rows[0].promoter_pct:.2f}% (as of {rows[0].as_of:%d %b %Y})",
                                        None, [], {"shareholding_as_of": rows[0].as_of.isoformat()})
    db.commit()
    return created
