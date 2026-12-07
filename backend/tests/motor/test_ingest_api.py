from datetime import datetime, timedelta

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database.base import Base
from app.modules.motor.models import MotorReading, MotorRuntimeState, MotorProtectiveTrip
from app.modules.motor.schemas.ingest import IngestPayload
from app.modules.motor.service import MotorService
from app.modules.motor.routes.state import reset_state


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
