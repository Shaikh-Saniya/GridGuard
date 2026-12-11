from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.database.base import Base
from app.database.dependencies import get_db
from app.main import app
from app.modules.motor.models import MotorReading, MotorRuntimeState, MotorProtectiveTrip
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.routes.state import reset_state
from app.modules.motor.ws import motor_connections


def make_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/motor_phase4.db")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)(), engine


def payload(ts, run_id="run-phase4", motor_id="motor-A"):
    return IngestPayload(
        timestamp=ts,
        run_id=run_id,
        source="DUMMY",
        motor_id=motor_id,
        t_amb=32.4,
        humidity=54.0,
        t_motor=58.6,
        current_mA=1870.0,
        voltage_V=229.4,
        power_W=428.8,
        vibration_count=3,
        pwm_setting=5,
        motor_state="RUNNING",
        sensor_ok=True,
        reason_code="OK",
        label="normal",
    )


def test_happy_path_persists_and_returns_response(tmp_path):
    db, engine = make_session(tmp_path)
    try:
        now = datetime.utcnow()
        response = MotorService.process_ingest(payload(now), db)
        assert response["accepted"] is True
        assert len(response["rules"]) == 7
        assert response["features"]["expected_temp_C"] is not None
        assert response["features"]["residual_K"] is not None
        assert response["features"]["vibration_rate_per_min"] == 3
        assert db.query(MotorReading).count() == 1
        assert db.query(MotorRuntimeState).count() == 1
    finally:
        db.close()
        engine.dispose()


def test_live_firmware_payload_persists_and_broadcasts_same_reading(tmp_path):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'motor_live_pipeline.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(bind=engine)
    test_sessions = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = test_sessions()
        try:
            yield db
        finally:
            db.close()

    previous_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = override_get_db
    timestamp = datetime.utcnow().replace(microsecond=0)
    firmware_payload = {
        "timestamp": timestamp.isoformat() + "Z",
        "run_id": "test-live-device-run",
        "source": "LIVE",
        "motor_id": "motor-A",
        "t_amb": 30.0,
        "humidity": 50.0,
        "t_motor": 42.0,
        "current_mA": 1000.0,
        "voltage_V": 230.0,
        "power_W": 230.0,
        "vibration_count": 6,
        "pwm_setting": 0,
        "motor_state": "UNKNOWN",
        "sensor_ok": True,
        "reason_code": "OK",
        "label": None,
    }
    channel = "motor:motor-A:source:LIVE"

    class CaptureSocket:
        payload = None

        async def send_json(self, payload):
            self.payload = payload

    socket = CaptureSocket()
    motor_connections[channel].append(socket)
    try:
        with TestClient(app) as client:
            response = client.post("/api/v1/motor/ingest", json=firmware_payload)
            assert response.status_code == 200
            accepted = response.json()
            latest = client.get(
                "/api/v1/motor/readings/latest",
                params={"motor_id": "motor-A", "source": "LIVE"},
            ).json()

        assert accepted["accepted"] is True
        assert accepted["motor_id"] == "motor-A"
        assert accepted["source"] == "LIVE"
        assert accepted["status"] == accepted["motor_engine"]["status"]
        assert accepted["health_score"] == accepted["motor_engine"]["health"]["health"]
        assert socket.payload["reading_id"] == accepted["reading_id"]
        assert socket.payload["timestamp"] == accepted["timestamp"]
        assert latest["reading"]["id"] == accepted["reading_id"]
        assert latest["reading"]["source"] == "LIVE"
        assert latest["motor_engine"]["source"] == "LIVE"
        assert latest["motor_engine"]["rules"]["R4"]["state"] == "NORMAL"
        assert latest["interval_s"] == 120
        assert latest["stale_after_s"] == 180
        assert latest["monitoring_ok"] is True
        assert latest["status"] == accepted["status"]
        assert socket.payload["motor_engine"]["status"] == accepted["motor_engine"]["status"]
        with test_sessions() as db:
            persisted = db.query(MotorReading).filter_by(id=accepted["reading_id"]).one()
            assert persisted.run_id == firmware_payload["run_id"]
            assert persisted.t_motor == firmware_payload["t_motor"]
    finally:
        motor_connections[channel].remove(socket)
        if not motor_connections[channel]:
            motor_connections.pop(channel, None)
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        engine.dispose()


def test_out_of_order_timestamp_rejected(tmp_path):
    db, engine = make_session(tmp_path)
    try:
        now = datetime.utcnow()
        MotorService.process_ingest(payload(now), db)
        try:
            MotorService.process_ingest(payload(now - timedelta(seconds=1)), db)
            assert False, "out-of-order ingest should fail"
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 422
    finally:
        db.close()
        engine.dispose()


def test_protective_trip_latches_across_ingests_and_requires_safe_reset(tmp_path):
    db, engine = make_session(tmp_path)
    motor_id = "trip-test-motor"
    try:
        start = datetime(2026, 1, 1)
        first = payload(start, "trip-run", motor_id)
        MotorService.process_ingest(first, db)

        second = first.model_copy(update={
            "timestamp": start + timedelta(seconds=2),
            "current_mA": 3000.0,
            "t_motor": 58.8,
        })
        MotorService.process_ingest(second, db)

        third = second.model_copy(update={
            "timestamp": start + timedelta(seconds=4),
            "current_mA": 3000.0,
            "t_motor": 59.0,
        })
        result = MotorService.process_ingest(third, db)
        runtime = db.query(MotorRuntimeState).filter_by(motor_id=motor_id, source="DUMMY").one()
        assert result["protective_trip"]["latched"] is True
        assert runtime.protective_trip_latched is True
        assert runtime.protective_trip_rule == "CURRENT"
        assert db.query(MotorProtectiveTrip).filter_by(motor_id=motor_id).count() == 1

        try:
            reset_state(motor_id=motor_id, source="DUMMY", db=db)
            assert False, "reset before safe dwell should fail"
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 409

        runtime.protective_clear_since = datetime.utcnow() - timedelta(seconds=31)
        db.commit()
        assert reset_state(motor_id=motor_id, source="DUMMY", db=db)["reset"] is True
        trip = db.query(MotorProtectiveTrip).filter_by(motor_id=motor_id).one()
        assert trip.cleared_at is not None
        assert db.query(MotorRuntimeState).filter_by(motor_id=motor_id).one().protective_trip_latched is False
    finally:
        db.close()
        engine.dispose()
