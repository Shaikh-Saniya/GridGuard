import logging
import time
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.database.session import SessionLocal
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.replay import create_replay_run_id
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService

router = APIRouter(prefix="/motor/runs", tags=["Motor"])
logger = logging.getLogger(__name__)


class ReplayRequest(BaseModel):
    speed_multiplier: float = Field(default=1.0, ge=0.1, le=10.0)
    target_source: Literal["REPLAY"] = "REPLAY"


def process_replay(replay_run_id: str, original_run_id: str, speed_multiplier: float) -> None:
    db = SessionLocal()
    try:
        replay = db.query(MotorRun).filter(MotorRun.run_id == replay_run_id).first()
        original = db.query(MotorRun).filter(MotorRun.run_id == original_run_id).first()
        if replay is None or original is None:
            raise RuntimeError("Replay or source run disappeared before playback")
        readings = (
            db.query(MotorReading)
            .filter(
                MotorReading.run_id == original_run_id,
                MotorReading.source == original.source,
            )
            .order_by(MotorReading.ts.asc())
            .all()
        )
        if not readings:
            raise RuntimeError("Source run has no readings to replay")
        previous_ts = None
        for reading in readings:
            if previous_ts is not None:
                delay_s = max(0.0, (reading.ts - previous_ts).total_seconds() / speed_multiplier)
                if delay_s:
                    time.sleep(delay_s)
            payload = IngestPayload(
                timestamp=reading.ts,
                run_id=replay_run_id,
                source="REPLAY",
                motor_id=reading.motor_id,
                t_amb=reading.t_amb,
                humidity=reading.humidity,
                t_motor=reading.t_motor,
                current_mA=reading.current_mA,
                voltage_V=reading.voltage_V,
                power_W=reading.power_W,
                vibration_count=reading.vibration_count,
                pwm_setting=reading.pwm_setting,
                motor_state=reading.motor_state,
                sensor_ok=reading.sensor_ok,
                reason_code=reading.reason_code,
                label=reading.label,
            )
            MotorService.process_ingest(payload, db)
            previous_ts = reading.ts

        replay = db.query(MotorRun).filter(MotorRun.run_id == replay_run_id).first()
        replay.status = "COMPLETED"
        replay.ended_at = readings[-1].ts
        db.commit()
    except Exception:
        db.rollback()
        replay = db.query(MotorRun).filter(MotorRun.run_id == replay_run_id).first()
        if replay is not None:
            replay.status = "FAILED"
            db.commit()
        logger.exception("Motor replay %s failed", replay_run_id)
    finally:
        db.close()


@router.post("/{run_id}/replay")
def replay_run(
    run_id: str,
    request: ReplayRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    original = db.query(MotorRun).filter(MotorRun.run_id == run_id).first()
    if original is None:
        raise HTTPException(status_code=404, detail="Replay source run not found")
    first_reading = (
        db.query(MotorReading)
        .filter(MotorReading.run_id == run_id, MotorReading.source == original.source)
        .order_by(MotorReading.ts.asc())
        .first()
    )
    if first_reading is None:
        raise HTTPException(status_code=404, detail="Replay source run not found")

    replay_run_id = create_replay_run_id()
    replay = MotorRun(
        run_id=replay_run_id,
        original_run_id=run_id,
        motor_id=original.motor_id,
        source="REPLAY",
        started_at=first_reading.ts,
        speed_multiplier=request.speed_multiplier,
        status="RUNNING",
    )
    db.add(replay)
    db.commit()
    background_tasks.add_task(process_replay, replay_run_id, run_id, request.speed_multiplier)
    return {
        "replay_run_id": replay_run_id,
        "source_run_id": run_id,
        "speed_multiplier": request.speed_multiplier,
        "status": "RUNNING",
    }
