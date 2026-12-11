import os
from datetime import datetime

from sqlalchemy.orm import Session

from app.modules.motor.models.motor_alert import MotorAlert
from app.modules.motor.models.motor_alert_hit_history import MotorAlertHitHistory


def dedupe_key(motor_id: str, source: str, alert_kind: str, rule_id: str | None, reason_code: str):
    return motor_id, source, alert_kind, rule_id, reason_code


def qualifying_trigger(previous_level: str | None, new_level: str) -> bool:
    if new_level not in ("Warning", "Critical"):
        return False
    return previous_level not in ("Warning", "Critical")


def process_rule_alerts(
    db: Session,
    motor_id: str,
    run_id: str,
    source: str,
    rule_results: list,
    evidence: dict,
    timestamp: datetime | None = None,
):
    if source == "DUMMY" and os.getenv("MOTOR_ALERTS_ON_DUMMY", "0") == "0":
        return

    now = timestamp or datetime.utcnow()
    triggered = set()
    for rule in rule_results:
        level = getattr(rule, "level", None)
        if level not in ("Warning", "Critical"):
            continue
        alert_kind = "RULE_CRITICAL" if level == "Critical" else "RULE_WARNING"
        reason_code = getattr(rule, "reason_code", "THRESHOLD")
        rule_id = getattr(rule, "rule_id", None)
        triggered.add((alert_kind, rule_id, reason_code))
        active = (
            db.query(MotorAlert)
            .filter(
                MotorAlert.motor_id == motor_id,
                MotorAlert.source == source,
                MotorAlert.alert_kind == alert_kind,
                MotorAlert.rule_id == rule_id,
                MotorAlert.reason_code == reason_code,
                MotorAlert.status == "ACTIVE",
            )
            .first()
        )
        if active is not None:
            active.last_seen_ts = now
            if level == "Critical" and active.severity != "CRITICAL":
                active.severity = "CRITICAL"
            continue

        alert = MotorAlert(
            motor_id=motor_id,
            source=source,
            ts=now,
            alert_kind=alert_kind,
            rule_id=rule_id,
            reason_code=reason_code,
            reason=getattr(rule, "reason", "Motor rule triggered"),
            status="ACTIVE",
            severity="CRITICAL" if level == "Critical" else "WARNING",
            hit_count=1,
            last_seen_ts=now,
        )
        db.add(alert)
        db.flush()
        db.add(MotorAlertHitHistory(
            alert_id=alert.id,
            event_ts=now,
            severity="CRITICAL" if level == "Critical" else "WARNING",
            reason_code=reason_code,
            source=source,
            run_id=run_id,
            evidence={**evidence, "rule_id": rule_id, "level": level},
        ))

    active_alerts = (
        db.query(MotorAlert)
        .filter(
            MotorAlert.motor_id == motor_id,
            MotorAlert.source == source,
            MotorAlert.alert_kind.in_(("RULE_WARNING", "RULE_CRITICAL")),
            MotorAlert.status == "ACTIVE",
        )
        .all()
    )
    for alert in active_alerts:
        key = (alert.alert_kind, alert.rule_id, alert.reason_code)
        if key in triggered:
            continue
        alert.status = "CLEARED"
        alert.cleared_ts = now
        alert.auto_cleared = True
    db.commit()
