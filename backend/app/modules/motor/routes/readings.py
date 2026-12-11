from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.config import INTERVAL_DEFAULT_S, STALE_FACTOR, STALE_MIN_EXTRA_S
from app.modules.motor.models.motor_alert import MotorAlert
from app.modules.motor.models.motor_feature import MotorFeature
from app.modules.motor.models.motor_health_history import MotorHealthHistory
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_rule_event import MotorRuleEvent
from app.modules.motor.models.motor_runtime_state import MotorRuntimeState

router = APIRouter(prefix="/motor/readings", tags=["Motor"])


@router.get("/latest")
def latest_reading(motor_id: str = "motor-A", source: str = "LIVE", db: Session = Depends(get_db)):
    reading = (
        db.query(MotorReading)
        .filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
        .order_by(MotorReading.ts.desc())
        .first()
    )
    feature = None
    if reading:
        feature = (
            db.query(MotorFeature)
            .filter(MotorFeature.motor_id == motor_id, MotorFeature.source == source, MotorFeature.run_id == reading.run_id)
            .order_by(MotorFeature.ts.desc())
            .first()
        )
        rules = (
            db.query(MotorRuleEvent)
            .filter(
                MotorRuleEvent.motor_id == motor_id,
                MotorRuleEvent.source == source,
                MotorRuleEvent.run_id == reading.run_id,
                MotorRuleEvent.ts == reading.ts,
            )
            .order_by(MotorRuleEvent.rule_id.asc())
            .all()
        )
        health = (
            db.query(MotorHealthHistory)
            .filter(
                MotorHealthHistory.motor_id == motor_id,
                MotorHealthHistory.source == source,
                MotorHealthHistory.ts == reading.ts,
            )
            .first()
        )
        runtime = (
            db.query(MotorRuntimeState)
            .filter(
                MotorRuntimeState.motor_id == motor_id,
                MotorRuntimeState.source == source,
            )
            .first()
        )
    if reading is None:
        return {"reading": None, "feature": feature}
    engine = (reading.raw_value or {}).get("motor_engine", {})
    interval_s = reading.interval_s if reading.interval_s is not None else INTERVAL_DEFAULT_S
    stale_after_s = max(STALE_FACTOR * interval_s, interval_s + STALE_MIN_EXTRA_S)
    age_s = max(0.0, (datetime.utcnow() - reading.ts).total_seconds())
    validity = reading.validity_status or {}
    valid_sensors = sum(1 for item in validity.values() if item.get("reason") == "OK")
    active_alerts_count = (
        db.query(MotorAlert)
        .filter(
            MotorAlert.motor_id == motor_id,
            MotorAlert.source == source,
            MotorAlert.status == "ACTIVE",
        )
        .count()
    )
    trip_active = bool((runtime and runtime.protective_trip_latched) or engine.get("trip_overall"))
    health_payload = {
        "score": health.score,
        "band": health.band,
        "status": health.status,
        "provisional": health.provisional,
        "highest_active_severity": health.highest_active_severity,
        "breakdown": health.breakdown_json or {},
        "total_deduction": round(
            sum(float(item.get("deduction") or 0.0) for item in (health.breakdown_json or {}).values()),
            2,
        ),
        "critical_count": engine.get("critical_count", 0),
    } if health else (
        {
            "score": (engine.get("health") or {}).get("health"),
            "band": (engine.get("health") or {}).get("category"),
            "status": "TRIPPED" if trip_active else "PROVISIONAL",
            "provisional": True,
            "highest_active_severity": None,
            "breakdown": {},
            "total_deduction": (engine.get("health") or {}).get("deduction"),
            "critical_count": engine.get("critical_count", 0),
        }
        if engine.get("health")
        else None
    )
    return {
        "reading": reading,
        "feature": feature,
        "sensors": {
            "t_amb": reading.t_amb,
            "humidity": reading.humidity,
            "t_motor": reading.t_motor,
            "current": reading.current_mA,
            "voltage": reading.voltage_V,
            "power": reading.power_W,
            "validity": {sensor: {"ok": item.get("reason") == "OK", "reason": item.get("reason")} for sensor, item in validity.items()},
        },
        "rules": [
            {
                "rule_id": rule.rule_id,
                "status": rule.status,
                "level": rule.level,
                "value": rule.value,
                "threshold": rule.threshold,
                "reason": rule.reason,
                "reason_code": rule.reason_code,
            }
            for rule in rules
        ],
        "health": health_payload,
        "data_quality": {
            "score": valid_sensors / 5 * 100.0,
            "valid_sensors": valid_sensors,
            "total_sensors": 5,
        },
        "runtime": runtime,
        "motor_engine": engine,
        "status": engine.get("status"),
        "health_score": (engine.get("health") or {}).get("health"),
        "health_category": (engine.get("health") or {}).get("category"),
        "alert_needed": engine.get("alert_needed"),
        "interval_s": interval_s,
        "stale_after_s": stale_after_s,
        "age_s": age_s,
        "source": reading.source,
        "monitoring_ok": engine.get("monitoring_ok"),
        "monitoring_failed_sensor": engine.get("monitoring_failed_sensor"),
        "partial": engine.get("partial"),
        "temp_trip": engine.get("temp_trip"),
        "current_trip": engine.get("current_trip"),
        "active_alerts": active_alerts_count,
        "trip_active": trip_active,
        "evaluation_complete": not bool(engine.get("partial")),
        "critical_count": engine.get("critical_count", 0),
        "primary_reason": engine.get("primary_reason"),
    }


@router.get("")
def reading_history(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    from_time: datetime | None = None,
    to_time: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    query = db.query(MotorReading).filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
    if from_time:
        query = query.filter(MotorReading.ts >= from_time)
    if to_time:
        query = query.filter(MotorReading.ts <= to_time)
    return query.order_by(MotorReading.ts.desc()).limit(limit).all()
