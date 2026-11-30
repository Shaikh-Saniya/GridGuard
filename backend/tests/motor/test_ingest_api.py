from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import Base
from app.motor.models import MotorReading, MotorRuntimeState
from app.motor.schemas.ingest import IngestPayload
from app.motor.service import MotorService


def make_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/motor_phase4.db")
    import app.motor.models
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)(), engine


def payload(ts, run_id="run-phase4"):
    return IngestPayload(
        timestamp=ts,
        run_id=run_id,
        source="DUMMY",
        motor_id="motor-A",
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
        assert db.query(MotorReading).count() == 1
        assert db.query(MotorRuntimeState).count() == 1
    finally:
        db.close()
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
