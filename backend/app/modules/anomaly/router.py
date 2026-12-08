
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.ml.frozen_summary import FROZEN_THRESHOLD
from app.ml.inference import _calculate_scores
from app.modules.anomaly.repository import AnomalyResultRepository
from app.modules.anomaly.schemas import (
    AnomalyHistoryResponse,
    AnomalyResultResponse,
    ReconstructionPoint,
)
from app.modules.replay.active_state import (
    build_replay_snapshot,
    get_active_replay_run,
    is_primary_replay_target,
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

    if is_primary_replay_target(db, transformer_id):
        replay_run = get_active_replay_run(db)
        if replay_run is not None:
            snap = build_replay_snapshot(db, replay_run)
            curr_res = AnomalyResultResponse(
                transformer_id=tx.transformer_code,
                timestamp=snap["timestamp"],
                anomaly_score=snap["anomaly_score"],
                reconstruction_error=snap["layer2_score"] if snap["layer2_score"] is not None else 0.0,
                threshold=snap["layer2_threshold"],
                is_anomaly=snap["is_anomaly"],
                status=snap["layer2_status"],
                health_score=snap["health_score"],
                risk_category=snap["risk_category"],
                temperature_deviation=snap["diff"] if snap["diff"] is not None else 0.0,
                explanation=snap["explanation"],
                raw_features={
                    "temperature": snap["oti"],
                    "ambient_temperature": snap["ati"],
                    "current": snap["current"],
                    "voltage": snap["voltage"],
                },
            )
            history_points = [
                ReconstructionPoint(
                    x=idx,
                    timestamp=pt["timestamp"].strftime("%H:%M"),
                    value=pt["layer2_score"],
                    is_anomaly=pt["layer2_is_anomaly"],
                )
                for idx, pt in enumerate(snap["scored_l2_points"][-48:], 1)
            ]
            return AnomalyHistoryResponse(
                transformer_id=tx.transformer_code,
                current_result=curr_res,
                model_status=f"Frozen 5-Feature LSTM-VAE ({snap['case_id']})",
                reconstruction_history=history_points,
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

    scores = _calculate_scores(
        float(latest_result.reconstruction_error),
        float(latest_result.threshold or FROZEN_THRESHOLD),
    )
    raw = latest_result.raw_features or {}
    temperature = raw.get("temperature")
    ambient = raw.get("ambient_temperature")
    try:
        temperature_deviation = (
            float(temperature) - float(ambient)
            if temperature is not None and ambient is not None
            else 0.0
        )
    except (TypeError, ValueError):
        temperature_deviation = 0.0

    curr_res = AnomalyResultResponse(
        id=latest_result.id,
        transformer_id=tx.transformer_code,
        timestamp=latest_result.timestamp,
        anomaly_score=latest_result.anomaly_score,
        reconstruction_error=latest_result.reconstruction_error,
        threshold=float(latest_result.threshold or FROZEN_THRESHOLD),
        is_anomaly=latest_result.is_anomaly,
        status=latest_result.status,
        health_score=scores["health_score"],
        risk_category=scores["risk_category"],
        temperature_deviation=round(temperature_deviation, 2),
        explanation=latest_result.explanation,
        raw_features=raw or None,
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
        model_status="Frozen phase2_selected LSTM-VAE (live)",
        reconstruction_history=history_points,
    )
