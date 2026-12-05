from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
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
    runtime.protective_trip_latched = False
    runtime.protective_trip_rule = None
    runtime.protective_clear_since = None
    db.commit()
    return {"reset": True}
