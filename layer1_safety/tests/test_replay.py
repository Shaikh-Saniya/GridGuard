"""CSV replay adapter tests (§16, §18.8)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from helpers import make_reading

from layer1_safety.api.app import create_layer1_app
from layer1_safety.engine.safety_engine import SafetyEngine
from layer1_safety.models.rule import RuleSet
from layer1_safety.replay.csv_replay_adapter import replay_csv

REPO_ROOT = Path(__file__).resolve().parents[2]
CLEANED_CSV = (
    REPO_ROOT
    / "ml/conditional_lstm_vae/layer2/gridguard_layer2/backend/data/processed/transformer_layer2_cleaned.csv"
)


def _engine() -> SafetyEngine:
    return SafetyEngine(RuleSet.load("layer1_safety/config"))


def test_replay_subset_through_same_engine():
    engine = _engine()
    report = replay_csv(engine, CLEANED_CSV, device_id="T1", limit=200)
    assert report["row_count"] == 200
    assert report["accepted"] == 200
    assert report["duplicate_ignored"] == 0
    assert report["configuration_version"]
    assert report["source_timezone"] == "Asia/Kolkata"
    assert "alert_counts_by_rule" in report
    assert report["end_of_stream_policy"] == "unresolved_stale_events_left_stale"


def test_replay_is_deterministic():
    report_a = replay_csv(_engine(), CLEANED_CSV, device_id="T1", limit=200)
    report_b = replay_csv(_engine(), CLEANED_CSV, device_id="T1", limit=200)
    assert report_a == report_b


def test_replay_detects_gap_in_synthetic_csv(tmp_path):
    csv_path = tmp_path / "gap_data.csv"
    lines = ["DeviceTimeStamp,ATI,OTI,OTI_ATI_DIFF,CURRENT_AGG,VOLTAGE_AGG"]
    from helpers import ts_step

    for ts in ts_step("2019-07-04T17:15:00", 5):
        lines.append(f"{ts},30,36,6,100,240")
    # 3-hour gap.
    lines.append("2019-07-04T20:45:00,30,36,6,100,240")
    for ts in ts_step("2019-07-04T21:00:00", 3):
        lines.append(f"{ts},30,36,6,100,240")
    csv_path.write_text("\n".join(lines), encoding="utf-8")

    report = replay_csv(_engine(), csv_path, device_id="T1")
    assert report["gap_count"] == 1
    assert report["gap_durations_seconds"]["count"] == 1
    assert report["gap_durations_seconds"]["max"] >= 9000.0  # 2.5-hour gap


def test_api_and_engine_produce_equivalent_results():
    from layer1_safety.replay.csv_replay_adapter import load_readings_from_csv

    readings = load_readings_from_csv(CLEANED_CSV, device_id="T1", limit=100)

    engine_direct = _engine()
    for reading in readings:
        engine_direct.process_reading(reading)
    direct_alerts = sorted(
        (a["alert_id"], a["status"], a["current_severity"]) for a in engine_direct.all_alerts()
    )

    engine_api = _engine()
    app = create_layer1_app(engine=engine_api, enable_sweeper=False)
    client = TestClient(app)
    for reading in readings:
        response = client.post("/layer1/readings", json=reading)
        assert response.status_code == 200, response.text
    api_alerts = sorted(
        (a["alert_id"], a["status"], a["current_severity"]) for a in engine_api.all_alerts()
    )
    assert direct_alerts == api_alerts
