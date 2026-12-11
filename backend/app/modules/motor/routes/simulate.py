import asyncio
import os
import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.ws import broadcast_motor

router = APIRouter(prefix="/motor", tags=["Motor"])


class DemoSimulation(BaseModel):
    scenario: str


SCENARIO_READINGS = {
    "temp_trip": [(30, 30, 1000), (45, 30, 1000), (60, 30, 1000), (75, 30, 1000), (81, 30, 1000), (75, 30, 1000), (69, 30, 1000)],
    "current_trip": [(40, 30, 1000), (40, 30, 3000), (40, 30, 3000), (40, 30, 2600), (40, 30, 2200)],
    "r5_critical": [(60, 30, 1000), (59, 30, 1000)] + [(58.0 + (index % 2) * 0.1, 30, 1000) for index in range(18)],
    "r6_cycles": [(38 + (index % 2) * 0.1, 30, 1000) for index in range(5)]
    + [(47 + (index % 2) * 0.1, 30, 1000) for index in range(5)]
    + [(38 + (index % 2) * 0.1, 30, 1000) for index in range(5)]
    + [(47 + (index % 2) * 0.1, 30, 1000) for index in range(5)],
    "r7_stress": [(60 + (index % 2) * 0.1, 30, 1000) for index in range(30)],
}


@router.post("/simulate")
async def simulate_motor(payload: DemoSimulation, db: Session = Depends(get_db)):
    if os.getenv("DEMO_MODE", "").lower() != "true":
        raise HTTPException(status_code=404, detail="Not found")
    readings = SCENARIO_READINGS.get(payload.scenario)
    if readings is None:
        raise HTTPException(status_code=422, detail="Unknown motor simulation scenario")

    run_id = uuid.uuid4().hex
    timestamp = datetime.utcnow()
    last_result = None
    for index, (t_motor, t_amb, current_ma) in enumerate(readings):
        if index:
            await asyncio.sleep(1)
        reading_payload = IngestPayload(
            timestamp=timestamp + timedelta(seconds=15 * index),
            run_id=run_id,
            source="SIMULATION",
            motor_id="motor-A",
            boot_id=f"demo-{run_id}",
            seq=index,
            interval_s=15,
            t_amb=float(t_amb),
            humidity=50.0 + index % 3,
            t_motor=float(t_motor) + (0.1 if index % 2 else 0.0),
            current_mA=float(current_ma),
            voltage_V=230.0,
            power_W=float(current_ma) / 1000 * 230,
            vibration_count=1,
            motor_state="RUNNING",
            sensor_ok=True,
            reason_code="OK",
            label=payload.scenario,
        )
        last_result = MotorService.process_ingest(reading_payload, db)
        await broadcast_motor(
            f"motor:motor-A:source:SIMULATION",
            last_result,
        )
    return {
        "run_id": run_id,
        "scenario": payload.scenario,
        "source": "SIMULATION",
        "n_readings": len(readings),
        "latest": last_result,
    }
