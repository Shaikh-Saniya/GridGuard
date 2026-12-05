
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.ml.inference import get_ml_service
from app.modules.anomaly.repository import AnomalyResultRepository
from app.modules.anomaly.schemas import (
    AnomalyHistoryResponse,
    AnomalyResultResponse,
    ReconstructionPoint,
)
from app.modules.telemetry.repository import SensorReadingRepository
from app.modules.transformer.repository import TransformerRepository

router = APIRouter(prefix="/anomaly", tags=["AI Anomaly Detection"])


@router.get("", response_model=AnomalyHistoryResponse)
def get_anomaly_detection_status(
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
    vib = latest_sensor.vibration
    curr = latest_sensor.current
    volt = latest_sensor.voltage

    pred = get_ml_service().predict(
        {
            "temperature": temp,
            "vibration": vib,
            "current": curr,
            "voltage": volt,
            "ambient_temperature": latest_sensor.ambient_temperature,
            "humidity": latest_sensor.humidity,
        }
    )

    curr_res = AnomalyResultResponse(
        transformer_id=tx.transformer_code,
        timestamp=latest_sensor.timestamp,
        anomaly_score=pred["anomaly_score"],
        reconstruction_error=pred["reconstruction_error"],
        threshold=pred["threshold"],
        is_anomaly=pred["is_anomaly"],
        status=pred["status"],
        health_score=pred["health_score"],
        risk_category=pred.get("risk_category", "LOW"),
        temperature_deviation=pred.get("temperature_deviation", 0.0),
        explanation=pred["explanation"],
        raw_features={"temperature": temp, "current": curr, "voltage": volt},
    )

    history_points = []
    for idx, a in enumerate(AnomalyResultRepository(db).recent_for(tx.id, 10), 1):
        history_points.append(
            ReconstructionPoint(
                x=idx,
                timestamp=a.timestamp.strftime("%H:%M"),
                value=a.reconstruction_error,
                is_anomaly=a.is_anomaly,
            )
        )

    return AnomalyHistoryResponse(
        transformer_id=tx.transformer_code,
        current_result=curr_res,
        model_status=pred.get("model_type", "Backend inference"),
        reconstruction_history=history_points,
    )
