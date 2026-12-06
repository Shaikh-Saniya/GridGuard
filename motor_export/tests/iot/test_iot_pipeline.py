from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import create_app  # noqa: E402
from app.motor.baseline import baseline_store  # noqa: E402
from app.motor.database import (  # noqa: E402
    create_motor_engine,
    ensure_motor_schema,
    get_motor_db,
    set_session_factory_override,
)
from app.motor.models import MotorDevice  # noqa: E402
from app.motor.validity import clear_sensor_histories  # noqa: E402


@pytest.fixture()
def iot_client(tmp_path):
    db_file = tmp_path / "iot_test.db"
    engine = create_motor_engine(db_file)
    ensure_motor_schema(engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    set_session_factory_override(Session)

    app = create_app(generate_reports_on_startup=False)

    def _override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_motor_db] = _override
    with TestClient(app) as client:
        yield client, Session
    app.dependency_overrides.clear()
    set_session_factory_override(None)
    engine.dispose()
    for src in ("LIVE", "DUMMY", "SIMULATION", "RECORDED", "REPLAY"):
        clear_sensor_histories("motor-A", src)
        baseline_store.clear_source("motor-A", src)


def _live_payload(ts: datetime, **overrides) -> dict:
    body = {
        "timestamp": ts.isoformat(),
        "run_id": "esp32-run-1",
        "source": "LIVE",
        "motor_id": "motor-A",
        "device_id": "esp32-motor-A",
        "t_amb": 29.8,
        "humidity": 53.5,
        "t_motor": 37.2,
        "current_mA": 1100.0,
        "voltage_V": 12.05,
        "power_W": 13.255,
        "vibration_count": 3,
        "wifi_rssi": -56,
        "uptime_s": 120,
        "firmware_version": "1.0.0",
        "hardware_profile": "dc_bench_12v",
    }
    body.update(overrides)
    return body


def test_esp32_valid_ingest_ws_and_repeated_requests(iot_client):
    client, _ = iot_client
    base_ts = datetime.now(timezone.utc) - timedelta(seconds=30)

    with client.websocket_connect("/ws/motor?motor_id=motor-A&source=LIVE") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "motor_ws_connected"

        # Repeated bursts advancing state OFF -> STARTING -> RUNNING
        for i in range(12):
            ts = base_ts + timedelta(seconds=i * 2)
            resp = client.post(
                "/api/v1/motor/ingest",
                json=_live_payload(
                    ts,
                    t_amb=29.5 + i * 0.05,
                    humidity=53.0 + i * 0.1,
                    t_motor=37.0 + i * 0.2,
                    current_mA=1100.0 + i * 5.0,
                    voltage_V=12.02 + i * 0.01,
                    power_W=round((12.02 + i * 0.01) * (1100.0 + i * 5.0) / 1000.0, 3),
                ),
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["accepted"] is True
            assert data["device_id"] == "esp32-motor-A"

            ws_msg = ws.receive_json()
            assert ws_msg["reading_id"] == data["reading_id"]

    # State should now be RUNNING
    st = client.get("/api/v1/motor/state?motor_id=motor-A&source=LIVE").json()
    assert st["runtime"]["motor_state"] == "RUNNING"


def test_esp32_invalid_sensors_duplicates_and_device_identity(iot_client):
    client, _ = iot_client
    ts = datetime.now(timezone.utc) - timedelta(seconds=20)

    # Invalid device_id format rejected
    bad_dev = client.post("/api/v1/motor/ingest", json=_live_payload(ts, device_id="bad id!!"))
    assert bad_dev.status_code == 422

    # Missing/null and disconnected DS18B20 (-127.0) stored with validity flags, not turned valid
    r1 = client.post(
        "/api/v1/motor/ingest",
        json=_live_payload(ts, t_amb=None, t_motor=-127.0),
    )
    assert r1.status_code == 200
    body = r1.json()
    assert body["validity"]["dht22_temperature"]["ok"] is False
    assert body["validity"]["dht22_temperature"]["reason"] == "NAN"
    assert body["validity"]["ds18b20"]["ok"] is False
    assert body["validity"]["ds18b20"]["reason"] == "OUT_OF_RANGE"
    assert body["data_quality"]["valid_sensors"] == 3
    assert body["features"]["t_motor"] is None

    # Out-of-range voltage/temp
    r2 = client.post(
        "/api/v1/motor/ingest",
        json=_live_payload(ts + timedelta(seconds=2), t_motor=150.0),
    )
    assert r2.status_code == 200
    assert r2.json()["validity"]["ds18b20"]["reason"] == "OUT_OF_RANGE"

    # Duplicate timestamp rejected with 422
    dup = client.post(
        "/api/v1/motor/ingest",
        json=_live_payload(ts + timedelta(seconds=2)),
    )
    assert dup.status_code == 422
    assert dup.json()["detail"]["detail"] == "DUPLICATE_TIMESTAMP"


def test_device_auth_and_heartbeat_timeout(iot_client):
    client, Session = iot_client

    # Register device with API key & 15s heartbeat timeout
    reg = client.post(
        "/api/v1/motor/devices/register",
        json={
            "device_id": "esp32-auth-01",
            "motor_id": "motor-A",
            "name": "Secured Bench Node",
            "hardware_profile": "dc_bench_12v",
            "api_key": "super-secret-device-key",
            "heartbeat_timeout_s": 15,
        },
    )
    assert reg.status_code == 200
    assert reg.json()["auth_configured"] is True
    assert reg.json()["ina219_safe_for_profile"] is True
    assert reg.json()["status"] == "OFFLINE"

    ts = datetime.now(timezone.utc)
    # Missing key -> 401
    unauth = client.post(
        "/api/v1/motor/ingest",
        json=_live_payload(ts, device_id="esp32-auth-01"),
    )
    assert unauth.status_code == 401

    # Wrong key -> 403
    wrong = client.post(
        "/api/v1/motor/ingest",
        json=_live_payload(ts, device_id="esp32-auth-01"),
        headers={"X-Device-Key": "wrong-key"},
    )
    assert wrong.status_code == 403

    # Correct key -> 200 and device ONLINE
    ok = client.post(
        "/api/v1/motor/ingest",
        json=_live_payload(ts, device_id="esp32-auth-01"),
        headers={"X-Device-Key": "super-secret-device-key"},
    )
    assert ok.status_code == 200

    dev_online = client.get("/api/v1/motor/devices/esp32-auth-01").json()
    assert dev_online["connected"] is True
    assert dev_online["status"] == "ONLINE"

    # Simulate heartbeat timeout expiry -> device must appear OFFLINE even with historical readings
    db = Session()
    try:
        dev = db.query(MotorDevice).filter_by(device_id="esp32-auth-01").first()
        dev.last_seen_ts = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=60)
        db.commit()
    finally:
        db.close()

    dev_offline = client.get("/api/v1/motor/devices/esp32-auth-01").json()
    assert dev_offline["connected"] is False
    assert dev_offline["status"] == "OFFLINE"
