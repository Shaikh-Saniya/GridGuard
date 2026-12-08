"""Transformer monitoring API for rule status, frozen AI status and incidents."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database.dependencies import get_db
from app.modules.incidents.models.incident_source_link import IncidentSourceLink
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.incidents.serialization import serialize_incident
from app.modules.telemetry.models import SensorReading
from app.modules.transformer.models import Transformer
from app.ml.frozen_layer2 import get_frozen_layer2_runtime


router = APIRouter(prefix="/transformer", tags=["Transformer Monitoring"])
logger = logging.getLogger(__name__)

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
DEMO_RUNNER_TIMEOUT_SECONDS = 600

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


def _transformer_device_ids(db: Session, transformer_id: str | None) -> list[str] | None:
    if not transformer_id:
        return None
    transformer = (
        db.query(Transformer)
        .filter(
            (Transformer.transformer_code == transformer_id)
            | (Transformer.id == transformer_id)
        )
        .first()
    )
    if transformer is None:
        return [transformer_id]
    return [transformer.id, transformer.transformer_code]


def _latest_live_layer2_source(
    db: Session,
    transformer_id: str | None = None,
) -> LayerSourceEvent | None:
    query = db.query(LayerSourceEvent).filter(
        LayerSourceEvent.source_layer == "LAYER2",
        LayerSourceEvent.demo_run_id == "live",
    )
    device_ids = _transformer_device_ids(db, transformer_id)
    if device_ids:
        query = query.filter(LayerSourceEvent.device_id.in_(device_ids))
    return query.order_by(LayerSourceEvent.snapshot_at_utc.desc()).first()


def _layer2_runtime_status() -> tuple[dict[str, Any], Any | None]:
    try:
        runtime = get_frozen_layer2_runtime()
        return runtime.health(), runtime
    except Exception as exc:
        logger.exception("Unable to load the frozen Layer 2 runtime status")
        return {
            "status": "UNAVAILABLE",
            "layer2_available": False,
            "artifact_errors": [str(exc)],
        }, None


@router.get("/health")
def transformer_health(
    transformer_id: str | None = None,
    db: Session = Depends(get_db),
):
    active_query = db.query(UnifiedIncident).filter(
        UnifiedIncident.status.in_(("ACTIVE", "RECOVERING", "STALE"))
    )
    device_ids = _transformer_device_ids(db, transformer_id)
    if device_ids:
        active_query = active_query.filter(UnifiedIncident.device_id.in_(device_ids))
    active = active_query.order_by(UnifiedIncident.last_updated_at_utc.desc()).all()
    severity = "NOT_CONNECTED"
    if active:
        ranks = {"NORMAL": 0, "WARNING": 1, "CRITICAL": 2}
        severity = max((item.severity for item in active), key=lambda value: ranks.get(value, 0))

    latest_layer2 = _latest_live_layer2_source(db, transformer_id)
    layer2_output = dict(latest_layer2.payload or {}) if latest_layer2 else {}
    runtime_status, runtime = _layer2_runtime_status()
    model_threshold = getattr(runtime, "threshold_value", None)
    layer2_event_status = (
        (layer2_output.get("detail") or {}).get("event_state")
        or (latest_layer2.source_status if latest_layer2 else "NO_INFERENCE")
    )
    pipeline_status = (
        latest_layer2.source_status
        if latest_layer2 and latest_layer2.source_status in ("UNAVAILABLE", "UNRELIABLE")
        else "CONNECTED"
        if latest_layer2
        else "READY_NO_LIVE_INFERENCE"
        if runtime_status.get("layer2_available")
        else "UNAVAILABLE"
    )
    return {
        "transformer_status": severity,
        "detection_pipeline_status": pipeline_status,
        "layer_2": {
            "reconstruction_error": layer2_output.get("overall_score"),
            "threshold": layer2_output.get("threshold", model_threshold),
            "threshold_version": layer2_output.get("threshold_version"),
            "event_status": layer2_event_status,
            "inference_status": layer2_output.get("inference_status", "not_evaluated"),
            "source_timestamp": latest_layer2.snapshot_at_utc.isoformat() if latest_layer2 else None,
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
                        "load": reading.load,
                        "power_factor": reading.power_factor,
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
    return {
        "engine_status": "CONNECTED" if latest_by_rule else "READY",
        "rule_results": results,
    }


@router.get("/model/status")
def transformer_model_status(
    transformer_id: str | None = None,
    db: Session = Depends(get_db),
):
    threshold_payload: dict[str, Any] = {}
    if THRESHOLD_PATH.is_file():
        try:
            threshold_payload = json.loads(THRESHOLD_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    model_hash = _sha256(MODEL_PATH)
    scaler_hash = _sha256(SCALER_PATH)
    event_policy = threshold_payload.get("event_policy") or {}
    expected_features = ["ATI", "OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"]
    config_matches = (
        threshold_payload.get("threshold_value") == 1.2131887987199024
        and threshold_payload.get("configuration_version") == "phase3_threshold_v1"
        and threshold_payload.get("feature_order") == expected_features
        and threshold_payload.get("window_length") == 96
        and event_policy.get("n_enter") == 9
        and event_policy.get("exit_ratio") == 0.8
        and event_policy.get("n_exit") == 3
    )
    runtime_health, runtime = _layer2_runtime_status()
    latest_layer2 = _latest_live_layer2_source(db, transformer_id)
    last_output = dict(latest_layer2.payload or {}) if latest_layer2 else None
    hashes_match = (
        model_hash == "FDC80189587C6620940DD962E20AFAD207FBE96630AECBFBDB2A48076CBFA05D"
        and scaler_hash == "345D14EAA1E67C1EAC7C917EAC984D5EC053DD385856AC926DA9710052F727EF"
    )
    runtime_available = bool(runtime_health.get("layer2_available"))
    artifact_status = (
        "VERIFIED"
        if runtime_available and hashes_match and config_matches
        else "MISMATCH"
        if runtime_available
        else "UNAVAILABLE"
    )
    resolved_threshold = getattr(runtime, "threshold_value", None)
    if resolved_threshold is None:
        resolved_threshold = threshold_payload.get("threshold_value")
    resolved_version = getattr(runtime, "threshold_version", None)
    if not resolved_version:
        resolved_version = threshold_payload.get("configuration_version", "unavailable")
    return {
        "features": expected_features,
        "window": 96,
        "threshold": resolved_threshold,
        "threshold_version": resolved_version,
        "recovery_threshold": (
            resolved_threshold * event_policy.get("exit_ratio", 0.8)
            if resolved_threshold is not None
            else None
        ),
        "n_enter": event_policy.get("n_enter"),
        "exit_ratio": event_policy.get("exit_ratio"),
        "n_exit": event_policy.get("n_exit"),
        "model_sha256": model_hash,
        "scaler_sha256": scaler_hash,
        "hashes_match": hashes_match,
        "configuration_matches": config_matches,
        "artifact_status": artifact_status,
        "runtime_status": runtime_health.get("status", "UNAVAILABLE"),
        "runtime_errors": runtime_health.get("artifact_errors", []),
        "event_status": (
            (last_output.get("detail") or {}).get("event_state")
            or latest_layer2.source_status
            if latest_layer2 and last_output
            else "NO_INFERENCE"
        ),
        "last_inference": last_output,
        "last_inference_timestamp": latest_layer2.snapshot_at_utc.isoformat() if latest_layer2 else None,
        "threshold_status": threshold_payload.get("threshold_status", "unknown"),
        "deduction": 0,
    }


@router.get("/layer2/history")
def transformer_layer2_history(
    transformer_id: str | None = None,
    limit: int = Query(96, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(LayerSourceEvent).filter(
        LayerSourceEvent.source_layer == "LAYER2",
        LayerSourceEvent.demo_run_id == "live",
    )
    device_ids = _transformer_device_ids(db, transformer_id)
    if device_ids:
        query = query.filter(LayerSourceEvent.device_id.in_(device_ids))
    records = (
        query.order_by(LayerSourceEvent.snapshot_at_utc.desc())
        .limit(limit)
        .all()
    )
    records.reverse()
    return {
        "transformer_id": transformer_id,
        "source": "PERSISTED_LAYER2_TELEMETRY",
        "events": [
            {
                "device_id": record.device_id,
                "source_status": record.source_status,
                "source_event_id": record.source_event_id,
                "timestamp": record.snapshot_at_utc.isoformat(),
                "payload": record.payload,
            }
            for record in records
        ],
    }


@router.get("/incidents")
def transformer_incidents(db: Session = Depends(get_db)):
    incidents = db.query(UnifiedIncident).order_by(UnifiedIncident.first_detected_at_utc.desc()).all()
    output = [serialize_incident(db, incident) for incident in incidents]
    return {"active_incidents": [item for item in output if item["status"] != "CLOSED"], "recent_incidents": output}


@router.get("/incidents/{incident_id}")
def transformer_incident_detail(incident_id: str, db: Session = Depends(get_db)):
    incident = db.get(UnifiedIncident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return serialize_incident(db, incident, include_history=True)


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
    runner_path = (
        REPO_ROOT
        / "ml"
        / "conditional_lstm_vae"
        / "scripts"
        / "run_25_case_demo.py"
    )
    if not runner_path.is_file():
        raise HTTPException(
            status_code=503,
            detail=f"Transformer 25-case runner is unavailable: {runner_path}",
        )

    with tempfile.TemporaryDirectory(prefix="gridguard-transformer-demo-") as temp_dir:
        temp_path = Path(temp_dir)
        report_path = temp_path / "phase6_25_case_demo.json"
        database_path = temp_path / "demo.sqlite"
        environment = os.environ.copy()
        environment["GRIDGUARD_DEMO_DB_URL"] = f"sqlite:///{database_path}"
        environment["GRIDGUARD_DEMO_OUTPUT_PATH"] = str(report_path)

        try:
            completed = subprocess.run(
                [sys.executable, str(runner_path)],
                cwd=REPO_ROOT,
                env=environment,
                capture_output=True,
                text=True,
                timeout=DEMO_RUNNER_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise HTTPException(
                status_code=504,
                detail=(
                    "Transformer 25-case demo exceeded the "
                    f"{DEMO_RUNNER_TIMEOUT_SECONDS}-second limit."
                ),
            ) from exc

        if not report_path.is_file():
            diagnostic = (completed.stderr or completed.stdout or "").strip()
            raise HTTPException(
                status_code=500,
                detail={
                    "message": "Transformer demo runner failed before producing results.",
                    "return_code": completed.returncode,
                    "diagnostic": diagnostic[-4000:],
                },
            )

        try:
            report = json.loads(report_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=500,
                detail="Transformer demo runner produced an unreadable report.",
            ) from exc

    summary = report.get("summary", {})
    return {
        "run_id": str(uuid.uuid4()),
        "execution_source": "ACTUAL_25_CASE_RUNNER",
        "database_scope": "ISOLATED_DEMO_DATABASE",
        "all_passed": (
            summary.get("total_cases") == 25
            and summary.get("failed_cases") == 0
        ),
        **report,
    }
