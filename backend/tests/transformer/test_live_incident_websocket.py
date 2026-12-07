from datetime import datetime, timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.database.base import Base, load_models
from app.database.session import SessionLocal, engine
from app.main import app
from app.modules.incidents.models.unified_incident import UnifiedIncident


def test_live_telemetry_incident_matches_database_rest_and_websocket():
    load_models()
    Base.metadata.create_all(bind=engine)
    client = TestClient(app)
    transformer_id = f"TX-WS-{uuid4().hex[:8]}"
    websocket_path = f"/ws/transformers/{transformer_id}"
    start = datetime.fromisoformat("2026-12-08T01:00:00+00:00")
    payload = {
        "transformer_id": transformer_id,
        "temperature": 40.0,
        "ambient_temperature": 42.0,
        "humidity": 45.0,
        "vibration": 1.0,
        "current": 80.0,
        "voltage": 240.0,
    }

    def post_reading(websocket, index):
        response = client.post(
            "/api/v1/telemetry",
            json={
                **payload,
                "timestamp": (start + timedelta(minutes=15 * index)).isoformat(),
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()["data"]
        telemetry_frame = websocket.receive_json()
        assert telemetry_frame["transformer_id"] == transformer_id
        return body, telemetry_frame

    with client.websocket_connect(websocket_path) as websocket:
        for index in range(3):
            body, _ = post_reading(websocket, index)
            assert body["layer2"]["inference_status"] == "warming_up"
        incident_ids = body["layer3_incident_ids"]
        assert len(incident_ids) == 1
        incident_id = incident_ids[0]
        pushed = websocket.receive_json()
        assert pushed["event"] == "incident.updated"
        websocket_incident = pushed["incident"]
        assert websocket_incident["incident_id"] == incident_id

        rest_response = client.get(
            f"/api/v1/transformer/incidents/{incident_id}"
        )
        assert rest_response.status_code == 200
        rest_incident = rest_response.json()
        assert {
            "incident_id": websocket_incident["incident_id"],
            "status": websocket_incident["status"],
            "current_severity": websocket_incident["current_severity"],
            "last_updated": websocket_incident["last_updated"],
            "snapshot": websocket_incident["snapshot"],
        } == {
            "incident_id": rest_incident["incident_id"],
            "status": rest_incident["status"],
            "current_severity": rest_incident["current_severity"],
            "last_updated": rest_incident["last_updated"],
            "snapshot": rest_incident["snapshot"],
        }
        assert rest_incident["source_events"]
        assert rest_incident["source_events"][-1]["snapshot"]
        assert rest_incident["source_events"][-1]["source_layer"] == "LAYER1"

        duplicate, _ = post_reading(websocket, 2)
        assert duplicate["status"] == "DUPLICATE_IGNORED"
        assert duplicate["layer3_incident_ids"] == []

    db = SessionLocal()
    try:
        persisted = db.get(UnifiedIncident, incident_id)
        assert persisted is not None
        assert persisted.device_id == transformer_id
        assert persisted.status == rest_incident["status"]
        assert persisted.severity == rest_incident["current_severity"]
        assert persisted.last_updated_at_utc.isoformat() == rest_incident["last_updated"]
    finally:
        db.close()

    with client.websocket_connect(websocket_path) as reconnected:
        updated, _ = post_reading(reconnected, 3)
        assert updated["layer3_incident_ids"] == [incident_id]
        update_frame = reconnected.receive_json()
        assert update_frame["event"] == "incident.updated"
        assert update_frame["incident"]["incident_id"] == incident_id
        assert (
            update_frame["incident"]["last_updated"]
            > websocket_incident["last_updated"]
        )
