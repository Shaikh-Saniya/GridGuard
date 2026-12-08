"""Active replay state resolver for consistent dashboard-wide telemetry and analysis."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.ml.inference import _calculate_scores
from app.modules.dashboard.service import get_health_status
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.incidents.serialization import serialize_incident
from app.modules.replay.models import ReplayEvent, ReplayRun
from app.modules.thermal_stress.service import ThermalStressService

FROZEN_THRESHOLD = 1.2131887987199024
_ACTIVE_REPLAY_STATUSES = ("RUNNING", "PAUSED", "STEPPING")
# A failed or abandoned attempt is not a completed session. Only sessions that
# reached a terminal success state may remain the dashboard-wide replay source.
_FALLBACK_REPLAY_STATUSES = ("COMPLETED", "STOPPED")

_FEATURE_DISPLAY_NAMES = {
    "ATI": "Ambient Temperature",
    "OTI": "Oil Temperature",
    "OTI_ATI_DIFF": "Temperature Deviation",
    "CURRENT_AGG": "Load Current",
    "VOLTAGE_AGG": "Line Voltage",
}

_RULE_NAMES = {
    "L1_ATI_HIGH": "Ambient Temperature High",
    "L1_OTI_WARNING": "Oil Temperature Warning/Critical",
    "L1_DIFF_HIGH": "Oil-to-Ambient Temperature Rise High",
    "L1_CURRENT_HIGH": "Aggregated Current High",
    "L1_VOLTAGE_LOW": "Aggregated Voltage Low",
    "L1_VOLTAGE_HIGH": "Aggregated Voltage High",
}


def _is_finite(value: Any) -> bool:
    if value is None:
        return False
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _parse_dt(raw: str | datetime | None, fallback: datetime | None = None) -> datetime:
    if isinstance(raw, datetime):
        return raw.replace(tzinfo=None) if raw.tzinfo else raw
    if isinstance(raw, str) and raw.strip():
        try:
            dt = datetime.fromisoformat(raw.strip())
            return dt.replace(tzinfo=None) if dt.tzinfo else dt
        except ValueError:
            pass
    if fallback is not None:
        return fallback.replace(tzinfo=None) if fallback.tzinfo else fallback
    return datetime.utcnow()


def is_primary_replay_target(db: Session, transformer_id: str | None) -> bool:
    """Return True when the requested asset maps to the primary Transformer replay target."""
    if transformer_id in (None, "", "TX-101", "T1"):
        return True
    from app.modules.transformer.models import Transformer

    tx = (
        db.query(Transformer)
        .filter(
            (Transformer.id == transformer_id)
            | (Transformer.transformer_code == transformer_id)
        )
        .first()
    )
    return bool(tx and tx.transformer_code in ("TX-101", "T1"))


def get_active_replay_run(db: Session, device_id: str = "T1") -> ReplayRun | None:
    """Return the active replay run for ``device_id``, or its most recent completed/stopped run."""
    active = (
        db.query(ReplayRun)
        .filter(
            ReplayRun.device_id == device_id,
            ReplayRun.status.in_(_ACTIVE_REPLAY_STATUSES),
        )
        .order_by(ReplayRun.started_at.desc(), ReplayRun.created_at.desc())
        .first()
    )
    if active is not None:
        return active

    return (
        db.query(ReplayRun)
        .filter(
            ReplayRun.device_id == device_id,
            ReplayRun.status.in_(_FALLBACK_REPLAY_STATUSES),
            ReplayRun.processed_readings > 0,
        )
        .order_by(
            ReplayRun.completed_at.desc().nullslast(),
            ReplayRun.started_at.desc(),
            ReplayRun.created_at.desc(),
        )
        .first()
    )


def _dominant_signal_from_l2(layer2: dict[str, Any]) -> str:
    feature_errors = layer2.get("feature_errors")
    if isinstance(feature_errors, dict) and feature_errors:
        valid_items = [(k, float(v)) for k, v in feature_errors.items() if _is_finite(v)]
        if valid_items:
            top_key = max(valid_items, key=lambda item: item[1])[0]
            return _FEATURE_DISPLAY_NAMES.get(top_key, top_key)
    triggered = layer2.get("triggered_features")
    if isinstance(triggered, list) and triggered:
        return _FEATURE_DISPLAY_NAMES.get(str(triggered[0]), str(triggered[0]))
    return "Temperature Deviation"


def _compute_combined_health(
    *,
    l2_score: float | None,
    l2_threshold: float,
    l2_is_anomaly: bool,
    thermal_stress: float,
    active_l1_alerts: list[dict[str, Any]],
    active_incidents: list[dict[str, Any]],
) -> dict[str, Any]:
    """Combine frozen Layer 2 scores with Layer 1/3 severity and thermal stress."""
    if l2_score is not None and l2_threshold > 0:
        scores = _calculate_scores(l2_score, l2_threshold)
        health_score = float(scores["health_score"])
        anomaly_score = float(scores["anomaly_score"])
        risk_category = str(scores["risk_category"])
        is_anomaly = bool(l2_is_anomaly or scores["is_anomaly"])
    else:
        # Warm-up / no Layer 2 score yet: derive baseline from thermal stress and Layer 1/3.
        health_score = round(max(40.0, 100.0 - (thermal_stress * 30.0)), 1)
        anomaly_score = round(min(0.35, thermal_stress * 0.35), 4)
        risk_category = "LOW" if health_score >= 80 else "MEDIUM"
        is_anomaly = False

    severities: set[str] = set()
    for alert in active_l1_alerts:
        if str(alert.get("status", "")).upper() in ("ACTIVE", "STALE", "RECOVERING"):
            sev = str(alert.get("current_severity") or alert.get("severity") or "WARNING").upper()
            severities.add(sev)
    for inc in active_incidents:
        if str(inc.get("status", "")).upper() != "CLOSED":
            severities.add(str(inc.get("current_severity") or inc.get("severity") or "WARNING").upper())

    if "CRITICAL" in severities:
        health_score = min(health_score, 25.0)
    elif "WARNING" in severities or "HIGH" in severities:
        health_score = min(health_score, 55.0)

    if thermal_stress >= 0.67:
        health_score = min(health_score, 58.0)
    elif thermal_stress >= 0.34:
        health_score = min(health_score, 78.0)

    health_score = round(min(100.0, max(0.0, health_score)), 1)
    risk_score = round(min(100.0, max(0.0, 100.0 - health_score)), 0)

    if health_score < 30.0:
        risk_category = "CRITICAL"
    elif health_score < 60.0:
        risk_category = "HIGH"
    elif health_score < 75.0:
        risk_category = "MEDIUM"
    else:
        risk_category = "LOW"

    return {
        "health_score": health_score,
        "risk_score": risk_score,
        "risk_category": risk_category,
        "status": get_health_status(health_score),
        "anomaly_score": anomaly_score,
        "is_anomaly": is_anomaly,
    }


def build_replay_snapshot(db: Session, run: ReplayRun) -> dict[str, Any]:
    """Assemble the complete, consistent state for a ReplayRun across all dashboard modules."""
    events = (
        db.query(ReplayEvent)
        .filter(ReplayEvent.run_id == run.run_id)
        .order_by(ReplayEvent.seq.asc())
        .all()
    )

    demo_run_id = f"{run.run_id}:attempt:{run.attempt}"
    incidents_orm = (
        db.query(UnifiedIncident)
        .filter(UnifiedIncident.demo_run_id == demo_run_id)
        .order_by(UnifiedIncident.first_detected_at_utc.desc())
        .all()
    )
    serialized_incidents = [serialize_incident(db, inc) for inc in incidents_orm]
    active_incidents = [inc for inc in serialized_incidents if inc["status"] != "CLOSED"]

    valid_points: list[dict[str, Any]] = []
    scored_l2_points: list[dict[str, Any]] = []
    latest_l1_evaluations: dict[str, dict[str, Any]] = {}
    latest_l1_alerts_by_id: dict[str, dict[str, Any]] = {}
    latest_l1_timestamp: str | None = None
    all_l1_alert_events: dict[str, dict[str, Any]] = {}

    for ev in events:
        payload = ev.payload or {}
        src = payload.get("source_values") or {}
        l1 = payload.get("layer1") or {}
        l2 = payload.get("layer2") or {}
        dt = _parse_dt(ev.source_timestamp, ev.processed_at)

        evals = l1.get("evaluations")
        if isinstance(evals, list) and evals:
            latest_l1_timestamp = ev.source_timestamp or dt.isoformat()
            for item in evals:
                if item.get("rule_id"):
                    latest_l1_evaluations[str(item["rule_id"])] = item

        for alert in l1.get("alerts") or []:
            aid = str(alert.get("alert_id") or f"{alert.get('rule_id')}_{ev.seq}")
            latest_l1_alerts_by_id[aid] = alert
            all_l1_alert_events[aid] = {
                **alert,
                "snapshot_timestamp": dt,
            }

        ati = float(src["ATI"]) if _is_finite(src.get("ATI")) else None
        oti = float(src["OTI"]) if _is_finite(src.get("OTI")) else None
        curr = float(src["CURRENT_AGG"]) if _is_finite(src.get("CURRENT_AGG")) else None
        volt = float(src["VOLTAGE_AGG"]) if _is_finite(src.get("VOLTAGE_AGG")) else None
        diff = (
            float(src["OTI_ATI_DIFF"])
            if _is_finite(src.get("OTI_ATI_DIFF"))
            else (round(oti - ati, 2) if oti is not None and ati is not None else None)
        )

        if ati is not None and oti is not None and curr is not None and volt is not None:
            stress = ThermalStressService.calculate_stress_index(oti, ati)
            l2_score = float(l2["overall_score"]) if _is_finite(l2.get("overall_score")) else None
            l2_thresh = float(l2["threshold"]) if _is_finite(l2.get("threshold")) else FROZEN_THRESHOLD
            l2_anom = bool(
                (l2_score is not None and l2_score > l2_thresh)
                or (l2.get("detail") or {}).get("event_confirmed")
                or l2.get("anomaly_status") in ("exceedance_pending_confirmation", "event_active")
            )
            pt_scores = _compute_combined_health(
                l2_score=l2_score,
                l2_threshold=l2_thresh,
                l2_is_anomaly=l2_anom,
                thermal_stress=stress,
                active_l1_alerts=l1.get("alerts") or [],
                active_incidents=[],
            )
            point = {
                "seq": ev.seq,
                "timestamp": dt,
                "source_timestamp": ev.source_timestamp or dt.isoformat(),
                "ati": ati,
                "oti": oti,
                "diff": diff,
                "current": curr,
                "voltage": volt,
                "thermal_stress_index": stress,
                "thermal_stress_level": ThermalStressService.get_stress_level(stress),
                "temperature_rise": ThermalStressService.calculate_temperature_rise(oti, ati),
                "layer2": l2,
                "layer2_score": l2_score,
                "layer2_threshold": l2_thresh,
                "layer2_is_anomaly": l2_anom,
                "dominant_signal": _dominant_signal_from_l2(l2),
                **pt_scores,
            }
            valid_points.append(point)
            if l2.get("inference_status") == "ok" and l2_score is not None:
                scored_l2_points.append(point)

    latest_valid = valid_points[-1] if valid_points else None
    latest_l2_point = scored_l2_points[-1] if scored_l2_points else None

    ati = latest_valid["ati"] if latest_valid else 25.0
    oti = latest_valid["oti"] if latest_valid else 25.0
    curr = latest_valid["current"] if latest_valid else 0.0
    volt = latest_valid["voltage"] if latest_valid else 230.0
    diff = latest_valid["diff"] if latest_valid else 0.0
    temp_rise = ThermalStressService.calculate_temperature_rise(oti, ati)
    stress_index = ThermalStressService.calculate_stress_index(oti, ati)
    stress_level = ThermalStressService.get_stress_level(stress_index)
    latest_ts = latest_valid["timestamp"] if latest_valid else _parse_dt(run.current_source_timestamp, run.started_at)

    l2_payload = (
        latest_l2_point["layer2"]
        if latest_l2_point
        else (events[-1].payload.get("layer2") if events and events[-1].payload else {})
    ) or {}
    l2_score = latest_l2_point["layer2_score"] if latest_l2_point else None
    l2_threshold = float(l2_payload.get("threshold") or FROZEN_THRESHOLD)
    l2_anom = bool(latest_l2_point["layer2_is_anomaly"]) if latest_l2_point else False
    dominant_signal = _dominant_signal_from_l2(l2_payload)

    active_l1_alerts = [
        a for a in latest_l1_alerts_by_id.values()
        if str(a.get("status", "")).upper() in ("ACTIVE", "STALE", "RECOVERING")
    ]
    combined = _compute_combined_health(
        l2_score=l2_score,
        l2_threshold=l2_threshold,
        l2_is_anomaly=l2_anom,
        thermal_stress=stress_index,
        active_l1_alerts=active_l1_alerts,
        active_incidents=active_incidents,
    )

    if l2_score is not None:
        ratio = l2_score / l2_threshold if l2_threshold > 0 else 0.0
        if l2_anom:
            explanation = (
                f"Frozen 5-feature LSTM-VAE ({run.case_id}): Reconstruction Error {l2_score:.4f} "
                f"exceeds threshold {l2_threshold:.4f} (ratio {ratio:.2f}). "
                f"Dominant signal: {dominant_signal}."
            )
        else:
            explanation = (
                f"Frozen 5-feature LSTM-VAE ({run.case_id}): Reconstruction Error {l2_score:.4f} "
                f"is within threshold {l2_threshold:.4f} (ratio {ratio:.2f})."
            )
    else:
        explanation = (
            f"Frozen 5-feature LSTM-VAE ({run.case_id}): {l2_payload.get('inference_status', 'warming_up')} "
            f"({len(valid_points)}/96 valid sequence readings)."
        )

    return {
        "run": run,
        "case_id": run.case_id,
        "run_id": run.run_id,
        "demo_run_id": demo_run_id,
        "replay_status": run.status,
        "processed_readings": run.processed_readings,
        "total_readings": run.total_readings,
        "valid_readings": run.valid_readings,
        "invalid_readings": run.invalid_readings,
        "timestamp": latest_ts,
        "oti": oti,
        "ati": ati,
        "diff": diff,
        "current": curr,
        "voltage": volt,
        "temperature_rise": temp_rise,
        "thermal_stress_index": stress_index,
        "thermal_stress_level": stress_level,
        "layer2_payload": l2_payload,
        "layer2_score": l2_score,
        "layer2_threshold": round(l2_threshold, 4),
        "layer2_status": (
            (l2_payload.get("detail") or {}).get("event_state")
            or l2_payload.get("anomaly_status")
            or l2_payload.get("inference_status")
            or "NO_INFERENCE"
        ),
        "dominant_signal": dominant_signal,
        "explanation": explanation,
        "valid_points": valid_points,
        "scored_l2_points": scored_l2_points,
        "latest_l1_evaluations": latest_l1_evaluations,
        "latest_l1_timestamp": latest_l1_timestamp,
        "active_l1_alerts": active_l1_alerts,
        "all_l1_alert_events": list(all_l1_alert_events.values()),
        "active_incidents": active_incidents,
        "recent_incidents": serialized_incidents,
        **combined,
    }


def synthesize_replay_alerts(snapshot: dict[str, Any], transformer_code: str = "TX-101") -> list[dict[str, Any]]:
    """Build operator-facing alert objects from the active replay's Layer 1 & Layer 3 outputs."""
    alerts: list[dict[str, Any]] = []
    seen_keys: set[str] = set()

    for alert in snapshot.get("all_l1_alert_events") or []:
        rule_id = str(alert.get("rule_id") or "L1_RULE")
        aid = str(alert.get("alert_id") or f"replay_{snapshot['run_id']}_{rule_id}")
        if aid in seen_keys:
            continue
        seen_keys.add(aid)
        sev_raw = str(alert.get("max_severity") or alert.get("current_severity") or "WARNING").upper()
        severity = "CRITICAL" if sev_raw == "CRITICAL" else "HIGH" if sev_raw == "HIGH" else "WARNING"
        status_raw = str(alert.get("status") or "ACTIVE").upper()
        acknowledged = status_raw == "CLOSED"
        ts = alert.get("snapshot_timestamp") or snapshot["timestamp"]
        alerts.append(
            {
                "id": aid,
                "transformer_id": transformer_code,
                "alert_type": rule_id,
                "severity": severity,
                "title": f"[{snapshot['case_id']}] {_RULE_NAMES.get(rule_id, rule_id)}",
                "message": (
                    f"Layer 1 rule {rule_id} triggered ({status_raw}). "
                    f"Peak value: {alert.get('peak_value', 'N/A')}."
                ),
                "timestamp": ts,
                "acknowledged": acknowledged,
            }
        )

    for inc in snapshot.get("recent_incidents") or []:
        iid = str(inc["incident_id"])
        if iid in seen_keys:
            continue
        seen_keys.add(iid)
        sev = str(inc.get("current_severity") or inc.get("severity") or "WARNING").upper()
        acknowledged = str(inc.get("status") or "").upper() == "CLOSED"
        ts = _parse_dt(inc.get("last_updated") or inc.get("first_triggered"), snapshot["timestamp"])
        alerts.append(
            {
                "id": iid,
                "transformer_id": transformer_code,
                "alert_type": "LAYER3_INCIDENT",
                "severity": sev,
                "title": f"[{snapshot['case_id']}] Layer 3 Unified Incident ({sev})",
                "message": f"Incident {iid} is {inc.get('status')} (max severity {inc.get('max_severity', sev)}).",
                "timestamp": ts,
                "acknowledged": acknowledged,
            }
        )

    alerts.sort(key=lambda item: item["timestamp"], reverse=True)
    return alerts
