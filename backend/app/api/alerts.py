from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.db.models import Alert, AlertRule
from app.db.session import get_db

router = APIRouter(prefix="/alerts", tags=["alerts"])

RULE_KINDS = {
    "news_severity": {"label": "News at or above a severity", "params": {"min_severity": ["critical", "important", "informational"]}},
    "signal": {"label": "Price / technical signal", "params": {"kinds": [
        "big_move", "volume_spike", "gap", "below_sma200", "above_sma200", "golden_cross_200", "death_cross_200",
        "rsi_overbought", "rsi_oversold", "macd_cross", "high_52w", "low_52w"]}},
    "event_upcoming": {"label": "Upcoming board meeting / corporate action", "params": {"days": "number",
                                                                                        "event_types": ["board_meeting", "corporate_action"]}},
    "shareholding_change": {"label": "Promoter holding change", "params": {"min_change_pct_points": "number"}},
}


def alert_dict(a: Alert) -> dict:
    return {"id": a.id, "symbol": a.symbol, "severity": a.severity, "title": a.title, "message": a.message,
            "links": a.links, "ref": a.ref, "is_read": a.is_read, "created_at": a.created_at, "rule_id": a.rule_id}


@router.get("")
def list_alerts(days: int = 7, unread_only: bool = False, severity: str | None = None, limit: int = 300,
                db: Session = Depends(get_db)):
    since = datetime.now(timezone.utc) - timedelta(days=days)
    stmt = select(Alert).where(Alert.created_at >= since)
    if unread_only:
        stmt = stmt.where(Alert.is_read.is_(False))
    if severity:
        stmt = stmt.where(Alert.severity.in_(severity.split(",")))
    return [alert_dict(a) for a in db.scalars(stmt.order_by(Alert.created_at.desc()).limit(limit))]


@router.post("/{aid}/read")
def mark_read(aid: int, db: Session = Depends(get_db)):
    db.execute(update(Alert).where(Alert.id == aid).values(is_read=True))
    db.commit()
    return {"ok": True}


@router.post("/read-all")
def mark_all_read(db: Session = Depends(get_db)):
    db.execute(update(Alert).where(Alert.is_read.is_(False)).values(is_read=True))
    db.commit()
    return {"ok": True}


# --------------------------------------------------------------------------- rules
class RuleIn(BaseModel):
    name: str
    kind: str
    params: dict = {}
    scope: str = "all"
    enabled: bool = True


def rule_dict(r: AlertRule) -> dict:
    return {"id": r.id, "name": r.name, "kind": r.kind, "params": r.params, "scope": r.scope, "enabled": r.enabled}


@router.get("/rules/kinds")
def rule_kinds():
    return RULE_KINDS


@router.get("/rules/all")
def list_rules(db: Session = Depends(get_db)):
    return [rule_dict(r) for r in db.scalars(select(AlertRule).order_by(AlertRule.id))]


@router.post("/rules")
def create_rule(body: RuleIn, db: Session = Depends(get_db)):
    if body.kind not in RULE_KINDS or body.scope not in ("all", "holdings", "watchlist"):
        raise HTTPException(400, "invalid rule kind or scope")
    r = AlertRule(**body.model_dump())
    db.add(r)
    db.commit()
    return rule_dict(r)


@router.put("/rules/{rid}")
def update_rule(rid: int, body: RuleIn, db: Session = Depends(get_db)):
    r = db.get(AlertRule, rid)
    if not r:
        raise HTTPException(404)
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    db.commit()
    return rule_dict(r)


@router.delete("/rules/{rid}")
def delete_rule(rid: int, db: Session = Depends(get_db)):
    r = db.get(AlertRule, rid)
    if r:
        db.delete(r)
        db.commit()
    return {"ok": True}
