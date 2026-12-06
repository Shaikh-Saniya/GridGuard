from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.motor.database import get_motor_db
from app.motor.models.motor_rule_event import MotorRuleEvent

router = APIRouter(prefix="/motor/events", tags=["Motor"])


@router.get("")
def rule_events(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    rule_id: str | None = None,
    severity: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_motor_db),
):
    query = db.query(MotorRuleEvent).filter(
        MotorRuleEvent.motor_id == motor_id,
        MotorRuleEvent.source == source,
    )
    if rule_id:
        query = query.filter(MotorRuleEvent.rule_id == rule_id)
    if severity:
        query = query.filter(MotorRuleEvent.level == severity)
    return query.order_by(MotorRuleEvent.ts.desc()).limit(limit).all()
