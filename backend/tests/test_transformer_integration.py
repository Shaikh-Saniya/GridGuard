"""Integration tests for Transformer Layer 1, Layer 2 (frozen 5-feature), and Replay API."""

from datetime import datetime, timedelta, timezone
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.database.base import Base, load_models
from app.database.session import SessionLocal, engine
from app.main import app
from app.ml import frozen_layer2
from app.ml.frozen_layer2 import evaluate_frozen_layer2, get_frozen_layer2_runtime
from app.ml.inference import MockMLInferenceService
from app.modules.incidents.models.layer_source_event import LayerSourceEvent
from app.modules.telemetry import service as telemetry_service
from app.modules.telemetry.models import SensorReading
from app.modules.telemetry.schemas import TelemetryPayload
from app.modules.telemetry.service import TelemetryService
from app.modules.transformer.layer1_models import (
    Layer1AlertRecord,
    Layer1ReadingIdentity,
    Layer1RuleStateRecord,
)
from app.modules.replay.models import ReplayRun
from app.modules.replay.cases import load_case_rows, resolve_case_source
from app.modules.replay.worker import _process_row
from app.modules.transformer.layer1_adapter import evaluate_layer1
from app.modules.transformer.models import Transformer


def test_layer1_adapter_evaluates_all_six_rules():
    db = SessionLocal()
    try:
        res = evaluate_layer1(
            db=db,
            device_id=f"T_TEST_L1_{uuid4().hex[:8]}",
            timestamp=datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc),
            ati=45.0,
            oti=55.0,
            current_agg=160.0,
            voltage_agg=215.0,
        )
        db.commit()
        assert res["status"] == "accepted"
        rule_ids = {ev["rule_id"] for ev in res["evaluations"]}
        assert rule_ids == {
            "L1_ATI_HIGH",
            "L1_OTI_WARNING",
            "L1_DIFF_HIGH",
            "L1_CURRENT_HIGH",
            "L1_VOLTAGE_LOW",
            "L1_VOLTAGE_HIGH",
        }
    finally:
        db.close()


def test_layer1_backend_state_restores_and_isolates_devices():
    device_a = f"T_TEST_STATE_A_{uuid4().hex[:8]}"
    device_b = f"T_TEST_STATE_B_{uuid4().hex[:8]}"
    start = datetime(2026, 1, 2, 0, 0, tzinfo=timezone.utc)

    def process(db, device, index):
        return evaluate_layer1(
            db=db,
            device_id=device,
            timestamp=start + timedelta(minutes=15 * index),
            ati=42.0,
            oti=30.0,
            current_agg=100.0,
            voltage_agg=230.0,
        )

    first = SessionLocal()
    try:
        assert not process(first, device_a, 0)["alert_events"]
        assert not process(first, device_b, 0)["alert_events"]
        assert not process(first, device_a, 1)["alert_events"]
        first.commit()
    finally:
        first.close()

    restarted = SessionLocal()
    try:
        activated = process(restarted, device_a, 2)
        assert any(alert.get("rule_id") == "L1_ATI_HIGH" for alert in activated["alerts"])
        assert not process(restarted, device_b, 1)["alerts"]
        restarted.commit()
        state_a = restarted.get(Layer1RuleStateRecord, {"device_id": device_a, "rule_id": "L1_ATI_HIGH"})
        state_b = restarted.get(Layer1RuleStateRecord, {"device_id": device_b, "rule_id": "L1_ATI_HIGH"})
        assert state_a is not None and state_a.state["state"] == "ACTIVE"
        assert state_b is not None and state_b.state["candidate_count"] == 2
    finally:
        restarted.close()


def test_layer1_backend_duplicate_identity_is_ignored():
    db = SessionLocal()
    device_id = f"T_TEST_DUPLICATE_{uuid4().hex[:8]}"
    timestamp = datetime(2026, 1, 3, 0, 0, tzinfo=timezone.utc)
    values = {
        "db": db,
        "device_id": device_id,
        "timestamp": timestamp,
        "ati": 30.0,
        "oti": 36.0,
        "current_agg": 120.0,
        "voltage_agg": 230.0,
    }
    try:
        first = evaluate_layer1(**values)
        db.commit()
        duplicate = evaluate_layer1(**values)
        assert first["status"] == "accepted"
        assert duplicate["status"] == "duplicate_ignored"
        assert duplicate["duplicate_ignored"] is True
        identities = (
            db.query(Layer1ReadingIdentity)
            .filter(Layer1ReadingIdentity.device_id == device_id)
            .count()
        )
        assert identities == 1
    finally:
        db.close()


def test_live_telemetry_persists_real_layer1_and_skips_duplicate(monkeypatch):
    monkeypatch.setattr(
        telemetry_service,
        "get_ml_service",
        lambda: MockMLInferenceService(),
    )
    device_id = f"T_LIVE_L1_{uuid4().hex[:8]}"
    start = datetime(2026, 2, 1, 0, 0, tzinfo=timezone.utc)
    db = SessionLocal()
    try:
        results = []
        for index in range(3):
            payload = TelemetryPayload(
                transformer_id=device_id,
                timestamp=start + timedelta(minutes=15 * index),
                temperature=30.0,
                ambient_temperature=42.0,
                humidity=50.0,
                vibration=1.0,
                current=100.0,
                voltage=230.0,
            )
            results.append(TelemetryService.process_telemetry(db, payload))
        assert results[-1]["layer1"]["status"] == "accepted"
        assert any(
            alert.get("rule_id") == "L1_ATI_HIGH"
            for alert in results[-1]["layer1"]["alerts"]
        )
        transformer = db.query(Transformer).filter_by(transformer_code=device_id).one()
        assert (
            db.query(SensorReading)
            .filter(SensorReading.transformer_id == transformer.id)
            .count()
            == 3
        )
        assert (
            db.query(Layer1AlertRecord)
            .filter(Layer1AlertRecord.device_id == device_id)
            .count()
            == 1
        )

        duplicate = TelemetryService.process_telemetry(db, payload)
        assert duplicate["status"] == "DUPLICATE_IGNORED"
        assert (
            db.query(SensorReading)
            .filter(SensorReading.transformer_id == transformer.id)
            .count()
            == 3
        )
        history = TestClient(app).get(
            f"/api/v1/transformer/layer2/history?transformer_id={device_id}"
        )
        assert history.status_code == 200
        history_events = history.json()["events"]
        assert len(history_events) == 3
        assert all(event["device_id"] == device_id for event in history_events)
        assert all("inference_status" in event["payload"] for event in history_events)
    finally:
        db.close()


def test_live_telemetry_persists_actual_frozen_layer2_result_to_history():
    device_id = f"T_LIVE_FROZEN_L2_{uuid4().hex[:8]}"
    start = datetime(2026, 2, 2, 0, 0, tzinfo=timezone.utc)
    db = SessionLocal()
    try:
        results = []
        for index in range(96):
            payload = TelemetryPayload(
                transformer_id=device_id,
                timestamp=start + timedelta(minutes=15 * index),
                temperature=36.0,
                ambient_temperature=30.0,
                humidity=50.0,
                vibration=0.5,
                current=120.0,
                voltage=230.0,
            )
            results.append(TelemetryService.process_telemetry(db, payload))

        latest = results[-1]["layer2"]
        assert latest["inference_status"] == "ok"
        assert latest["layer2_available"] is True
        assert latest["overall_score"] is not None
        assert latest["threshold"] == pytest.approx(1.2131887987199024)
        assert latest["model_version"].startswith("phase2_selected")
        transformer = db.query(Transformer).filter_by(transformer_code=device_id).one()
        assert (
            db.query(SensorReading)
            .filter(SensorReading.transformer_id == transformer.id)
            .count()
            == 96
        )
        assert (
            db.query(LayerSourceEvent)
            .filter_by(device_id=device_id, source_layer="LAYER2", demo_run_id="live")
            .count()
            == 96
        )

        history = TestClient(app).get(
            f"/api/v1/transformer/layer2/history?transformer_id={device_id}&limit=96"
        )
        assert history.status_code == 200
        persisted_latest = history.json()["events"][-1]
        assert persisted_latest["payload"]["overall_score"] == pytest.approx(
            latest["overall_score"]
        )
        assert persisted_latest["payload"]["inference_status"] == "ok"
    finally:
        db.close()


def test_frozen_layer2_adapter_returns_valid_contract():
    res = evaluate_frozen_layer2(
        device_id="T_TEST_L2",
        timestamp=datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc),
        ati=30.0,
        oti=36.0,
        current_agg=120.0,
        voltage_agg=230.0,
    )
    assert res["model_version"].startswith("phase2_selected")
    assert res["inference_status"] in ("warming_up", "ok", "unavailable")


def test_frozen_layer2_maps_named_features_in_approved_order():
    runtime = get_frozen_layer2_runtime()
    device_id = f"T_L2_FEATURE_ORDER_{uuid4().hex[:8]}"
    timestamp = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    values = {
        "VOLTAGE_AGG": 230.0,
        "CURRENT_AGG": 120.0,
        "OTI_ATI_DIFF": 6.0,
        "OTI": 36.0,
        "ATI": 30.0,
    }

    result = runtime.feed_reading(device_id, timestamp.isoformat(), values)

    assert result.inference_status == "warming_up"
    assert runtime.buffers[device_id].raw_values[0] == [
        30.0,
        36.0,
        6.0,
        120.0,
        230.0,
    ]


def test_frozen_layer2_load_failure_is_reported_as_unavailable(monkeypatch):
    def fail_to_load():
        raise RuntimeError("frozen checkpoint unavailable")

    monkeypatch.setattr(frozen_layer2, "get_frozen_layer2_runtime", fail_to_load)
    result = evaluate_frozen_layer2(
        device_id="T_TEST_UNAVAILABLE",
        timestamp=datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc),
        ati=30.0,
        oti=36.0,
        current_agg=120.0,
        voltage_agg=230.0,
    )

    assert result["inference_status"] == "unavailable"
    assert result["layer2_available"] is False
    assert result["overall_score"] is None
    assert "checkpoint unavailable" in result["error"]


def test_frozen_layer2_96_window_real_inference():
    dev_id = f"T_L2_96_{uuid4().hex[:8]}"
    last_res = None
    exact_window_res = None
    base_ts = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    for i in range(97):
        ts = base_ts + timedelta(minutes=15 * i)
        last_res = evaluate_frozen_layer2(
            device_id=dev_id,
            timestamp=ts,
            ati=30.0 + i * 0.01,
            oti=36.0 + i * 0.01,
            current_agg=120.0,
            voltage_agg=230.0,
        )
        if i == 94:
            assert last_res["inference_status"] == "warming_up"
        elif i == 95:
            exact_window_res = last_res
            assert last_res["inference_status"] == "ok"
    assert last_res is not None
    assert exact_window_res is not None
    assert last_res["inference_status"] == "ok"
    assert last_res["overall_score"] is not None
    assert exact_window_res["overall_score"] is not None
    runtime = get_frozen_layer2_runtime()
    assert len(runtime.buffers[dev_id].raw_values) == 96
    assert runtime.buffers[dev_id].raw_values[0] == pytest.approx(
        [30.01, 36.01, 6.0, 120.0, 230.0]
    )
    repeated_res = None
    repeated_dev_id = f"T_L2_REPEAT_{uuid4().hex[:8]}"
    for i in range(1, 97):
        repeated_res = evaluate_frozen_layer2(
            device_id=repeated_dev_id,
            timestamp=base_ts + timedelta(minutes=15 * i),
            ati=30.0 + i * 0.01,
            oti=36.0 + i * 0.01,
            current_agg=120.0,
            voltage_agg=230.0,
        )
    assert repeated_res is not None
    assert repeated_res["inference_status"] == "ok"
    assert repeated_res["overall_score"] == pytest.approx(
        last_res["overall_score"], rel=0, abs=1e-12
    )
    assert abs(last_res["threshold"] - 1.2131887987199024) < 1e-6
    assert last_res["model_version"].startswith("phase2_selected")


def test_frozen_layer2_rejects_out_of_order_timestamp_without_resetting_window():
    runtime = get_frozen_layer2_runtime()
    device_id = f"T_L2_ORDER_{uuid4().hex[:8]}"
    timestamp = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
    values = {
        "ATI": 30.0,
        "OTI": 36.0,
        "OTI_ATI_DIFF": 6.0,
        "CURRENT_AGG": 120.0,
        "VOLTAGE_AGG": 230.0,
    }

    first = runtime.feed_reading(device_id, timestamp.isoformat(), values)
    second = runtime.feed_reading(
        device_id, (timestamp + timedelta(minutes=15)).isoformat(), values
    )
    out_of_order = runtime.feed_reading(
        device_id, (timestamp + timedelta(minutes=10)).isoformat(), values
    )

    assert first.inference_status == "warming_up"
    assert second.inference_status == "warming_up"
    assert out_of_order.inference_status == "invalid_input"
    assert "out of order" in out_of_order.detail["reason"]
    assert len(runtime.buffers[device_id].raw_values) == 2
    assert runtime.buffers[device_id].last_timestamp.isoformat() == (
        timestamp + timedelta(minutes=15)
    ).isoformat()


def test_verified_normal_simulation_uses_approved_frozen_baseline():
    response = TestClient(app).post(
        "/api/v1/simulation/sequence",
        json={
            "transformer_id": "TX-101",
            "scenario_type": "verified_normal",
            "base_temperature": 45.2,
            "base_current": 118.4,
            "base_voltage": 230.0,
            "base_humidity": 54.0,
            "base_vibration": 0.65,
        },
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["source_dataset"].endswith("validation.csv")
    assert payload["source_observation_count"] == 96
    assert payload["observation_count"] == 96
    ml = payload["ml_result"]
    assert ml["inference_status"] == "ok"
    assert ml["is_anomaly"] is False
    assert ml["model_type"].startswith("Frozen phase2_selected")
    assert ml["threshold"] == pytest.approx(1.2131887987199024)


def test_replay_api_lifecycle_and_409_conflict():
    load_models()
    Base.metadata.create_all(bind=engine)
    client = TestClient(app)
    cases_resp = client.get("/api/v1/replay/cases")
    assert cases_resp.status_code == 200
    cases = cases_resp.json()["cases"]
    assert len(cases) == 25
    assert all(case["replayable"] for case in cases)
    assert all(case["execution_category"] == "sensor_replay" for case in cases)
    assert next(case for case in cases if case["case_id"] == "CASE-01")["source_readings"] == 413
    for case in cases:
        case_id = case["case_id"]
        source = resolve_case_source(case_id)
        readings = load_case_rows(source)
        assert case["source_readings"] == len(readings)
        assert source.source_type in {"AUTHENTIC", "SYNTHETIC"}
        assert source.source_type == case["source_type"]
        assert source.source_file == case["source_file"]
        assert len(readings) >= 96 or case_id == "CASE-25"
        assert case["source_note"]
    for case_id in ("CASE-11", "CASE-12"):
        source_case = next(case for case in cases if case["case_id"] == case_id)
        assert source_case["execution_category"] == "sensor_replay"
        assert source_case["replayable"] is True
        assert source_case["source_type"] == "AUTHENTIC"
    for case_number in range(6, 11):
        safety_case = next(case for case in cases if case["case_id"] == f"CASE-{case_number:02d}")
        assert safety_case["source_type"] == "SYNTHETIC"
    assert next(case for case in cases if case["case_id"] == "CASE-25")["source_readings"] == 95

    dev_id = f"T_REPLAY_{uuid4().hex[:8]}"
    start1 = client.post(
        "/api/v1/replay/start",
        json={"case_id": "CASE-01", "device_id": dev_id, "speed": "1x"},
    )
    assert start1.status_code == 200
    run_id = start1.json()["run_id"]

    # Duplicate start for same device must return 409 Conflict
    start2 = client.post(
        "/api/v1/replay/start",
        json={"case_id": "CASE-01", "device_id": dev_id, "speed": "1x"},
    )
    assert start2.status_code == 409

    # Pause -> Step -> Speed -> Resume -> Stop -> Reset
    assert client.post(f"/api/v1/replay/{run_id}/pause").status_code == 200
    paused_state = client.get(f"/api/v1/replay/{run_id}/status").json()
    assert paused_state["status"] == "PAUSED", paused_state
    before_step = paused_state["last_seq"]
    step = client.post(f"/api/v1/replay/{run_id}/step")
    assert step.status_code == 200, step.text
    assert step.json()["last_seq"] == before_step + 1
    assert step.json()["status"] == "PAUSED"
    events = client.get(
        f"/api/v1/replay/{run_id}/events?after_seq={before_step}"
    ).json()["events"]
    assert len(events) == 1
    assert len(events[0]["payload"]["layer1"]["evaluations"]) == 6
    assert events[0]["payload"]["layer1"]["persisted"] is True
    isolated_device = f"{dev_id}::replay::{run_id}::attempt::0"
    db = SessionLocal()
    try:
        assert (
            db.query(Layer1ReadingIdentity)
            .filter(Layer1ReadingIdentity.device_id == isolated_device)
            .count()
            >= 1
        )
    finally:
        db.close()
    assert client.post(f"/api/v1/replay/{run_id}/speed", json={"speed": "5x"}).status_code == 200
    assert client.post(f"/api/v1/replay/{run_id}/resume").status_code == 200
    assert client.post(f"/api/v1/replay/{run_id}/stop").status_code == 200
    reset = client.post(f"/api/v1/replay/{run_id}/reset")
    assert reset.status_code == 200
    reset_state = client.get(f"/api/v1/replay/{run_id}/status").json()
    assert reset_state["status"] == "IDLE"
    assert reset_state["current_index"] == 0
    assert reset_state["processed_readings"] == 0
    assert reset_state["last_seq"] == 0
    assert reset_state["attempt"] == 1
    assert client.get(f"/api/v1/replay/{run_id}/events?after_seq=0").json()["events"] == []


def test_replay_worker_loss_recovers_at_persisted_position():
    Base.metadata.create_all(bind=engine)
    source = resolve_case_source("CASE-01")
    readings = load_case_rows(source)
    device_id = f"T_REPLAY_RECOVERY_{uuid4().hex[:8]}"
    run_id = f"tr_replay_recovery_{uuid4().hex[:8]}"
    db = SessionLocal()
    try:
        run = ReplayRun(
            run_id=run_id,
            case_id="CASE-01",
            device_id=device_id,
            status="RUNNING",
            speed="0.5x",
            total_readings=len(readings),
            source_file=source.source_file,
            last_heartbeat_at=datetime.now(timezone.utc),
            worker_id="worker-from-previous-process",
        )
        db.add(run)
        db.flush()
        for index in range(2):
            assert _process_row(db, run, readings[index], index, device_id)
            db.commit()
        run.status = "RUNNING"
        run.worker_id = "worker-from-previous-process"
        run.last_heartbeat_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()

    client = TestClient(app)
    lost = client.get(f"/api/v1/replay/{run_id}/status")
    assert lost.status_code == 200
    assert lost.json()["status"] == "FAILED(worker_lost)"
    assert lost.json()["current_index"] == 2

    resumed = client.post(f"/api/v1/replay/{run_id}/resume")
    assert resumed.status_code == 200
    assert resumed.json()["recovered"] is True
    assert resumed.json()["current_index"] == 2

    deadline = time.monotonic() + 30
    status = None
    while time.monotonic() < deadline:
        status = client.get(f"/api/v1/replay/{run_id}/status").json()
        if status["current_index"] >= 3 or status["status"].startswith("FAILED"):
            break
        time.sleep(0.02)
    assert status is not None
    assert status["current_index"] == 3
    events = client.get(
        f"/api/v1/replay/{run_id}/events?after_seq=0"
    ).json()["events"]
    assert [event["seq"] for event in events] == [1, 2, 3]
    assert [event["source_row_index"] for event in events] == [0, 1, 2]
    stopped = client.post(f"/api/v1/replay/{run_id}/stop")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "STOPPED"
