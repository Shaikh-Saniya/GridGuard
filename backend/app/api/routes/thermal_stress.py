from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from typing import Optional, List
from app.core.database import get_db
from app.models.transformer import Transformer
from app.models.sensor_reading import SensorReading
from app.services.thermal_stress_service import ThermalStressService

router = APIRouter(prefix="/thermal-stress", tags=["Thermal Stress Analysis"])

@router.get("")
def get_thermal_stress_analysis(
    transformer_id: Optional[str] = Query(default=None),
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

    return {
        "transformer_id": tx.transformer_code,
        "thermal_stress_level": stress_level,
        "stress_index": stress_index,
        "summary": {
            "ambient_temperature": ambient_temp,
            "transformer_temperature": transformer_temp,
            "temperature_rise": temp_rise,
            "thermal_stress_index": stress_index
        },
        "trend": trend_points,
        "guide": {
            "low": "0 - 0.33",
            "moderate": "0.34 - 0.66",
            "high": "0.67 - 1.00"
        }
    }
