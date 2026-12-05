from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_rule_event import MotorRuleEvent

router = APIRouter(prefix="/motor/events", tags=["Motor"])


@router.get("")
def rule_events(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    severity: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = db.query(MotorRuleEvent).filter(
        MotorRuleEvent.motor_id == motor_id,
        MotorRuleEvent.source == source,
    )
    if severity:
        query = query.filter(MotorRuleEvent.level == severity)
    return query.order_by(MotorRuleEvent.ts.desc()).limit(limit).all()
