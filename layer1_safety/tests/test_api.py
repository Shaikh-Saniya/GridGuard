"""API endpoint tests (§14, §18.8)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from helpers import BASE_TS, make_reading, ts_step

from layer1_safety.api.app import create_layer1_app
from layer1_safety.engine.safety_engine import SafetyEngine
from layer1_safety.models.rule import RuleSet


def _client() -> TestClient:
    rule_set = RuleSet.load("layer1_safety/config")
    engine = SafetyEngine(rule_set)
    app = create_layer1_app(engine=engine, enable_sweeper=False)
    return TestClient(app), engine


def test_post_reading_accepted_and_duplicate_ignored():
    client, _ = _client()
    response = client.post("/layer1/readings", json=make_reading(BASE_TS))
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "accepted"
    assert body["timestamp_utc"] == "2019-07-04T11:45:00+00:00"

    duplicate = client.post("/layer1/readings", json=make_reading(BASE_TS))
    assert duplicate.status_code == 200
    assert duplicate.json()["duplicate_ignored"] is True


def test_post_reading_rejections_use_true_status_codes():
    client, _ = _client()
    client.post("/layer1/readings", json=make_reading(BASE_TS))
    conflict = client.post("/layer1/readings", json=make_reading(BASE_TS, ATI=99.0))
    assert conflict.status_code == 409
    assert conflict.json()["error_code"] == "conflicting_duplicate"

    invalid = client.post("/layer1/readings", json=make_reading("not-a-timestamp"))
    assert invalid.status_code == 422
    assert invalid.json()["error_code"] == "invalid_timestamp"


def test_pydantic_validation_returns_422():
    client, _ = _client()
    response = client.post("/layer1/readings", json={"device_id": "T1"})
    assert response.status_code == 422


def test_health_endpoints():
    client, _ = _client()
    health = client.get("/layer1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "HEALTHY"
    assert health.json()["source_timezone"] == "Asia/Kolkata"

    device = client.get("/layer1/devices/T1/health")
    assert device.status_code == 404  # no readings processed yet

    client.post("/layer1/readings", json=make_reading(BASE_TS))
    device = client.get("/layer1/devices/T1/health")
    assert device.status_code == 200
    assert device.json()["device_id"] == "T1"


def test_alert_endpoints_and_administrative_reset():
    client, _ = _client()
    timestamps = ts_step(BASE_TS, 3)
    for ts in timestamps:
        client.post("/layer1/readings", json=make_reading(ts, CURRENT_AGG=150.0))

    listing = client.get("/layer1/alerts", params={"rule_id": "L1_CURRENT_HIGH"})
    assert listing.status_code == 200
    assert listing.json()["count"] == 1
    alert = listing.json()["alerts"][0]

    single = client.get(f"/layer1/alerts/{alert['alert_id']}")
    assert single.status_code == 200
    assert single.json()["alert_id"] == alert["alert_id"]

    missing = client.get("/layer1/alerts/does-not-exist")
    assert missing.status_code == 404

    reset = client.post(f"/layer1/alerts/{alert['alert_id']}/reset")
    assert reset.status_code == 200
    assert reset.json()["status"] == "CLOSED"
    assert reset.json()["closure_reason"] == "administrative_reset"


def test_batch_processing_order_and_partial_failure():
    client, _ = _client()
    timestamps = ts_step(BASE_TS, 3)
    readings = [make_reading(ts, CURRENT_AGG=150.0) for ts in timestamps]
    readings.append(make_reading(timestamps[1], CURRENT_AGG=150.0))  # identical duplicate
    readings.append(make_reading(timestamps[1], CURRENT_AGG=999.0))  # conflicting duplicate

    response = client.post("/layer1/readings/batch", json={"readings": readings})
    assert response.status_code == 200
    body = response.json()
    assert body["processed"] == 4
    assert body["rejected"] == 1
    # Original positions preserved.
    assert [item["original_index"] for item in body["results"]] == list(range(5))
    conflicting = body["results"][4]
    assert conflicting["http_status"] == 409


def test_batch_maximum_size_enforced():
    client, _ = _client()
    readings = [make_reading(ts) for ts in ts_step(BASE_TS, 501, seconds=900)]
    response = client.post("/layer1/readings/batch", json={"readings": readings})
    assert response.status_code == 422


def test_health_reports_stale_device_quality():
    client, engine = _client()
    timestamps = ts_step(BASE_TS, 3)
    for ts in timestamps:
        client.post("/layer1/readings", json=make_reading(ts, CURRENT_AGG=150.0))
    # Simulate silence via the background sweeper path.
    last_valid = datetime.fromisoformat(timestamps[-1]).replace(tzinfo=timezone.utc)
    engine.run_stale_sweeper(now_utc=last_valid + timedelta(hours=1))
    health = client.get("/layer1/health").json()
    assert health["devices"]["T1"]["data_quality"] == "STALE"
