from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.config import motor_config
from app.modules.motor.models.motor_protective_trip import MotorProtectiveTrip
from app.modules.motor.models.motor_runtime_state import MotorRuntimeState
from app.modules.motor.models.motor_state_event import MotorStateEvent

router = APIRouter(prefix="/motor/state", tags=["Motor"])


@router.get("")
def motor_state(motor_id: str = "motor-A", source: str = "LIVE", db: Session = Depends(get_db)):
    runtime = db.query(MotorRuntimeState).filter(
        MotorRuntimeState.motor_id == motor_id,
        MotorRuntimeState.source == source,
    ).first()
    transitions = (
        db.query(MotorStateEvent)
        .filter(MotorStateEvent.motor_id == motor_id, MotorStateEvent.source == source)
        .order_by(MotorStateEvent.ts.desc())
        .limit(20)
        .all()
    )
    return {"runtime": runtime, "transitions": transitions}


@router.post("/reset")
def reset_state(motor_id: str = "motor-A", source: str = "LIVE", db: Session = Depends(get_db)):
    runtime = db.query(MotorRuntimeState).filter(
        MotorRuntimeState.motor_id == motor_id,
        MotorRuntimeState.source == source,
    ).first()
    if runtime is None:
        raise HTTPException(status_code=404, detail="Motor runtime state not found")
    if runtime.protective_trip_latched:
        clear_since = runtime.protective_clear_since
        required_s = float(motor_config.protective["reset_requires_below_for_s"])
        if clear_since is None or (datetime.utcnow() - clear_since).total_seconds() < required_s:
            raise HTTPException(
                status_code=409,
                detail=f"Protective trip can be reset only after safe readings for {required_s:g} seconds",
            )
        trip = (
            db.query(MotorProtectiveTrip)
            .filter(
                MotorProtectiveTrip.motor_id == motor_id,
                MotorProtectiveTrip.source == source,
                MotorProtectiveTrip.cleared_at.is_(None),
            )
            .order_by(MotorProtectiveTrip.tripped_at.desc())
            .first()
        )
        if trip is not None:
            trip.cleared_at = datetime.utcnow()
    runtime.protective_trip_latched = False
    runtime.protective_trip_rule = None
    runtime.protective_clear_since = None
    last_values = dict(runtime.per_sensor_last_value or {})
    last_values["casing_trip_count"] = 0
    last_values["current_trip_count"] = 0
    runtime.per_sensor_last_value = last_values
    db.commit()
    return {"reset": True}
