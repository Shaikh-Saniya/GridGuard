from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_alert import MotorAlert
from app.modules.motor.models.motor_health_history import MotorHealthHistory
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.models.motor_rule_event import MotorRuleEvent

router = APIRouter(prefix="/motor/overview", tags=["Motor"])


@router.get("")
def motor_overview(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    db: Session = Depends(get_db),
):
    latest_health = (
        db.query(MotorHealthHistory)
        .filter(MotorHealthHistory.motor_id == motor_id, MotorHealthHistory.source == source)
        .order_by(MotorHealthHistory.ts.desc())
        .first()
    )
    active_alerts = (
        db.query(MotorAlert)
        .filter(MotorAlert.motor_id == motor_id, MotorAlert.source == source, MotorAlert.status == "ACTIVE")
        .count()
    )
    rule_count = (
        db.query(MotorRuleEvent)
        .filter(MotorRuleEvent.motor_id == motor_id, MotorRuleEvent.source == source)
        .distinct(MotorRuleEvent.rule_id)
        .count()
    )
    device_count = db.query(MotorRun.motor_id).filter(MotorRun.motor_id.isnot(None)).distinct().count()
    return {
        "motor_id": motor_id,
        "source": source,
        "health_score": latest_health.score if latest_health else None,
        "health_band": latest_health.band if latest_health else None,
        "rule_count": rule_count,
        "active_alert_count": active_alerts,
        "devices_count": device_count,
    }
