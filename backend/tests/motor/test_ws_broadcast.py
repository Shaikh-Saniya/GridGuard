from fastapi.testclient import TestClient

from app.main import app


def test_motor_websocket_accepts_source_channel():
    client = TestClient(app)
    with client.websocket_connect("/ws/motor?motor_id=motor-A&source=DUMMY") as websocket:
        websocket.send_text("ping")
