"""End-to-end API, replay controls, WebSocket, and persistence tests."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import create_app  # noqa: E402


def test_api_endpoints_and_config_guards():
    app = create_app(generate_reports_on_startup=False)
    with TestClient(app) as client:
        h = client.get("/api/v1/health")
        assert h.status_code == 200
        hb = h.json()
        assert hb["model_loaded"] is True
        assert hb["frozen_model"]["threshold"] == 0.24316641199165895
        assert hb["frozen_model"]["read_only"] is True

        sc = client.get("/api/v1/scenarios")
        assert sc.status_code == 200
        assert sc.json()["prepared_count"] == 20

        # Invalid hysteresis should be rejected with 422
        bad_cfg = client.put(
            "/api/v1/config",
            json={"layer3": {"tau_on": 0.20, "tau_off": 0.25}},
        )
        assert bad_cfg.status_code == 422

        ev = client.get("/api/v1/reports/evaluation")
        assert ev.status_code == 200
        assert len(ev.json()["scenario_summary"]) == 20

        dl = client.get("/api/v1/reports/download/layer3_summary")
        assert dl.status_code == 200
        assert "CASE_01" in dl.text


def test_replay_controls_websocket_switching_and_persistence():
    app = create_app(generate_reports_on_startup=False)
    with TestClient(app) as client:
        with client.websocket_connect("/ws/replay") as ws:
            snap = ws.receive_json()
            assert snap["type"] == "replay_snapshot"

            # Start CASE_05 at Fast speed
            st = client.post("/api/v1/replay/start", json={"case_id": "CASE_05", "speed": "Fast"})
            assert st.status_code == 200
            first_session = st.json()["session_id"]

            # Receive at least one tick over WebSocket
            received_types = []
            for _ in range(5):
                msg = ws.receive_json()
                received_types.append(msg["type"])
                if msg["type"] == "replay_tick":
                    break
            assert "replay_tick" in received_types or "replay_started" in received_types

            # Pause, change speed, resume
            p = client.post("/api/v1/replay/pause")
            assert p.status_code == 200 and p.json()["status"] == "paused"

            sp = client.post("/api/v1/replay/speed", json={"speed": "10x"})
            assert sp.status_code == 200 and sp.json()["speed"] == "10x"

            r = client.post("/api/v1/replay/resume")
            assert r.status_code == 200 and r.json()["status"] == "running"

            # Switch scenario to CASE_01 -> must safely stop previous and start new session
            sw = client.post("/api/v1/replay/start", json={"case_id": "CASE_01", "speed": "Fast"})
            assert sw.status_code == 200
            second_session = sw.json()["session_id"]
            assert second_session != first_session

            # Wait briefly for CASE_01 fast replay to complete
            deadline = time.time() + 15.0
            final_state = None
            while time.time() < deadline:
                cur = client.get("/api/v1/replay/status?include_history=false").json()
                if cur["status"] == "completed":
                    final_state = cur
                    break
                time.sleep(0.1)

            assert final_state is not None, "Fast replay did not complete within 15s"
            assert final_state["case_id"] == "CASE_01"
            assert final_state["processed_observations"] == 192
            assert final_state["model_ready"] is True

            # Verify persisted session details & CSV export
            sess_res = client.get(f"/api/v1/sessions/{second_session}")
            assert sess_res.status_code == 200
            details = sess_res.json()
            assert len(details["observations"]) == 192
            assert len(details["layer2_scores"]) == 97

            csv_dl = client.get(f"/api/v1/reports/session/{second_session}/download")
            assert csv_dl.status_code == 200
            assert "CASE_01" in csv_dl.text

            # Reset
            rst = client.post("/api/v1/replay/reset")
            assert rst.status_code == 200 and rst.json()["status"] == "idle"
