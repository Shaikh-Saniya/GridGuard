"""Transformer monitoring API for rule status, frozen AI status and incidents."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.incidents.models.incident_severity_history import (
    IncidentSeverityHistory,
)
from app.modules.incidents.models.incident_source_link import IncidentSourceLink
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.telemetry.models import SensorReading
from app.modules.transformer.models import Transformer


router = APIRouter(prefix="/transformer", tags=["Transformer Monitoring"])

REPO_ROOT = Path(__file__).resolve().parents[4]
MODEL_PATH = REPO_ROOT / "ml" / "conditional_lstm_vae" / "artifacts" / "models" / "lstm_vae_best.pt"
SCALER_PATH = (
    REPO_ROOT
    / "ml"
    / "conditional_lstm_vae"
    / "layer2"
    / "gridguard_layer2"
    / "backend"
    / "data"
    / "processed"
    / "model_ready"
    / "scaler.json"
)
THRESHOLD_PATH = (
    REPO_ROOT
    / "ml"
    / "conditional_lstm_vae"
    / "artifacts"
    / "evaluation"
    / "selected_threshold.json"
)
DEMO_REPORT_PATH = REPO_ROOT / "baseline_precheck" / "phase6_25_case_demo.json"

def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _load_demo_report() -> dict[str, Any]:
    if not DEMO_REPORT_PATH.is_file():
        return {"report_version": "unavailable", "case_count": 0, "cases": []}
    try:
        return json.loads(DEMO_REPORT_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"report_version": "unavailable", "case_count": 0, "cases": []}


@router.get("/health")
def transformer_health(db: Session = Depends(get_db)):
    active = (
        db.query(UnifiedIncident)
        .filter(UnifiedIncident.status.in_(("ACTIVE", "RECOVERING", "STALE")))
        .order_by(UnifiedIncident.last_updated_at_utc.desc())
        .all()
    )
    severity = "NOT_CONNECTED"
    if active:
        ranks = {"NORMAL": 0, "WARNING": 1, "CRITICAL": 2}
        severity = max((item.severity for item in active), key=lambda value: ranks.get(value, 0))

    return {
        "transformer_status": severity,
        "detection_pipeline_status": "NOT_CONNECTED",
        "layer_2": {
            "reconstruction_error": None,
            "threshold": 1.2131887987199024,
            "threshold_version": "phase3_threshold_v1",
            "event_status": "NOT_CONNECTED",
            "deduction": 0,
        },
        "layer_3": {
            "active_incidents": [
                {
                    "incident_id": item.id,
                    "status": item.status,
                    "current_severity": item.severity,
                    "max_severity": item.max_severity,
                }
                for item in active
            ],
            "severity_history": [],
        },
    }


@router.get("/overview")
def transformer_overview(
    transformer_id: str | None = None,
    db: Session = Depends(get_db),
):
    assets = db.query(Transformer).order_by(Transformer.transformer_code.asc()).all()
    if transformer_id:
        assets = [
            item
            for item in assets
            if item.transformer_code == transformer_id or item.id == transformer_id
        ]
    output = []
    for asset in assets:
        reading = (
            db.query(SensorReading)
            .filter(SensorReading.transformer_id == asset.id)
            .order_by(SensorReading.timestamp.desc())
            .first()
        )
        incidents = (
            db.query(UnifiedIncident)
            .filter(
                UnifiedIncident.device_id.in_((asset.id, asset.transformer_code)),
                UnifiedIncident.status.in_(("ACTIVE", "RECOVERING", "STALE")),
            )
            .order_by(UnifiedIncident.last_updated_at_utc.desc())
            .all()
        )
        output.append(
            {
                "asset_id": asset.transformer_code,
                "name": asset.name,
                "location": asset.location,
                "status": asset.status,
                "latest_reading": (
                    {
                        "timestamp": reading.timestamp.isoformat(),
                        "temperature": reading.temperature,
                        "ambient_temperature": reading.ambient_temperature,
                        "humidity": reading.humidity,
                        "vibration": reading.vibration,
                        "current": reading.current,
                        "voltage": reading.voltage,
                        "source": "LIVE_TELEMETRY",
                    }
                    if reading
                    else None
                ),
                "active_incidents": [
                    {
                        "incident_id": incident.id,
                        "status": incident.status,
                        "severity": incident.severity,
                        "updated_at": incident.last_updated_at_utc.isoformat(),
                    }
                    for incident in incidents
                ],
            }
        )
    return {
        "assets": output,
        "asset_count": len(output),
        "active_incident_count": sum(len(item["active_incidents"]) for item in output),
        "source": "PERSISTED_BACKEND_DATA",
    }


@router.get("/assets")
def transformer_assets(db: Session = Depends(get_db)):
    assets = db.query(Transformer).order_by(Transformer.transformer_code.asc()).all()
    return {
        "assets": [
            {
                "asset_id": asset.transformer_code,
                "name": asset.name,
                "location": asset.location,
                "capacity": asset.capacity,
                "installation_date": asset.installation_date,
                "status": asset.status,
            }
            for asset in assets
        ]
    }


@router.get("/rules/status")
def transformer_rule_status(db: Session = Depends(get_db)):
    active_sources = (
        db.query(LayerSourceEvent)
        .join(
            IncidentSourceLink,
            IncidentSourceLink.source_event_row_id == LayerSourceEvent.id,
        )
        .join(
            UnifiedIncident,
            UnifiedIncident.id == IncidentSourceLink.incident_id,
        )
        .filter(LayerSourceEvent.source_layer == "LAYER1", LayerSourceEvent.rule_id.isnot(None))
        .order_by(LayerSourceEvent.snapshot_at_utc.desc())
        .all()
    )
    latest_by_rule: dict[str, LayerSourceEvent] = {}
    for source in active_sources:
        rule_id = str(source.rule_id)
        if rule_id not in latest_by_rule:
            latest_by_rule[rule_id] = source

    rule_config_path = REPO_ROOT / "layer1_safety" / "config" / "rules.json"
    if not rule_config_path.is_file():
        return {"engine_status": "UNAVAILABLE", "rule_results": []}
    try:
        configured = json.loads(rule_config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"engine_status": "UNAVAILABLE", "rule_results": []}

    results = []
    for rule in configured.get("rules", []):
        rule_id = str(rule["rule_id"])
        source = latest_by_rule.get(rule_id)
        results.append(
            {
                "rule_id": rule_id,
                "rule_name": rule["rule_name"],
                "status": (
                    source.source_status
                    if source is not None
                    else "NOT_EVALUATED"
                ),
                "severity": source.source_severity if source else None,
                "physical_predicate": {
                    "parameter": rule["input_parameter"],
                    "type": rule["rule_type"],
                    "activation_threshold": rule["activation_threshold"],
                    "recovery_threshold": rule["recovery_threshold"],
                    "unit": rule["unit"],
                    "critical_tier": rule.get("critical_tier"),
                },
                "source_event_id": source.source_event_id if source else None,
                "source_timestamp": source.snapshot_at_utc.isoformat() if source else None,
                "source_layer": "LAYER_1",
                "deduction": source.individual_deduction if source else None,
            }
        )
    return {"engine_status": "NOT_CONNECTED", "rule_results": results}


@router.get("/model/status")
def transformer_model_status():
    threshold_payload: dict[str, Any] = {}
    if THRESHOLD_PATH.is_file():
        try:
            threshold_payload = json.loads(THRESHOLD_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    model_hash = _sha256(MODEL_PATH)
    scaler_hash = _sha256(SCALER_PATH)
    event_policy = threshold_payload.get("event_policy") or {}
    config_matches = (
        threshold_payload.get("threshold_value") == 1.2131887987199024
        and threshold_payload.get("configuration_version") == "phase3_threshold_v1"
        and threshold_payload.get("feature_order")
        == ["ATI", "OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"]
        and threshold_payload.get("window_length") == 96
        and event_policy.get("n_enter") == 9
        and event_policy.get("exit_ratio") == 0.8
        and event_policy.get("n_exit") == 3
    )
    return {
        "features": ["ATI", "OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"],
        "window": 96,
        "threshold": 1.2131887987199024,
        "threshold_version": "phase3_threshold_v1",
        "recovery_threshold": 0.9705510389759219,
        "n_enter": 9,
        "exit_ratio": 0.80,
        "n_exit": 3,
        "model_sha256": model_hash,
        "scaler_sha256": scaler_hash,
        "hashes_match": (
            model_hash == "FDC80189587C6620940DD962E20AFAD207FBE96630AECBFBDB2A48076CBFA05D"
            and scaler_hash == "345D14EAA1E67C1EAC7C917EAC984D5EC053DD385856AC926DA9710052F727EF"
        ),
        "configuration_matches": config_matches,
        "artifact_status": "VERIFIED" if model_hash and scaler_hash else "UNAVAILABLE",
        "runtime_status": "NOT_CONNECTED",
        "event_status": "NOT_CONNECTED",
        "threshold_status": threshold_payload.get("threshold_status", "unknown"),
        "deduction": 0,
    }


@router.get("/incidents")
def transformer_incidents(db: Session = Depends(get_db)):
    incidents = db.query(UnifiedIncident).order_by(UnifiedIncident.first_detected_at_utc.desc()).all()
    output = []
    for incident in incidents:
        links = db.query(IncidentSourceLink).filter(IncidentSourceLink.incident_id == incident.id).all()
        sources = [
            db.query(LayerSourceEvent).filter(LayerSourceEvent.id == link.source_event_row_id).first()
            for link in links
        ]
        output.append(
            {
                "incident_id": incident.id,
                "device_id": incident.device_id,
                "run_id": incident.demo_run_id,
                "status": incident.status,
                "current_severity": incident.severity,
                "max_severity": incident.max_severity,
                "critical_episode_count": incident.critical_episode_count,
                "closure_reason": incident.close_reason,
                "source_events": [
                    {
                        "source_layer": source.source_layer if source else None,
                        "source_event_id": source.source_event_id if source else None,
                        "rule_id": source.rule_id if source else None,
                        "severity": source.source_severity if source else None,
                        "deduction": source.individual_deduction if source else 0,
                        "source_status": source.source_status if source else None,
                        "source_timestamp": (
                            source.snapshot_at_utc.isoformat() if source else None
                        ),
                    }
                    for source in sources
                    if source is not None
                ],
            }
        )
    return {"active_incidents": [item for item in output if item["status"] != "CLOSED"], "recent_incidents": output}


@router.get("/incidents/{incident_id}")
def transformer_incident_detail(incident_id: str, db: Session = Depends(get_db)):
    incident = db.get(UnifiedIncident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    links = db.query(IncidentSourceLink).filter(IncidentSourceLink.incident_id == incident.id).all()
    sources = [
        db.query(LayerSourceEvent).filter(LayerSourceEvent.id == link.source_event_row_id).first()
        for link in links
    ]
    history = (
        db.query(IncidentSeverityHistory)
        .filter(IncidentSeverityHistory.incident_id == incident.id)
        .order_by(IncidentSeverityHistory.changed_at_utc.asc())
        .all()
    )
    return {
        "incident_id": incident.id,
        "device_id": incident.device_id,
        "run_id": incident.demo_run_id,
        "status": incident.status,
        "current_severity": incident.severity,
        "max_severity": incident.max_severity,
        "critical_episode_count": incident.critical_episode_count,
        "closure_reason": incident.close_reason,
        "first_triggered": incident.first_detected_at_utc.isoformat(),
        "last_updated": incident.last_updated_at_utc.isoformat(),
        "source_events": [
            {
                "source_layer": source.source_layer if source else None,
                "source_event_id": source.source_event_id if source else None,
                "rule_id": source.rule_id if source else None,
                "severity": source.source_severity if source else None,
                "deduction": source.individual_deduction if source else 0,
                "source_status": source.source_status if source else None,
                "source_timestamp": (
                    source.snapshot_at_utc.isoformat() if source else None
                ),
            }
            for source in sources
            if source is not None
        ],
        "severity_history": [
            {
                "severity": item.severity,
                "timestamp": item.changed_at_utc.isoformat(),
                "reason": item.reason,
            }
            for item in history
        ],
    }


@router.get("/demo/cases")
def transformer_demo_cases():
    report = _load_demo_report()
    cases = [
        {
            "case_id": item.get("case_id"),
            "title": item.get("title"),
            "group": item.get("group"),
            "expected": item.get("expected", {}),
            "actual": item.get("actual", {}),
            "passed": item.get("passed"),
        }
        for item in report.get("cases", [])
    ]
    if not cases:
        return {"cases": [], "available": False, "replay_supported": False}
    return {
        "cases": cases,
        "available": True,
        "replay_supported": False,
        "source": "ARCHIVED_DEMO_REPORT",
        "message": "These are archived results, not replay inputs. Live CSV replay is not connected.",
    }


@router.post("/demo/run")
def start_transformer_demo():
    raise HTTPException(
        status_code=501,
        detail="Actual Transformer CSV replay is not connected to the active Layer 1/2/3 engines.",
    )
