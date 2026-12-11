import logging
from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
from app.database.dependencies import get_db
from app.main import app
from app.modules.motor.models import MotorReading, MotorRuleEvent
from app.modules.motor.validity import clear_sensor_histories


def test_ingest_interval_validation_and_per_reading_rule_rows(tmp_path, caplog):
    engine = create_engine(
        f"sqlite:///{tmp_path / 'motor_timing.db'}",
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
    caplog.set_level(logging.WARNING, logger="app.modules.motor.service")
    client = TestClient(app)
    start = datetime.utcnow().replace(microsecond=0)

    def post_reading(motor_id, run_id, index, interval_s):
        timestamp = start + timedelta(seconds=index)
        response = client.post(
            "/api/v1/motor/ingest",
            json={
                "timestamp": timestamp.isoformat() + "Z",
                "run_id": run_id,
                "source": "LIVE",
                "motor_id": motor_id,
                "boot_id": f"{motor_id}-boot",
                "seq": index,
                "interval_s": interval_s,
                "t_amb": 30 + index % 2,
                "humidity": 50 + index % 2,
                "t_motor": 40 + index % 2,
                "current_mA": 1000 + index,
                "voltage_V": 230,
                "power_W": 230,
                "vibration_count": index,
            },
        )
        assert response.status_code == 200, response.text
        return timestamp, response.json()

    try:
        with client:
            config_response = client.get("/api/v1/motor/config")
            assert config_response.status_code == 200
            timing = config_response.json()["timing"]
            assert timing == {
                "INTERVAL_DEMO_S": 15,
                "INTERVAL_PROD_S": 120,
                "INTERVAL_DEFAULT_S": 120,
                "POLL_INTERVAL_MS": 8000,
                "STALE_FACTOR": 1.5,
                "STALE_MIN_EXTRA_S": 10,
                "INTERVAL_MIN_S": 5,
                "INTERVAL_MAX_S": 3600,
            }
            first_ts, first = post_reading("timing-single", "single", 0, 15)
            assert first["interval_s"] == 15
            assert first["stale_after_s"] == 25
            with test_sessions() as db:
                row = db.query(MotorReading).filter_by(id=first["reading_id"]).one()
                assert row.ts == first_ts
                assert db.query(MotorRuleEvent).filter_by(
                    motor_id="timing-single", ts=first_ts
                ).count() == 7

            for index in range(8):
                _, result = post_reading("timing-demo", "demo-run", index, 15)
                assert result["interval_s"] == 15
                assert result["stale_after_s"] == 25
            for index in range(8):
                _, result = post_reading("timing-production", "production-run", index, 120)
                assert result["interval_s"] == 120
                assert result["stale_after_s"] == 180
            invalid_ts, invalid = post_reading("timing-invalid", "invalid-run", 0, 0)

        with test_sessions() as db:
            assert db.query(MotorReading).filter_by(motor_id="timing-demo").count() == 8
            assert db.query(MotorRuleEvent).filter_by(motor_id="timing-demo").count() == 56
            assert db.query(MotorReading).filter_by(motor_id="timing-production").count() == 8
            assert db.query(MotorRuleEvent).filter_by(motor_id="timing-production").count() == 56
            invalid_row = db.query(MotorReading).filter_by(motor_id="timing-invalid").one()
            assert invalid_row.ts == invalid_ts
            assert invalid_row.interval_s == 120
            assert invalid["interval_s"] == 120
            assert db.query(MotorRuleEvent).filter_by(
                motor_id="timing-invalid", ts=invalid_ts
            ).count() == 7
        assert "Invalid or missing motor interval_s=0" in caplog.text
    finally:
        for motor_id in ("timing-single", "timing-demo", "timing-production", "timing-invalid"):
            clear_sensor_histories(motor_id, "LIVE")
        client.close()
        if previous_override is None:
            app.dependency_overrides.pop(get_db, None)
        else:
            app.dependency_overrides[get_db] = previous_override
        engine.dispose()
