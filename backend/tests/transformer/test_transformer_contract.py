from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.database.base import Base, load_models
from app.database.dependencies import get_db
from app.main import app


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
    assert data["runtime_status"] == "NOT_CONNECTED"


def test_rule_status_uses_configured_layer1_ids_and_discloses_disconnection(tmp_path):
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
        assert data["engine_status"] == "NOT_CONNECTED"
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


def test_replay_does_not_claim_to_process_archived_fixture_as_live_data():
    cases = client.get("/api/v1/transformer/demo/cases")
    assert cases.status_code == 200
    assert cases.json()["replay_supported"] is False
    start = client.post("/api/v1/transformer/demo/run", json={"case_id": "CASE-01"})
    assert start.status_code == 501
