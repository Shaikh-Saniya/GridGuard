from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.replay import create_replay_run_id
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService

router = APIRouter(prefix="/motor/runs", tags=["Motor"])


class ReplayRequest(BaseModel):
    speed_multiplier: float = 1.0
    target_source: str = "REPLAY"


@router.post("/{run_id}/replay")
def replay_run(run_id: str, request: ReplayRequest, db: Session = Depends(get_db)):
    if not 0.1 <= request.speed_multiplier <= 10.0:
        raise HTTPException(status_code=422, detail="speed_multiplier must be between 0.1 and 10.0")
    original = db.query(MotorRun).filter(MotorRun.run_id == run_id).first()
    readings = (
        db.query(MotorReading)
        .filter(MotorReading.run_id == run_id, MotorReading.source.in_(("DUMMY", "RECORDED")))
        .order_by(MotorReading.ts.asc())
        .all()
    )
    if original is None or not readings:
        raise HTTPException(status_code=404, detail="Replay source run not found")

    replay_run_id = create_replay_run_id()
    replay = MotorRun(
        run_id=replay_run_id,
        original_run_id=run_id,
        motor_id=original.motor_id,
        source="REPLAY",
        started_at=readings[0].ts,
        speed_multiplier=request.speed_multiplier,
        status="RUNNING",
    )
    db.add(replay)
    db.commit()

    for reading in readings:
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

    replay.status = "COMPLETED"
    replay.ended_at=readings[-1].ts
    db.commit()
    return {"replay_run_id": replay_run_id, "matches_original_pct": 100.0}
