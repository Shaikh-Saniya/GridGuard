from __future__ import annotations

import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.database.base import Base, load_models
from app.database.session import SessionLocal, engine
from app.main import app
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.incidents.models.unified_incident import UnifiedIncident
from app.modules.replay.cases import (
    case_inventory_with_sources,
    load_case_rows,
    resolve_case_source,
)
from app.modules.replay.models import ReplayEvent, ReplayRun

CASE_IDS = tuple(f"CASE-{number:02d}" for number in range(1, 26))
EXPECTED_LAYER1_RULES = {
    "CASE-06": {"L1_OTI_WARNING"},
    "CASE-07": {"L1_VOLTAGE_LOW"},
    "CASE-08": {"L1_ATI_HIGH", "L1_OTI_WARNING", "L1_DIFF_HIGH"},
    "CASE-09": {"L1_CURRENT_HIGH"},
    "CASE-10": {"L1_ATI_HIGH"},
    "CASE-16": {"L1_ATI_HIGH", "L1_OTI_WARNING", "L1_DIFF_HIGH"},
    "CASE-18": {"L1_OTI_WARNING"},
    "CASE-20": {"L1_OTI_WARNING"},
}
EXPECTED_REPLAY_SOURCE_STATUSES = {
    "CASE-13": {"NORMAL"},
    "CASE-14": {"NORMAL"},
    "CASE-15": {"NORMAL", "UNAVAILABLE"},
    "CASE-16": {"ACTIVE", "CANDIDATE"},
    "CASE-17": {"NORMAL"},
    "CASE-18": {"ACTIVE", "CLOSED", "NORMAL"},
    "CASE-19": {"NORMAL"},
    "CASE-20": {"ACTIVE", "CANDIDATE"},
    "CASE-21": {"NORMAL"},
    "CASE-22": {"NORMAL", "UNAVAILABLE"},
    "CASE-23": {"NORMAL", "UNAVAILABLE"},
    "CASE-24": {"NORMAL", "UNAVAILABLE"},
    "CASE-25": set(),
}
REPLAY_CASES_WITH_PERSISTED_INCIDENTS = {"CASE-16", "CASE-18", "CASE-20"}


def test_all_25_cases_have_registered_and_validated_csv_sources():
    cases = case_inventory_with_sources()

    assert len(cases) == 25
    assert {case["case_id"] for case in cases} == set(CASE_IDS)
    assert all(case.get("replayable") for case in cases)
    assert all(case["execution_category"] == "sensor_replay" for case in cases)

    for case in cases:
        source = resolve_case_source(case["case_id"])
        readings = load_case_rows(source)
        assert case["source_readings"] == len(readings)
        assert source.source_type in {"AUTHENTIC", "SYNTHETIC"}
        assert source.source_type == case["source_type"]
        assert source.source_file == case["source_file"]
        assert case["source_note"]
        assert len(readings) >= 96 or case["case_id"] == "CASE-25"

    assert all(
        next(case for case in cases if case["case_id"] == case_id)["source_type"]
        == "AUTHENTIC"
        for case_id in (*[f"CASE-{number:02d}" for number in range(1, 6)], "CASE-11", "CASE-12")
    )
    assert all(
        next(case for case in cases if case["case_id"] == case_id)["source_type"]
        == "SYNTHETIC"
        for case_id in (
            *[f"CASE-{number:02d}" for number in range(6, 11)],
            *[f"CASE-{number:02d}" for number in range(13, 26)],
        )
    )
    assert next(case for case in cases if case["case_id"] == "CASE-25")["source_readings"] == 95


@pytest.mark.parametrize("case_id", CASE_IDS)
def test_case_completes_official_replay_with_real_layer_outputs(case_id: str):
    load_models()
    Base.metadata.create_all(bind=engine)
    client = TestClient(app)
    case = next(item for item in case_inventory_with_sources() if item["case_id"] == case_id)
    device_id = f"T_CASE_REPLAY_{uuid4().hex[:12]}"

    started = client.post(
        "/api/v1/replay/start",
        json={"case_id": case_id, "device_id": device_id, "speed": "fast"},
    )
    assert started.status_code == 200, started.text
    run_id = started.json()["run_id"]

    deadline = time.monotonic() + 300
    status = client.get(f"/api/v1/replay/{run_id}/status").json()
    while time.monotonic() < deadline and status["status"] in {
        "RUNNING",
        "PAUSED",
        "STEPPING",
    }:
        time.sleep(0.05)
        status = client.get(f"/api/v1/replay/{run_id}/status").json()

    expected_readings = int(case["source_readings"])
    assert status["status"] == "COMPLETED", status
    assert status["processed_readings"] == expected_readings
    assert status["current_index"] == expected_readings
    assert status["source_file"] == case["source_file"]

    response = client.get(f"/api/v1/replay/{run_id}/events?limit=5000")
    assert response.status_code == 200, response.text
    events = response.json()["events"]
    assert len(events) == expected_readings
    assert all(event["case_id"] == case_id for event in events)
    assert all(
        f"::replay::{run_id}::attempt::0" in event["device_id"]
        for event in events
    )
    assert any(
        len(event["payload"]["layer1"].get("evaluations", [])) == 6
        for event in events
    ), f"{case_id} produced no six-rule Layer 1 evaluation"

    layer2_outputs = [event["payload"]["layer2"] for event in events]
    inference_outputs = [
        output for output in layer2_outputs if output.get("inference_status") == "ok"
    ]
    if expected_readings >= 96:
        assert inference_outputs, f"{case_id} persisted no actual Layer 2 inference"
    if case_id == "CASE-25":
        assert {output.get("inference_status") for output in layer2_outputs} == {
            "warming_up"
        }

    observed_rules = {
        str(alert.get("rule_id"))
        for event in events
        for alert in (event["payload"]["layer1"].get("alerts") or [])
        if alert.get("rule_id")
    }
    if case_id in EXPECTED_LAYER1_RULES:
        assert EXPECTED_LAYER1_RULES[case_id].issubset(observed_rules), (
            case_id,
            sorted(observed_rules),
        )
    layer3_results = [
        result
        for event in events
        for result in event["payload"].get("layer3", [])
    ]
    if case_id == "CASE-18":
        transitions = {
            str(evaluation.get("transition"))
            for event in events
            for evaluation in event["payload"]["layer1"].get("evaluations", [])
        }
        assert "severity_downgraded" in transitions
    if case_id == "CASE-19":
        assert any(event["payload"].get("duplicate_ignored") for event in events)
    if case_id in ("CASE-11", "CASE-12"):
        assert any(
            (output.get("detail") or {}).get("event_confirmed")
            for output in layer2_outputs
        ), f"{case_id} authentic source produced no confirmed Layer 2 event"
    if case_id in EXPECTED_LAYER1_RULES or case_id in ("CASE-11", "CASE-12"):
        assert any(
            result.get("unified_incident_id") for result in layer3_results
        ), f"{case_id} produced no persisted Layer 3 incident decision"
    if case_id in ("CASE-22", "CASE-23"):
        assert any(
            output.get("inference_status") == "skipped_invalid_input"
            for output in layer2_outputs
        )
    if case_id in EXPECTED_REPLAY_SOURCE_STATUSES:
        if case_id == "CASE-21":
            assert sum(
                output.get("inference_status") == "warming_up"
                for output in layer2_outputs
            ) > 96
        if case_id == "CASE-25":
            assert not layer3_results
        if case_id in ("CASE-15", "CASE-22", "CASE-23", "CASE-24"):
            assert not any(
                result.get("source_status") == "UNRELIABLE"
                for result in layer3_results
            )
    if 1 <= int(case_id[-2:]) <= 5:
        assert not observed_rules, f"{case_id} approved normal source activated Layer 1"
        assert not any(
            (output.get("detail") or {}).get("event_confirmed")
            for output in layer2_outputs
        ), f"{case_id} approved normal source confirmed a Layer 2 event"

    db = SessionLocal()
    try:
        run = db.query(ReplayRun).filter_by(run_id=run_id).one()
        persisted_events = db.query(ReplayEvent).filter_by(run_id=run_id).count()
        persisted_sources = (
            db.query(LayerSourceEvent)
            .filter_by(
                device_id=f"{device_id}::replay::{run_id}::attempt::0",
                demo_run_id=f"{run_id}:attempt:0",
            )
            .all()
        )
        persisted_incidents = (
            db.query(UnifiedIncident)
            .filter_by(demo_run_id=f"{run_id}:attempt:0")
            .all()
        )
        assert run.status == "COMPLETED"
        assert run.device_id == device_id
        assert run.source_file == case["source_file"]
        assert persisted_events == expected_readings
        if case_id in EXPECTED_REPLAY_SOURCE_STATUSES:
            assert {source.source_status for source in persisted_sources} == (
                EXPECTED_REPLAY_SOURCE_STATUSES[case_id]
            )
            assert bool(persisted_incidents) == (
                case_id in REPLAY_CASES_WITH_PERSISTED_INCIDENTS
            )
            if case_id in ("CASE-15", "CASE-22", "CASE-23", "CASE-24"):
                assert "UNAVAILABLE" in {
                    source.source_status for source in persisted_sources
                }
                assert "UNRELIABLE" not in {
                    source.source_status for source in persisted_sources
                }
        elif case_id in EXPECTED_LAYER1_RULES or case_id in ("CASE-11", "CASE-12"):
            assert persisted_sources
    finally:
        db.close()
