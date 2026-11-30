from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from typing import List, Optional
from app.core.database import get_db
from app.models.transformer import Transformer
from app.models.sensor_reading import SensorReading
from app.models.health_score import HealthScore
from app.models.alert import Alert
from app.services.ml_service import get_ml_service
from app.services.health_status_service import get_health_status
from app.services.thermal_stress_service import ThermalStressService
from app.schemas.dashboard import DashboardSummaryResponse, HealthTrendPoint

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])

@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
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

    # Get latest sensor reading
    latest_reading = (
        db.query(SensorReading)
        .filter(SensorReading.transformer_id == tx.id)
        .order_by(SensorReading.timestamp.desc())
        .first()
    )
    if not latest_reading:
        raise HTTPException(status_code=404, detail="No telemetry is available for this transformer")

    temp = latest_reading.temperature
    vib = latest_reading.vibration
    curr = latest_reading.current
    hum = latest_reading.humidity
    volt = latest_reading.voltage
    ambient = latest_reading.ambient_temperature if latest_reading.ambient_temperature is not None else 32.7
    thermal_stress_index = ThermalStressService.calculate_stress_index(temp, ambient)
    thermal_stress_level = ThermalStressService.get_stress_level(thermal_stress_index)

    # Execute ML inference adapter
    ml_service = get_ml_service()
    pred = ml_service.predict({
        "temperature": temp,
        "vibration": vib,
        "current": curr,
        "voltage": volt,
        "ambient_temperature": ambient
    })

    # Count active alerts
    alerts_count = (
        db.query(Alert)
        .filter(Alert.transformer_id == tx.id, Alert.acknowledged == False)
        .count()
    )

    # Build health trend based on range cutoff
    days = 7
    if range == "24 Hours":
        days = 1
    elif range == "30 Days":
        days = 30
    elif range == "90 Days":
        days = 90

    cutoff = datetime.utcnow() - timedelta(days=days)
    health_history = (
        db.query(HealthScore)
        .filter(HealthScore.transformer_id == tx.id, HealthScore.timestamp >= cutoff)
        .order_by(HealthScore.timestamp.asc())
        .all()
    )

    trend_points = []
    if health_history:
        for h in health_history:
            label = h.timestamp.strftime("%b %d" if days > 1 else "%H:%M")
            trend_points.append(HealthTrendPoint(
                timestamp=h.timestamp.isoformat(),
                date_label=label,
                health_score=h.health_score
            ))

    trend_timestamp = latest_reading.timestamp if latest_reading else datetime.utcnow()
    current_point_timestamp = trend_timestamp.isoformat()
    if trend_points and trend_points[-1].timestamp == current_point_timestamp:
        trend_points[-1].health_score = pred["health_score"]
    else:
        trend_points.append(HealthTrendPoint(
            timestamp=current_point_timestamp,
            date_label=trend_timestamp.strftime("%b %d" if days > 1 else "%H:%M"),
            health_score=pred["health_score"]
        ))

    last_up = latest_reading.timestamp.strftime("%I:%M %p\n%b %d, %Y")

    return DashboardSummaryResponse(
        transformer_id=tx.transformer_code,
        transformer_name=tx.name,
        status=get_health_status(pred["health_score"]),
        health_score=pred["health_score"],
        risk_category=pred.get("risk_category", "LOW"),
        anomaly_score=pred["anomaly_score"],
        reconstruction_error=pred["reconstruction_error"],
        is_anomaly=pred["is_anomaly"],
        last_updated=last_up,
        temperature=temp,
        vibration=vib,
        load_current=curr,
        humidity=hum,
        voltage=volt,
        thermal_stress_index=thermal_stress_index,
        thermal_stress_level=thermal_stress_level,
        health_trend=trend_points,
        active_alerts_count=alerts_count
    )
