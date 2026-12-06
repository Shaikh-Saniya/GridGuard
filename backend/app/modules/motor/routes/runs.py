import csv
import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.motor.models.motor_reading import MotorReading
from app.modules.motor.models.motor_run import MotorRun
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService

router = APIRouter(prefix="/motor/runs", tags=["Motor"])

CSV_COLUMNS = [
    "timestamp", "run_id", "source", "motor_id", "t_amb", "humidity",
    "t_motor", "current_mA", "voltage_V", "power_W", "vibration_count",
    "pwm_setting", "motor_state", "sensor_ok", "reason_code", "label",
]


@router.post("/import")
async def import_motor_csv(file: UploadFile = File(...), db: Session = Depends(get_db)):
    content = await file.read()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    missing = [column for column in CSV_COLUMNS if column not in (reader.fieldnames or [])]
    if missing:
        raise HTTPException(status_code=422, detail=f"Missing CSV columns: {missing}")

    run_id = f"recorded_{uuid.uuid4().hex}"
    motor_id = "motor-A"
    imported = 0
    errors = []
    for line_number, row in enumerate(reader, start=2):
        try:
            payload = IngestPayload(
                timestamp=datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).replace(tzinfo=None),
                run_id=run_id,
                source="RECORDED",
                motor_id=row["motor_id"],
                t_amb=float(row["t_amb"]) if row["t_amb"] else None,
                humidity=float(row["humidity"]) if row["humidity"] else None,
                t_motor=float(row["t_motor"]) if row["t_motor"] else None,
                current_mA=float(row["current_mA"]) if row["current_mA"] else None,
                voltage_V=float(row["voltage_V"]) if row["voltage_V"] else None,
                power_W=float(row["power_W"]) if row["power_W"] else None,
                vibration_count=int(row["vibration_count"]) if row["vibration_count"] else None,
                pwm_setting=int(row["pwm_setting"]) if row["pwm_setting"] else 0,
                motor_state=row["motor_state"] or "OFF",
                sensor_ok=row["sensor_ok"].lower() == "true",
                reason_code=row["reason_code"] or "OK",
                label=row["label"] or None,
            )
            motor_id = payload.motor_id
            MotorService.process_ingest(payload, db)
            imported += 1
        except Exception as exc:
            errors.append({"line": line_number, "error": str(exc)})
    return {"run_id": run_id, "motor_id": motor_id, "imported": imported, "errors": errors}


@router.get("/{run_id}/export.csv")
def export_motor_csv(run_id: str, db: Session = Depends(get_db)):
    readings = (
        db.query(MotorReading)
        .filter(MotorReading.run_id == run_id)
        .order_by(MotorReading.ts.asc())
        .all()
    )
    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    for reading in readings:
        writer.writerow({
            "timestamp": reading.ts.isoformat(timespec="milliseconds") + "Z",
            "run_id": reading.run_id,
            "source": reading.source,
            "motor_id": reading.motor_id,
            "t_amb": reading.t_amb,
            "humidity": reading.humidity,
            "t_motor": reading.t_motor,
            "current_mA": reading.current_mA,
            "voltage_V": reading.voltage_V,
            "power_W": reading.power_W,
            "vibration_count": reading.vibration_count,
            "pwm_setting": reading.pwm_setting,
            "motor_state": reading.motor_state,
            "sensor_ok": str(reading.sensor_ok).lower(),
            "reason_code": reading.reason_code,
            "label": reading.label,
        })
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{run_id}.csv"'},
    )


@router.get("")
def list_runs(
    motor_id: str | None = None,
    source: str | None = None,
    limit: int = Query(default=20, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(MotorRun)
    if motor_id:
        query = query.filter(MotorRun.motor_id == motor_id)
    if source:
        query = query.filter(MotorRun.source == source)
    return query.order_by(MotorRun.started_at.desc()).limit(limit).all()


@router.get("/{run_id}/readings")
def run_readings(
    run_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return (
        db.query(MotorReading)
        .filter(MotorReading.run_id == run_id)
        .order_by(MotorReading.ts.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )


@router.get("/{run_id}")
def run_detail(run_id: str, db: Session = Depends(get_db)):
    return db.query(MotorRun).filter(MotorRun.run_id == run_id).first()
