from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.database.base import Base, load_models
from app.database.dependencies import get_db
from app.main import app
from app.modules.telemetry.models import SensorReading
from app.modules.transformer.models import Transformer


client = TestClient(app)


def test_frozen_model_status_matches_configured_artifacts():
    response = client.get("/api/v1/transformer/model/status")
    assert response.status_code == 200
    data = response.json()
    assert data["features"] == [
        "ATI",
        "OTI",
        "OTI_ATI_DIFF",
        "CURRENT_AGG",
        "VOLTAGE_AGG",
    ]
    assert data["threshold"] == 1.2131887987199024
    assert data["threshold_version"] == "phase3_threshold_v1"
    assert data["window"] == 96
    assert data["n_enter"] == 9
    assert data["exit_ratio"] == 0.8
    assert data["n_exit"] == 3
    assert data["hashes_match"] is True
    assert data["configuration_matches"] is True
    assert data["runtime_status"] == "READY"


def test_rule_status_uses_configured_layer1_ids_and_reports_ready_without_readings(tmp_path):
    load_models()
    engine = create_engine(f"sqlite:///{tmp_path}/transformer_contract.db")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        response = client.get("/api/v1/transformer/rules/status")
        assert response.status_code == 200
        data = response.json()
        assert data["engine_status"] == "READY"
        assert {item["rule_id"] for item in data["rule_results"]} == {
            "L1_ATI_HIGH",
            "L1_OTI_WARNING",
            "L1_DIFF_HIGH",
            "L1_CURRENT_HIGH",
            "L1_VOLTAGE_LOW",
            "L1_VOLTAGE_HIGH",
        }
        assert all(
            item["status"] != "NOT_EVALUATED" or item["source_event_id"] is None
            for item in data["rule_results"]
        )
        assert all(
            item["deduction"] is None or item["source_event_id"] is not None
            for item in data["rule_results"]
        )
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()


def test_transformer_demo_cases_come_from_archived_report_and_point_to_live_replay():
    cases = client.get("/api/v1/transformer/demo/cases")
    assert cases.status_code == 200
    body = cases.json()
    assert body["replay_supported"] is True
    assert body["source"] == "ARCHIVED_DEMO_REPORT"
    assert len(body["cases"]) == 25
    assert {
        item["case_id"] for item in body["cases"]
    } == {f"CASE-{n:02d}" for n in range(1, 26)}

    # The duplicate in-process 25-case runner endpoint must not exist; live CSV
    # execution is served only by the authoritative /replay API.
    response = client.post("/api/v1/transformer/demo/run", json={})
    assert response.status_code in (404, 405)


def test_transformer_overview_exposes_all_persisted_reading_values(tmp_path):
    load_models()
    engine = create_engine(f"sqlite:///{tmp_path}/transformer_overview.db")
    Base.metadata.create_all(bind=engine)
    db = sessionmaker(bind=engine)()
    transformer = Transformer(
        transformer_code="TX-OVERVIEW",
        name="Overview Test Transformer",
        location="Test Substation",
    )
    db.add(transformer)
    db.flush()
    db.add(
        SensorReading(
            transformer_id=transformer.id,
            temperature=68.0,
            ambient_temperature=32.0,
            humidity=55.0,
            vibration=1.2,
            current=145.0,
            voltage=230.0,
            load=120.0,
            power_factor=0.96,
        )
    )
    db.commit()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    try:
        response = client.get("/api/v1/transformer/overview")
        assert response.status_code == 200
        reading = response.json()["assets"][0]["latest_reading"]
        assert reading["load"] == 120.0
        assert reading["power_factor"] == 0.96
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()
