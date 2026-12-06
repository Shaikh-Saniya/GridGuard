"""Contract schema validation tests (directive Part E, §8.2).

Verifies that real Layer 1 and Layer 2 outputs map to the versioned contract
schemas, that unavailable/edge states validate, and that invalid instances are
rejected. Run with:

    python -m pytest ml/conditional_lstm_vae/scripts/test_contracts.py -q
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae import data as D  # noqa: E402
from gridguard_lstm_vae.contracts import (  # noqa: E402
    ContractValidationError,
    build_common_metadata,
    layer1_alert_to_contract,
    layer2_output_to_contract,
    load_schema,
    validate_against_schema,
)
from gridguard_lstm_vae.layer2_runtime import Layer2Runtime  # noqa: E402
from gridguard_lstm_vae.model import load_model_from_checkpoint, resolve_device  # noqa: E402

L1_SCHEMA = load_schema("layer1_output.schema.json")
L2_SCHEMA = load_schema("layer2_output.schema.json")
META_SCHEMA = load_schema("common_metadata.schema.json")


@pytest.fixture(scope="module")
def runtime():
    return Layer2Runtime(device="cpu")


def _sample_layer1_alert() -> dict:
    """Run the real Layer 1 engine on a tiny synthetic series and take one alert."""

    from layer1_safety.engine.safety_engine import SafetyEngine
    from layer1_safety.models.rule import RuleSet

    engine = SafetyEngine(RuleSet.load(Path(__file__).resolve().parents[3] / "layer1_safety" / "config"))
    start = datetime(2019, 7, 4, 17, 15)
    for index in range(3):
        ts = (start + timedelta(minutes=15 * index)).strftime("%Y-%m-%dT%H:%M:%S")
        engine.process_reading(
            {
                "device_id": "T1",
                "timestamp": ts,
                "ATI": 30.0,
                "OTI": 36.0,
                "OTI_ATI_DIFF": 6.0,
                "CURRENT_AGG": 150.0,
                "VOLTAGE_AGG": 240.0,
            }
        )
    alerts = engine.list_alerts(status="ACTIVE")
    assert alerts, "expected a Layer 1 alert from the synthetic series"
    return alerts[0]


def test_layer1_alert_maps_to_contract():
    alert = _sample_layer1_alert()
    contract = layer1_alert_to_contract(alert, source_timezone="Asia/Kolkata")
    validate_against_schema(contract, L1_SCHEMA)
    assert contract["source"] == "layer1"
    assert contract["severity"] in ("warning", "critical")
    assert contract["contract_version"] == "1.0.0"


def test_layer1_closed_alert_contract():
    alert = _sample_layer1_alert()
    alert = {**alert, "status": "CLOSED", "closure_reason": "recovered"}
    contract = layer1_alert_to_contract(alert, source_timezone="Asia/Kolkata")
    validate_against_schema(contract, L1_SCHEMA)


def test_layer1_invalid_status_rejected():
    contract = layer1_alert_to_contract(_sample_layer1_alert(), source_timezone="Asia/Kolkata")
    contract["status"] = "MAYBE"
    with pytest.raises(ContractValidationError):
        validate_against_schema(contract, L1_SCHEMA)


def test_layer2_warming_up_contract(runtime):
    outputs = []
    start = datetime(2020, 3, 1)
    for index in range(10):
        ts = (start + timedelta(minutes=15 * index)).strftime("%Y-%m-%dT%H:%M:%S")
        outputs.append(
            runtime.feed_reading(
                "T1", ts, {"ATI": 30.0, "OTI": 36.0, "OTI_ATI_DIFF": 6.0, "CURRENT_AGG": 100.0, "VOLTAGE_AGG": 240.0}
            )
        )
    contract = layer2_output_to_contract(outputs[-1])
    validate_against_schema(contract, L2_SCHEMA)
    assert contract["inference_status"] == "warming_up"
    assert contract["overall_score"] is None
    assert contract["anomaly_status"] == "unavailable"


def test_layer2_scored_contract(runtime):
    runtime_b = Layer2Runtime(device="cpu")
    from gridguard_lstm_vae import data as D

    raw = D.load_raw_split("test")
    segmented = D.with_segment_ids(raw)
    sizes = segmented.groupby("segment_index").size().sort_values(ascending=False)
    feed = segmented.loc[segmented["segment_index"] == int(sizes.index[0])].iloc[:96]
    outputs = []
    for _, row in feed.iterrows():
        outputs.append(
            runtime_b.feed_reading(
                "T1",
                row["ts"].strftime("%Y-%m-%dT%H:%M:%S"),
                {feature: float(row[feature]) for feature in C.FEATURE_COLUMNS},
            )
        )
    contract = layer2_output_to_contract(outputs[-1])
    validate_against_schema(contract, L2_SCHEMA)
    assert contract["inference_status"] == "ok"
    assert contract["overall_score"] is not None
    assert set(contract["feature_errors"]) == set(C.FEATURE_COLUMNS)
    assert contract["threshold_status"] == "provisional"


def test_layer2_invalid_input_contract(runtime):
    output = runtime.feed_reading(
        "T1", "2020-03-01T00:00:00", {"ATI": 30.0, "OTI": float("nan")}
    )
    contract = layer2_output_to_contract(output)
    validate_against_schema(contract, L2_SCHEMA)
    assert contract["inference_status"] == "invalid_input"
    assert contract["overall_score"] is None


def test_common_metadata_envelope():
    envelope = build_common_metadata(
        device_id="T1",
        source_timestamp="2019-07-04T17:15:00",
        normalized_timestamp="2019-07-04T11:45:00+00:00",
        timezone_convention="Asia/Kolkata",
        input_validity="VALID",
        data_quality="VALID",
        layer="layer2",
        component="layer2_runtime",
        record_id="T1-buffer",
    )
    validate_against_schema(envelope, META_SCHEMA)


def test_common_metadata_invalid_validity_rejected():
    envelope = build_common_metadata(
        device_id="T1",
        source_timestamp=None,
        normalized_timestamp=None,
        timezone_convention="Asia/Kolkata",
        input_validity="MAYBE",
        layer="replay",
        component="replay_adapter",
    )
    with pytest.raises(ContractValidationError):
        validate_against_schema(envelope, META_SCHEMA)


def test_layer2_event_contract_shape(runtime):
    """An event-carrying Layer 2 output must expose the event sub-object."""

    # Drive the tracker directly with synthetic exceedances to guarantee an event.
    from gridguard_lstm_vae.events import EndpointEventTracker, EventPolicy

    tracker = EndpointEventTracker(runtime.policy, event_prefix="L2")
    start = datetime(2020, 3, 1)
    confirmed = None
    for index in range(9):
        decision = tracker.update(
            pd.Timestamp(start + timedelta(minutes=15 * index)), 2.0
        )
        if decision["event_confirmed"]:
            confirmed = decision
    assert confirmed is not None
    detail = {"event_confirmed": confirmed["event_confirmed"], "event_state": "event_exceedance"}
    contract = layer2_output_to_contract(
        {
            "device_id": "T1",
            "timestamp": start.isoformat(),
            "window_start": None,
            "window_end": None,
            "endpoint_timestamp": None,
            "segment_id": None,
            "overall_score": 2.0,
            "feature_errors": None,
            "threshold": runtime.threshold_value,
            "threshold_status": "provisional",
            "anomaly_status": "event_active",
            "inference_status": "ok",
            "model_version": runtime.model_version,
            "threshold_version": runtime.threshold_version,
            "detail": detail,
        }
    )
    validate_against_schema(contract, L2_SCHEMA)
    assert contract["event"]["event_id"].startswith("L2-E")


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
