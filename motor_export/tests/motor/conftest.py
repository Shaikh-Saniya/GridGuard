from __future__ import annotations

import sys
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
from app.motor.validity import clear_sensor_histories  # noqa: E402


@pytest.fixture()
def motor_db(tmp_path):
    db_file = tmp_path / "motor_test.db"
    engine = create_motor_engine(db_file)
    ensure_motor_schema(engine)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    set_session_factory_override(Session)
    session = Session()
    try:
        yield session, engine, db_file
    finally:
        set_session_factory_override(None)
        session.close()
        engine.dispose()
        for src in ("LIVE", "DUMMY", "SIMULATION", "RECORDED", "REPLAY"):
            clear_sensor_histories("motor-A", src)
            clear_sensor_histories("motor-B", src)
            baseline_store.clear_source("motor-A", src)
            baseline_store.clear_source("motor-B", src)


@pytest.fixture()
def motor_client(motor_db):
    session, engine, _ = motor_db
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    app = create_app(generate_reports_on_startup=False)

    def _override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_motor_db] = _override_db
    with TestClient(app) as client:
        yield client, Session
    app.dependency_overrides.clear()
