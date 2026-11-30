from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Optional
from datetime import datetime, timedelta
from app.core.database import get_db
from app.models.transformer import Transformer
from app.models.sensor_reading import SensorReading
from app.models.anomaly_result import AnomalyResult
from app.services.ml_service import get_ml_service
from app.schemas.anomaly import AnomalyHistoryResponse, AnomalyResultResponse, ReconstructionPoint

router = APIRouter(prefix="/anomaly", tags=["AI Anomaly Detection"])

@router.get("", response_model=AnomalyHistoryResponse)
def get_anomaly_detection_status(
    transformer_id: Optional[str] = Query(default=None),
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

    # Get latest sensor reading to invoke ML inference service
    latest_sensor = None
    if tx:
        latest_sensor = (
            db.query(SensorReading)
            .filter(SensorReading.transformer_id == tx.id)
            .order_by(SensorReading.timestamp.desc())
            .first()
        )
    if not latest_sensor:
        raise HTTPException(status_code=404, detail="No telemetry is available for this transformer")

    temp = latest_sensor.temperature
    vib = latest_sensor.vibration
    curr = latest_sensor.current
    volt = latest_sensor.voltage

    # Run the configured inference path, which may be the backend heuristic fallback.
    ml_service = get_ml_service()
    pred = ml_service.predict({
        "temperature": temp,
        "vibration": vib,
        "current": curr,
        "voltage": volt,
        "ambient_temperature": latest_sensor.ambient_temperature,
        "humidity": latest_sensor.humidity
    })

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
        raw_features={"temperature": temp, "current": curr, "voltage": volt}
    )

    # Historical reconstruction error scatter plot points from stored DB anomaly results
    history_points = []
    if tx:
        db_anomalies = (
            db.query(AnomalyResult)
            .filter(AnomalyResult.transformer_id == tx.id)
            .order_by(AnomalyResult.timestamp.asc())
            .limit(10)
            .all()
        )
        for idx, a in enumerate(db_anomalies, 1):
            history_points.append(ReconstructionPoint(
                x=idx,
                timestamp=a.timestamp.strftime("%H:%M"),
                value=a.reconstruction_error,
                is_anomaly=a.is_anomaly
            ))

    return AnomalyHistoryResponse(
        transformer_id=tx.transformer_code,
        current_result=curr_res,
        model_status=pred.get("model_type", "Backend inference"),
        reconstruction_history=history_points
    )
