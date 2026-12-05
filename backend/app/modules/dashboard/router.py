from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.ml.inference import get_ml_service
from app.modules.alerts.repository import AlertRepository
from app.modules.dashboard.repository import HealthScoreRepository
from app.modules.dashboard.schemas import DashboardSummaryResponse, HealthTrendPoint
from app.modules.dashboard.service import get_health_status
from app.modules.telemetry.repository import SensorReadingRepository
from app.modules.thermal_stress.service import ThermalStressService
from app.modules.transformer.repository import TransformerRepository

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    transformer_id: str | None = Query(default=None),
    range: str = Query(default="7 Days"),
    db: Session = Depends(get_db),
):
    tx = TransformerRepository(db).get_or_first(transformer_id)
    if not tx:
        raise HTTPException(status_code=404, detail="No transformer is available")

    latest_reading = SensorReadingRepository(db).latest_for(tx.id)
    if not latest_reading:
        raise HTTPException(
            status_code=404, detail="No telemetry is available for this transformer"
        )

    temp = latest_reading.temperature
    vib = latest_reading.vibration
    curr = latest_reading.current
    hum = latest_reading.humidity
    volt = latest_reading.voltage
    ambient = (
        latest_reading.ambient_temperature
        if latest_reading.ambient_temperature is not None
        else 32.7
    )
    thermal_stress_index = ThermalStressService.calculate_stress_index(temp, ambient)
    thermal_stress_level = ThermalStressService.get_stress_level(thermal_stress_index)

    pred = get_ml_service().predict(
        {
            "temperature": temp,
            "vibration": vib,
            "current": curr,
            "voltage": volt,
            "ambient_temperature": ambient,
        }
    )

    alerts_count = AlertRepository(db).count_active(tx.id)

    days = {"24 Hours": 1, "7 Days": 7, "30 Days": 30, "90 Days": 90}.get(range, 7)
    cutoff = datetime.utcnow() - timedelta(days=days)
    health_history = HealthScoreRepository(db).history_since(tx.id, cutoff)

    trend_points = []
    for h in health_history:
        label = h.timestamp.strftime("%b %d" if days > 1 else "%H:%M")
        trend_points.append(
            HealthTrendPoint(
                timestamp=h.timestamp.isoformat(),
                date_label=label,
                health_score=h.health_score,
            )
        )

    trend_timestamp = latest_reading.timestamp
    current_point_timestamp = trend_timestamp.isoformat()
    if trend_points and trend_points[-1].timestamp == current_point_timestamp:
        trend_points[-1].health_score = pred["health_score"]
    else:
        trend_points.append(
            HealthTrendPoint(
                timestamp=current_point_timestamp,
                date_label=trend_timestamp.strftime("%b %d" if days > 1 else "%H:%M"),
                health_score=pred["health_score"],
            )
        )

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
        active_alerts_count=alerts_count,
    )
