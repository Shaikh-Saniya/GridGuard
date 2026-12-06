from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.motor.alerting import clear_protective_trip_alerts
from app.motor.config import motor_config
from app.motor.database import get_motor_db
from app.motor.models.motor_protective_trip import MotorProtectiveTripEvent
from app.motor.models.motor_reading import MotorReading
from app.motor.models.motor_runtime_state import MotorRuntimeState
from app.motor.models.motor_state_event import MotorStateEvent
from app.motor.protective import can_reset_protective_trip

router = APIRouter(prefix="/motor/state", tags=["Motor"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@router.get("")
def motor_state(motor_id: str = "motor-A", source: str = "LIVE", db: Session = Depends(get_motor_db)):
    runtime = (
        db.query(MotorRuntimeState)
        .filter(MotorRuntimeState.motor_id == motor_id, MotorRuntimeState.source == source)
        .first()
    )
    transitions = (
        db.query(MotorStateEvent)
        .filter(MotorStateEvent.motor_id == motor_id, MotorStateEvent.source == source)
        .order_by(MotorStateEvent.ts.desc())
        .limit(30)
        .all()
    )
    trips = (
        db.query(MotorProtectiveTripEvent)
        .filter(MotorProtectiveTripEvent.motor_id == motor_id, MotorProtectiveTripEvent.source == source)
        .order_by(MotorProtectiveTripEvent.latched_at.desc())
        .limit(20)
        .all()
    )
    return {"runtime": runtime, "transitions": transitions, "protective_trips": trips}


@router.post("/reset")
def reset_state(
    motor_id: str = "motor-A",
    source: str = "LIVE",
    force: bool = Query(default=False, description="Force reset only for synthetic/test sources"),
    db: Session = Depends(get_motor_db),
):
    runtime = (
        db.query(MotorRuntimeState)
        .filter(MotorRuntimeState.motor_id == motor_id, MotorRuntimeState.source == source)
        .first()
    )
    if runtime is None:
        raise HTTPException(status_code=404, detail="Motor runtime state not found")

    now = runtime.last_ts or _utcnow()
    latest_reading = (
        db.query(MotorReading)
        .filter(MotorReading.motor_id == motor_id, MotorReading.source == source)
        .order_by(MotorReading.ts.desc())
        .first()
    )
    valid_sensors = None
    if latest_reading and isinstance(latest_reading.validity_status, dict):
        valid_sensors = sum(
            1 for v in latest_reading.validity_status.values() if isinstance(v, dict) and v.get("reason") == "OK"
        )

    if runtime.protective_trip_latched and not (force and source != "LIVE"):
        ok, msg = can_reset_protective_trip(runtime, now, motor_config, valid_sensor_count=valid_sensors)
        if not ok:
            raise HTTPException(status_code=409, detail=msg)

    runtime.protective_trip_latched = False
    runtime.protective_trip_rule = None
    runtime.protective_clear_since = None
    runtime.casing_trip_count = 0
    runtime.current_trip_count = 0

    active_trips = (
        db.query(MotorProtectiveTripEvent)
        .filter(
            MotorProtectiveTripEvent.motor_id == motor_id,
            MotorProtectiveTripEvent.source == source,
            MotorProtectiveTripEvent.active == True,  # noqa: E712
        )
        .all()
    )
    reset_ts = _utcnow()
    for trip in active_trips:
        trip.active = False
        trip.reset_at = reset_ts
        trip.reset_by = "operator"
        if not trip.acknowledged:
            trip.acknowledged = True
            trip.acknowledged_at = reset_ts
            trip.acknowledged_by = "operator"

    clear_protective_trip_alerts(db, motor_id, source, reset_by="operator", ts=reset_ts)
    db.commit()
    return {"reset": True, "motor_id": motor_id, "source": source}


@router.post("/trips/{trip_id}/ack")
def acknowledge_trip(trip_id: str, db: Session = Depends(get_motor_db)):
    trip = db.query(MotorProtectiveTripEvent).filter(MotorProtectiveTripEvent.id == trip_id).first()
    if trip is None:
        raise HTTPException(status_code=404, detail="Protective trip event not found")
    trip.acknowledged = True
    trip.acknowledged_at = _utcnow()
    trip.acknowledged_by = "operator"
    db.commit()
    db.refresh(trip)
    return trip
