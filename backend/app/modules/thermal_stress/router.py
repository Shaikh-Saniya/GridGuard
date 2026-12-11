from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.replay.active_state import (
    build_replay_snapshot,
    get_active_replay_run,
    is_primary_replay_target,
)
from app.modules.telemetry.models import SensorReading
from app.modules.thermal_stress.service import ThermalStressService
from app.modules.transformer.models import Transformer

router = APIRouter(prefix="/thermal-stress", tags=["Thermal Stress Analysis"])

@router.get("")
def get_thermal_stress_analysis(
    transformer_id: str | None = Query(default=None),
    range: str = Query(default="7 Days"),
    db: Session = Depends(get_db)
):
    tx = None
    if transformer_id:
        tx = (
            db.query(Transformer)
            .filter((Transformer.id == transformer_id) | (Transformer.transformer_code == transformer_id))
            .first()
        )
    if not tx:
        tx = db.query(Transformer).first()
    if not tx:
        raise HTTPException(status_code=404, detail="No transformer is available")

    days = 7 if range == "7 Days" else (1 if range == "24 Hours" else 30)

    if is_primary_replay_target(db, transformer_id):
        replay_run = get_active_replay_run(db)
        if replay_run is not None:
            snap = build_replay_snapshot(db, replay_run)
            trend_points = [
                {
                    "timestamp": pt["timestamp"].isoformat(),
                    "date_label": pt["timestamp"].strftime("%b %d" if days > 1 else "%H:%M"),
                    "stress_index": pt["thermal_stress_index"],
                }
                for pt in snap["valid_points"][-48:]
            ]
            temperature_trend = [
                {
                    "timestamp": pt["timestamp"].isoformat(),
                    "date_label": pt["timestamp"].strftime("%b %d" if days > 1 else "%H:%M"),
                    "ambient_temperature": pt["ati"],
                    "transformer_temperature": pt["oti"],
                }
                for pt in snap["valid_points"][-48:]
            ]
            return {
                "transformer_id": tx.transformer_code,
                "source": "REPLAY",
                "case_id": snap["case_id"],
                "run_id": snap["run_id"],
                "thermal_stress_level": snap["thermal_stress_level"],
                "stress_index": snap["thermal_stress_index"],
                "summary": {
                    "ambient_temperature": snap["ati"],
                    "transformer_temperature": snap["oti"],
                    "temperature_rise": snap["temperature_rise"],
                    "thermal_stress_index": snap["thermal_stress_index"],
                },
                "trend": trend_points,
                "temperature_trend": temperature_trend,
                "guide": {
                    "low": "0 - 0.33",
                    "moderate": "0.34 - 0.66",
                    "high": "0.67 - 1.00",
                },
            }

    latest = None
    if tx:
        latest = (
            db.query(SensorReading)
            .filter(SensorReading.transformer_id == tx.id)
            .order_by(SensorReading.timestamp.desc())
            .first()
        )

    if not latest:
        raise HTTPException(status_code=404, detail="No telemetry is available for this transformer")

    transformer_temp = latest.temperature
    ambient_temp = latest.ambient_temperature if latest.ambient_temperature is not None else 32.7

    temp_rise = ThermalStressService.calculate_temperature_rise(transformer_temp, ambient_temp)
    stress_index = ThermalStressService.calculate_stress_index(transformer_temp, ambient_temp)
    stress_level = ThermalStressService.get_stress_level(stress_index)

    # Historical trend line
    days = 7 if range == "7 Days" else (1 if range == "24 Hours" else 30)
    now = datetime.utcnow()
    trend_points = []
    
    cutoff = now - timedelta(days=days)
    history = (
        db.query(SensorReading)
        .filter(SensorReading.transformer_id == tx.id, SensorReading.timestamp >= cutoff)
        .order_by(SensorReading.timestamp.asc())
        .all()
    )
    for h in history:
        historical_ambient = h.ambient_temperature if h.ambient_temperature is not None else 32.7
        idx = ThermalStressService.calculate_stress_index(h.temperature, historical_ambient)
        label = h.timestamp.strftime("%b %d" if days > 1 else "%H:%M")
        trend_points.append({"timestamp": h.timestamp.isoformat(), "date_label": label, "stress_index": idx})

    temperature_trend = [
        {
            "timestamp": h.timestamp.isoformat(),
            "date_label": h.timestamp.strftime("%b %d" if days > 1 else "%H:%M"),
            "ambient_temperature": h.ambient_temperature if h.ambient_temperature is not None else 32.7,
            "transformer_temperature": h.temperature,
        }
        for h in history
    ]

    return {
        "transformer_id": tx.transformer_code,
        "source": "LIVE",
        "case_id": None,
        "run_id": None,
        "thermal_stress_level": stress_level,
        "stress_index": stress_index,
        "summary": {
            "ambient_temperature": ambient_temp,
            "transformer_temperature": transformer_temp,
            "temperature_rise": temp_rise,
            "thermal_stress_index": stress_index
        },
        "trend": trend_points,
        "temperature_trend": temperature_trend,
        "guide": {
            "low": "0 - 0.33",
            "moderate": "0.34 - 0.66",
            "high": "0.67 - 1.00"
        }
    }
