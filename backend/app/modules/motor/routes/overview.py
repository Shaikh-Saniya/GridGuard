from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_alert import MotorAlert
from app.modules.motor.models.motor_health_history import MotorHealthHistory
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.models.motor_reading import MotorReading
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
    latest_reading = (
        db.query(MotorReading)
        .filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
        .order_by(MotorReading.ts.desc())
        .first()
    )
    latest_rules = []
    for rule_id in ("R1", "R2", "R3", "R4", "R5", "R6", "R7"):
        rule = (
            db.query(MotorRuleEvent)
            .filter(
                MotorRuleEvent.motor_id == motor_id,
                MotorRuleEvent.source == source,
                MotorRuleEvent.rule_id == rule_id,
            )
            .order_by(MotorRuleEvent.ts.desc())
            .first()
        )
        if rule is not None:
            latest_rules.append(rule)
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
    device_count = (
        db.query(MotorRun.motor_id)
        .filter(
            MotorRun.motor_id == motor_id,
            MotorRun.source == source,
            MotorRun.motor_id.isnot(None),
        )
        .distinct()
        .count()
    )
    triggered_rules = [
        {
            "rule_id": rule.rule_id,
            "level": rule.level,
            "reason": rule.reason,
            "reason_code": rule.reason_code,
            "ts": rule.ts,
            "requires": rule.requires,
            "value": rule.value,
            "threshold": rule.threshold,
        }
        for rule in latest_rules
        if rule.status == "TRIGGERED"
    ]
    return {
        "motor_id": motor_id,
        "source": source,
        "health_score": latest_health.score if latest_health else None,
        "health_band": latest_health.band if latest_health else None,
        "health_status": latest_health.status if latest_health else None,
        "highest_active_severity": latest_health.highest_active_severity if latest_health else None,
        "rule_count": rule_count,
        "active_alert_count": active_alerts,
        "devices_count": device_count,
        "last_received_at": latest_reading.created_at if latest_reading else None,
        "anomaly_detected": (
            any(rule.status == "TRIGGERED" for rule in latest_rules)
            if latest_reading is not None
            and len(latest_rules) == 7
            and all(rule.ts == latest_reading.ts for rule in latest_rules)
            else None
        ),
        "triggered_rules": triggered_rules,
        "motor_engine": (latest_reading.raw_value or {}).get("motor_engine", {}) if latest_reading else {},
        "engine_status": ((latest_reading.raw_value or {}).get("motor_engine") or {}).get("status") if latest_reading else None,
    }
