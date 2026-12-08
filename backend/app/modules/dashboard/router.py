from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.ml.frozen_summary import FROZEN_THRESHOLD
from app.ml.inference import _calculate_scores
from app.modules.alerts.repository import AlertRepository
from app.modules.anomaly.repository import AnomalyResultRepository
from app.modules.dashboard.repository import HealthScoreRepository
from app.modules.dashboard.schemas import DashboardSummaryResponse, HealthTrendPoint
from app.modules.dashboard.service import get_health_status
from app.modules.replay.active_state import (
    build_replay_snapshot,
    get_active_replay_run,
    is_primary_replay_target,
    synthesize_replay_alerts,
)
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

    days = {"24 Hours": 1, "7 Days": 7, "30 Days": 30, "90 Days": 90}.get(range, 7)

    if is_primary_replay_target(db, transformer_id):
        replay_run = get_active_replay_run(db)
        if replay_run is not None:
            snap = build_replay_snapshot(db, replay_run)
            replay_alerts = synthesize_replay_alerts(snap, tx.transformer_code)
            active_alerts_count = sum(1 for a in replay_alerts if not a["acknowledged"])
            trend_points = [
                HealthTrendPoint(
                    timestamp=pt["timestamp"].isoformat(),
                    date_label=pt["timestamp"].strftime("%b %d" if days > 1 else "%H:%M"),
                    health_score=pt["health_score"],
                )
                for pt in snap["valid_points"][-40:]
            ]
            last_up = snap["timestamp"].strftime("%I:%M %p\n%b %d, %Y")
            return DashboardSummaryResponse(
                transformer_id=tx.transformer_code,
                transformer_name=f"{tx.name} ({snap['case_id']})",
                status=snap["status"],
                health_score=snap["health_score"],
                risk_category=snap["risk_category"],
                anomaly_score=snap["anomaly_score"],
                reconstruction_error=snap["layer2_score"] or 0.0,
                is_anomaly=snap["is_anomaly"],
                last_updated=last_up,
                temperature=snap["oti"],
                vibration=0.0,
                load_current=snap["current"],
                humidity=0.0,
                voltage=snap["voltage"],
                thermal_stress_index=snap["thermal_stress_index"],
                thermal_stress_level=snap["thermal_stress_level"],
                health_trend=trend_points,
                active_alerts_count=active_alerts_count,
            )

    latest_reading = SensorReadingRepository(db).latest_for(tx.id)
    if not latest_reading:
        raise HTTPException(
            status_code=404, detail="No telemetry is available for this transformer"
        )

    latest_result = AnomalyResultRepository(db).latest_for(tx.id)
    if latest_result is None:
        raise HTTPException(
            status_code=404, detail="No anomaly result is available for this transformer"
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

    scores = _calculate_scores(
        float(latest_result.reconstruction_error),
        float(latest_result.threshold or FROZEN_THRESHOLD),
    )
    health_score = float(scores["health_score"])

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
        trend_points[-1].health_score = health_score
    else:
        trend_points.append(
            HealthTrendPoint(
                timestamp=current_point_timestamp,
                date_label=trend_timestamp.strftime("%b %d" if days > 1 else "%H:%M"),
                health_score=health_score,
            )
        )

    last_up = latest_reading.timestamp.strftime("%I:%M %p\n%b %d, %Y")

    return DashboardSummaryResponse(
        transformer_id=tx.transformer_code,
        transformer_name=tx.name,
        status=get_health_status(health_score),
        health_score=health_score,
        risk_category=scores["risk_category"],
        anomaly_score=latest_result.anomaly_score,
        reconstruction_error=latest_result.reconstruction_error,
        is_anomaly=latest_result.is_anomaly,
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
