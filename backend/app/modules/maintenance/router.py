
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.ml.frozen_summary import FROZEN_THRESHOLD
from app.ml.inference import _calculate_scores
from app.modules.anomaly.repository import AnomalyResultRepository
from app.modules.maintenance.schemas import MaintenanceResponse
from app.modules.maintenance.service import MaintenanceRecommendationService
from app.modules.replay.active_state import (
    build_replay_snapshot,
    get_active_replay_run,
    is_primary_replay_target,
)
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

    if is_primary_replay_target(db, transformer_id):
        replay_run = get_active_replay_run(db)
        if replay_run is not None:
            snap = build_replay_snapshot(db, replay_run)
            maint_eval = MaintenanceRecommendationService.evaluate(
                sensor_data={
                    "temperature": snap["oti"],
                    "ambient_temperature": snap["ati"],
                    "vibration": 0.0,
                    "current": snap["current"],
                    "voltage": snap["voltage"],
                },
                thermal_stress=snap["thermal_stress_index"],
                is_anomaly=snap["is_anomaly"],
                health_score=snap["health_score"],
                reconstruction_error=snap["layer2_score"],
                threshold=snap["layer2_threshold"],
                dominant_signal=snap["dominant_signal"],
                enso_active=snap["ati"] >= 35.0,
            )
            return MaintenanceResponse(
                transformer_id=tx.transformer_code,
                timestamp=snap["timestamp"],
                health_score=snap["health_score"],
                anomaly_score=snap["anomaly_score"],
                reconstruction_error=snap["layer2_score"] if snap["layer2_score"] is not None else 0.0,
                risk_category=maint_eval["risk_category"],
                risk_level=maint_eval["risk_level"],
                risk_score=snap["risk_score"],
                is_anomaly=snap["is_anomaly"],
                recommended_actions=maint_eval["recommended_actions"],
                reasons=maint_eval["reasons"],
                suggested_timeframe=maint_eval["suggested_timeframe"],
                is_resolved=False,
            )

    latest_sensor = SensorReadingRepository(db).latest_for(tx.id)
    if not latest_sensor:
        raise HTTPException(
            status_code=404, detail="No telemetry is available for this transformer"
        )

    latest_result = AnomalyResultRepository(db).latest_for(tx.id)
    if latest_result is None:
        raise HTTPException(
            status_code=404, detail="No anomaly result is available for this transformer"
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

    scores = _calculate_scores(
        float(latest_result.reconstruction_error),
        float(latest_result.threshold or FROZEN_THRESHOLD),
    )
    health_score = float(scores["health_score"])
    raw_features = latest_result.raw_features or {}
    dominant_signal = str(
        raw_features.get("dominant_signal") or "Temperature Deviation"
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
        is_anomaly=latest_result.is_anomaly,
        health_score=health_score,
        reconstruction_error=latest_result.reconstruction_error,
        threshold=float(latest_result.threshold or FROZEN_THRESHOLD),
        dominant_signal=dominant_signal,
        enso_active=ambient >= 35.0,
    )

    risk_score = round(min(100.0, max(0.0, (1.0 - (health_score / 100.0)) * 100.0)), 0)

    return MaintenanceResponse(
        transformer_id=tx.transformer_code,
        timestamp=latest_sensor.timestamp,
        health_score=health_score,
        anomaly_score=latest_result.anomaly_score,
        reconstruction_error=latest_result.reconstruction_error,
        risk_category=scores["risk_category"],
        risk_level=f"{scores['risk_category'].title()} Risk",
        risk_score=risk_score,
        is_anomaly=latest_result.is_anomaly,
        recommended_actions=maint_eval["recommended_actions"],
        reasons=maint_eval["reasons"],
        suggested_timeframe=maint_eval["suggested_timeframe"],
        is_resolved=False,
    )
