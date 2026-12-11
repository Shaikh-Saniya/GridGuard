from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.replay import (
    get_replay_statuses,
    is_live_motor_active,
    pause_motor_replay,
    reset_motor_replay,
    resume_motor_replay,
    set_motor_replay_speed,
    start_motor_replay,
    stop_motor_replay,
)

router = APIRouter(prefix="/motor", tags=["Motor"])


class ReplayRequest(BaseModel):
    speed_multiplier: float = Field(default=1.0, ge=0.1, le=20.0)
    target_source: str = "REPLAY"
    sync: bool = False


class ReplayControlRef(BaseModel):
    replay_run_id: str


class ReplaySpeedRequest(BaseModel):
    replay_run_id: str
    speed_multiplier: float = Field(..., ge=0.1, le=20.0)


@router.post("/runs/{run_id}/replay")
def replay_run(run_id: str, request: ReplayRequest, db: Session = Depends(get_db)):
    try:
        return start_motor_replay(
            run_id=run_id,
            speed_multiplier=request.speed_multiplier,
            sync=request.sync,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/replay/pause")
def pause_replay(payload: ReplayControlRef):
    res = pause_motor_replay(payload.replay_run_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Replay run not found")
    return res


@router.post("/replay/resume")
def resume_replay(payload: ReplayControlRef):
    res = resume_motor_replay(payload.replay_run_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Replay run not found or stopped")
    return res


@router.post("/replay/stop")
def stop_replay(payload: ReplayControlRef):
    res = stop_motor_replay(payload.replay_run_id)
    if res is None:
        raise HTTPException(status_code=404, detail="Replay run not found")
    return res


@router.post("/replay/speed")
def speed_replay(payload: ReplaySpeedRequest):
    res = set_motor_replay_speed(payload.replay_run_id, payload.speed_multiplier)
    if res is None:
        raise HTTPException(status_code=404, detail="Replay run not found")
    return res


@router.post("/replay/reset")
def reset_replay(motor_id: str = "motor-A"):
    return reset_motor_replay(motor_id=motor_id)


@router.get("/replay/status")
def replay_status(motor_id: str | None = None):
    return {"replays": get_replay_statuses(motor_id=motor_id)}


@router.get("/live/status")
def live_sensor_status(motor_id: str = "motor-A"):
    """Authoritative live-ESP32 activity, used to gate Motor replay."""
    return {"motor_id": motor_id, **is_live_motor_active_by_id(motor_id)}


def is_live_motor_active_by_id(motor_id: str):
    from app.database.session import SessionLocal

    db = SessionLocal()
    try:
        return is_live_motor_active(db, motor_id)
    finally:
        db.close()
