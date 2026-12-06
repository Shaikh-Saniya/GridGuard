"""Layer 3 future-integration contracts (Phase 5 / directive Part E).

This module ONLY prepares stable, versioned data contracts for a future Layer
3 implementation. It does not implement Layer 3: no event engine, no
correlation, no notifications, no APIs.

Contents:

* ``validate_against_schema`` - a small, dependency-free JSON Schema (draft-07
  subset) validator covering the keywords used by the bundled schemas.
* ``layer1_alert_to_contract`` - maps a Layer 1 engine alert record to the
  versioned Layer 1 output contract.
* ``layer2_output_to_contract`` - maps a Layer 2 runtime output to the
  versioned Layer 2 output contract.
* ``build_common_metadata`` - builds the shared metadata envelope.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "contracts"
CONTRACT_VERSION = "1.0.0"


class ContractValidationError(ValueError):
    """Raised when an instance violates its contract schema."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("contract validation failed: " + "; ".join(errors))


def load_schema(name: str) -> dict[str, Any]:
    path = SCHEMA_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"contract schema not found: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _type_matches(value: Any, expected: Any) -> bool:
    types = expected if isinstance(expected, list) else [expected]
    for type_name in types:
        if type_name == "object":
            if isinstance(value, dict):
                return True
        elif type_name == "array":
            if isinstance(value, list):
                return True
        elif type_name == "string":
            if isinstance(value, str):
                return True
        elif type_name == "number":
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return True
        elif type_name == "integer":
            if isinstance(value, int) and not isinstance(value, bool):
                return True
        elif type_name == "boolean":
            if isinstance(value, bool):
                return True
        elif type_name == "null":
            if value is None:
                return True
        else:
            raise ValueError(f"unsupported schema type: {type_name}")
    return False


def validate_against_schema(instance: Any, schema: dict[str, Any], *, path: str = "$") -> None:
    """Validate ``instance`` against the supported draft-07 subset."""

    errors: list[str] = []

    if "type" in schema and not _type_matches(instance, schema["type"]):
        errors.append(f"{path}: expected type {schema['type']}, got {type(instance).__name__}")
        raise ContractValidationError(errors)

    if "enum" in schema and instance not in schema["enum"]:
        errors.append(f"{path}: {instance!r} is not one of {schema['enum']}")

    if "const" in schema and instance != schema["const"]:
        errors.append(f"{path}: {instance!r} != const {schema['const']!r}")

    if isinstance(instance, dict):
        for required in schema.get("required", []):
            if required not in instance:
                errors.append(f"{path}: missing required property '{required}'")
        for key, value in instance.items():
            subschema = schema.get("properties", {}).get(key)
            if subschema is not None:
                validate_against_schema(value, subschema, path=f"{path}.{key}")
    elif isinstance(instance, list) and "items" in schema:
        for index, item in enumerate(instance):
            validate_against_schema(item, schema["items"], path=f"{path}[{index}]")

    if errors:
        raise ContractValidationError(errors)


# ---------------------------------------------------------------------------
# Mappers
# ---------------------------------------------------------------------------
def layer1_alert_to_contract(alert: dict[str, Any], *, source_timezone: str) -> dict[str, Any]:
    """Map a Layer 1 engine alert record to the Layer 1 output contract."""

    return {
        "contract_version": CONTRACT_VERSION,
        "alert_id": alert.get("alert_id"),
        "device_id": alert.get("device_id"),
        "rule_id": alert.get("rule_id"),
        "rule_name": alert.get("rule_name"),
        "parameter": alert.get("parameter"),
        "status": alert.get("status"),
        "severity": alert.get("current_severity"),
        "initial_severity": alert.get("initial_severity"),
        "started_at": alert.get("started_at"),
        "confirmed_at": alert.get("confirmed_at"),
        "closed_at": alert.get("closed_at"),
        "peak_value": alert.get("peak_value"),
        "peak_at": alert.get("peak_at"),
        "trough_value": alert.get("trough_value"),
        "trough_at": alert.get("trough_at"),
        "stale_since": alert.get("stale_since"),
        "stale_reason": alert.get("stale_reason"),
        "closure_reason": alert.get("closure_reason"),
        "configuration_version": alert.get("configuration_version"),
        "source": "layer1",
        "source_timezone": source_timezone,
        "data_quality": "UNKNOWN",
        "layer1_health": "UNKNOWN",
    }


def layer2_output_to_contract(output: Any) -> dict[str, Any]:
    """Map a Layer 2 runtime output to the Layer 2 output contract."""

    payload = output.to_dict() if hasattr(output, "to_dict") else dict(output)
    detail = payload.get("detail", {}) or {}
    event = None
    if detail.get("event_confirmed"):
        event = {
            "event_id": detail["event_confirmed"].get("event_id"),
            "event_start_timestamp": detail["event_confirmed"].get("event_start_timestamp"),
            "confirmation_timestamp": detail["event_confirmed"].get("confirmation_timestamp"),
            "event_end_timestamp": None,
            "end_status": None,
        }
    elif detail.get("event_closed"):
        closed = detail["event_closed"]
        event = {
            "event_id": closed.get("event_id"),
            "event_start_timestamp": closed.get("event_start_timestamp"),
            "confirmation_timestamp": closed.get("confirmation_timestamp"),
            "event_end_timestamp": closed.get("event_end_timestamp"),
            "end_status": closed.get("end_status"),
        }
    return {
        "contract_version": CONTRACT_VERSION,
        "device_id": payload.get("device_id"),
        "timestamp": payload.get("timestamp"),
        "window_start": payload.get("window_start"),
        "window_end": payload.get("window_end"),
        "endpoint_timestamp": payload.get("endpoint_timestamp"),
        "segment_id": payload.get("segment_id"),
        "overall_score": payload.get("overall_score"),
        "feature_errors": payload.get("feature_errors"),
        "threshold": payload.get("threshold"),
        "threshold_status": payload.get("threshold_status"),
        "anomaly_status": payload.get("anomaly_status"),
        "inference_status": payload.get("inference_status"),
        "model_version": payload.get("model_version"),
        "threshold_version": payload.get("threshold_version"),
        "event": event,
        "detail": detail,
    }


def build_common_metadata(
    *,
    device_id: str,
    source_timestamp: str | None,
    normalized_timestamp: str | None,
    timezone_convention: str,
    input_validity: str,
    data_quality: str = "UNKNOWN",
    replay_session_id: str | None = None,
    layer: str,
    component: str,
    record_id: str | None = None,
) -> dict[str, Any]:
    """Build the shared metadata envelope consumed alongside layer outputs."""

    return {
        "contract_version": CONTRACT_VERSION,
        "device_id": device_id,
        "source_timestamp": source_timestamp,
        "normalized_timestamp": normalized_timestamp,
        "timezone_convention": timezone_convention,
        "replay_session_id": replay_session_id,
        "input_validity": input_validity,
        "data_quality": data_quality,
        "source_identity": {
            "layer": layer,
            "component": component,
            "record_id": record_id,
        },
    }
