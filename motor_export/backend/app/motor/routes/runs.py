from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.motor.database import get_motor_db
from app.motor.models.motor_reading import MotorReading
from app.motor.models.motor_run import MotorRun
from app.motor.schemas.ingest import IngestPayload
from app.motor.service import MotorService

router = APIRouter(prefix="/motor/runs", tags=["Motor"])

CSV_COLUMNS = [
    "timestamp",
    "run_id",
    "source",
    "motor_id",
    "t_amb",
    "humidity",
    "t_motor",
    "current_mA",
    "voltage_V",
    "power_W",
    "vibration_count",
    "pwm_setting",
    "motor_state",
    "sensor_ok",
    "reason_code",
    "label",
]


def _parse_float(raw: str | None) -> float | None:
    if raw is None or raw.strip() == "":
        return None
    return float(raw)


def _parse_int(raw: str | None) -> int | None:
    if raw is None or raw.strip() == "":
        return None
    return int(float(raw))


@router.post("/import")
async def import_motor_csv(file: UploadFile = File(...), db: Session = Depends(get_motor_db)):
    content = await file.read()
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=422, detail="CSV file must be UTF-8 encoded") from exc

    reader = csv.DictReader(io.StringIO(decoded))
    required_cols = {"timestamp", "motor_id", "t_amb", "humidity", "t_motor", "current_mA", "voltage_V"}
    fieldnames = set(reader.fieldnames or [])
    missing = sorted(required_cols - fieldnames)
    if missing:
        raise HTTPException(status_code=422, detail=f"Missing CSV columns: {missing}")

    run_id = f"recorded_{uuid.uuid4().hex}"
    motor_id = "motor-A"
    imported = 0
    errors: list[dict] = []
    rows = list(reader)

    # Sort rows chronologically if valid timestamps exist, or report parse errors
    parsed_rows = []
    for line_number, row in enumerate(rows, start=2):
        try:
            ts_raw = (row.get("timestamp") or "").strip()
            ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            parsed_rows.append((line_number, ts, row))
        except Exception as exc:
            errors.append({"line": line_number, "error": f"Invalid timestamp: {exc}"})

    for line_number, ts, row in parsed_rows:
        try:
            payload = IngestPayload(
                timestamp=ts,
                run_id=run_id,
                source="RECORDED",
                motor_id=(row.get("motor_id") or "motor-A").strip(),
                t_amb=_parse_float(row.get("t_amb")),
                humidity=_parse_float(row.get("humidity")),
                t_motor=_parse_float(row.get("t_motor")),
                current_mA=_parse_float(row.get("current_mA")),
                voltage_V=_parse_float(row.get("voltage_V")),
                power_W=_parse_float(row.get("power_W")),
                vibration_count=_parse_int(row.get("vibration_count")),
                pwm_setting=_parse_int(row.get("pwm_setting")) or 0,
                motor_state=(row.get("motor_state") or "OFF").strip() or "OFF",
                sensor_ok=(row.get("sensor_ok") or "true").strip().lower() == "true",
                reason_code=(row.get("reason_code") or "OK").strip() or "OK",
                label=(row.get("label") or "").strip() or None,
            )
            motor_id = payload.motor_id
            MotorService.process_ingest(payload, db, enforce_state_timers=True)
            imported += 1
        except Exception as exc:
            errors.append({"line": line_number, "error": str(getattr(exc, "detail", exc))})

    run_row = db.query(MotorRun).filter(MotorRun.run_id == run_id).first()
    if run_row is not None:
        run_row.status = "COMPLETED"
        if parsed_rows:
            run_row.ended_at = parsed_rows[-1][1].replace(tzinfo=None)
        db.commit()

    return {"run_id": run_id, "motor_id": motor_id, "imported": imported, "errors": errors}


@router.get("/{run_id}/export.csv")
def export_motor_csv(run_id: str, db: Session = Depends(get_motor_db)):
    run_row = db.query(MotorRun).filter(MotorRun.run_id == run_id).first()
    if run_row is None:
        raise HTTPException(status_code=404, detail="Motor run not found")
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
        writer.writerow(
            {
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
            }
        )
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
    limit: int = Query(default=30, ge=1, le=500),
    db: Session = Depends(get_motor_db),
):
    query = db.query(MotorRun)
    if motor_id:
        query = query.filter(MotorRun.motor_id == motor_id)
    if source:
        query = query.filter(MotorRun.source == source)
    return query.order_by(MotorRun.started_at.desc()).limit(limit).all()


@router.get("/{run_id}")
def run_detail(run_id: str, db: Session = Depends(get_motor_db)):
    run = db.query(MotorRun).filter(MotorRun.run_id == run_id).first()
    if run is None:
        raise HTTPException(status_code=404, detail="Motor run not found")
    return run


@router.get("/{run_id}/readings")
def run_readings(
    run_id: str,
    limit: int = Query(default=200, ge=1, le=2000),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_motor_db),
):
    return (
        db.query(MotorReading)
        .filter(MotorReading.run_id == run_id)
        .order_by(MotorReading.ts.asc())
        .offset(offset)
        .limit(limit)
        .all()
    )
