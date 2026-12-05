from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import app.modules.motor.models
from app.database.base import Base
from app.database.dependencies import get_db
from app.main import app
from app.modules.motor.models.motor_alert import MotorAlert
from app.modules.motor.models.motor_alert_hit_history import MotorAlertHitHistory


def motor_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/motor_phase5.db")
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine)(), engine


def test_alert_lifecycle_and_ack_are_separate(tmp_path):
    db, engine = motor_session(tmp_path)
    try:
        alert = MotorAlert(
            motor_id="motor-A",
            source="LIVE",
            ts=datetime.utcnow(),
            alert_kind="RULE_CRITICAL",
            rule_id="R2",
            reason_code="THRESHOLD",
            reason="high load and high ambient",
            status="ACTIVE",
            severity="CRITICAL",
            hit_count=1,
            last_seen_ts=datetime.utcnow(),
        )
        db.add(alert)
        db.flush()
        hit = MotorAlertHitHistory(
            alert_id=alert.id,
            event_ts=datetime.utcnow(),
            severity="CRITICAL",
            reason_code="THRESHOLD",
            source="LIVE",
            run_id="run-1",
            evidence={"rule_id": "R2", "level": "Critical"},
        )
        db.add(hit)
        db.commit()

        alert.acknowledged = True
        alert.acknowledged_at = datetime.utcnow()
        alert.acknowledged_by = "550e8400-e29b-41d4-a716-446655440000"
        db.commit()
        db.refresh(alert)
        assert alert.status == "ACTIVE"
        assert alert.severity == "CRITICAL"
        assert alert.acknowledged is True
        assert len(db.query(MotorAlertHitHistory).filter(MotorAlertHitHistory.alert_id == alert.id).all()) == 1
    finally:
        db.close()
        engine.dispose()


def test_alert_filters_and_motor_paths(tmp_path):
    db, engine = motor_session(tmp_path)
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    response = client.get("/api/v1/motor/alerts", params={"motor_id": "motor-A", "source": "LIVE"})
    assert response.status_code == 200
    dev = client.post("/api/v1/auth/dev-token")
    assert dev.status_code == 200
    assert "access_token" in dev.json()
    app.dependency_overrides.clear()
    db.close()
    engine.dispose()
