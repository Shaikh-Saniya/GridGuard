
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.ml.inference import get_ml_service
from app.modules.maintenance.schemas import MaintenanceResponse
from app.modules.maintenance.service import MaintenanceRecommendationService
from app.modules.telemetry.repository import SensorReadingRepository
from app.modules.thermal_stress.service import ThermalStressService
from app.modules.transformer.repository import TransformerRepository

router = APIRouter(prefix="/maintenance", tags=["Predictive Maintenance"])


@router.get("", response_model=MaintenanceResponse)
def get_predictive_maintenance(
    transformer_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    tx = TransformerRepository(db).get_or_first(transformer_id)
    if not tx:
        raise HTTPException(status_code=404, detail="No transformer is available")

    latest_sensor = SensorReadingRepository(db).latest_for(tx.id)
    if not latest_sensor:
        raise HTTPException(
            status_code=404, detail="No telemetry is available for this transformer"
        )

    temp = latest_sensor.temperature
    ambient = (
        latest_sensor.ambient_temperature
        if latest_sensor.ambient_temperature is not None
        else 32.7
    )
    vib = latest_sensor.vibration
    curr = latest_sensor.current
    volt = latest_sensor.voltage

    pred = get_ml_service().predict(
        {
            "temperature": temp,
            "vibration": vib,
            "current": curr,
            "voltage": volt,
            "ambient_temperature": ambient,
        }
    )

    maint_eval = MaintenanceRecommendationService.evaluate(
        sensor_data={
            "temperature": temp,
            "ambient_temperature": ambient,
            "vibration": vib,
            "current": curr,
            "voltage": volt,
        },
        thermal_stress=ThermalStressService.calculate_stress_index(temp, ambient),
        is_anomaly=pred["is_anomaly"],
        health_score=pred["health_score"],
    )

    risk_score = round(
        min(100.0, max(0.0, (1.0 - (pred["health_score"] / 100.0)) * 100.0)), 0
    )

    return MaintenanceResponse(
        transformer_id=tx.transformer_code,
        timestamp=latest_sensor.timestamp,
        health_score=pred["health_score"],
        anomaly_score=pred["anomaly_score"],
        reconstruction_error=pred["reconstruction_error"],
        risk_category=pred.get("risk_category", "LOW"),
        risk_level=f"{pred.get('risk_category', 'LOW').title()} Risk",
        risk_score=risk_score,
        is_anomaly=pred["is_anomaly"],
        recommended_actions=maint_eval["recommended_actions"],
        reasons=maint_eval["reasons"],
        suggested_timeframe=maint_eval["suggested_timeframe"],
        is_resolved=False,
    )
