from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_rule_event import MotorRuleEvent

router = APIRouter(prefix="/motor/rules/status", tags=["Motor"])


@router.get("")
def latest_rule_status(motor_id: str = "motor-A", source: str = "LIVE", db: Session = Depends(get_db)):
    latest = []
    for rule_id in ("R1", "R2", "R3", "R4", "R5", "R6", "R7"):
        item = (
            db.query(MotorRuleEvent)
            .filter(
                MotorRuleEvent.motor_id == motor_id,
                MotorRuleEvent.source == source,
                MotorRuleEvent.rule_id == rule_id,
            )
            .order_by(MotorRuleEvent.ts.desc())
            .first()
        )
        if item:
            latest.append(item)
    return latest
