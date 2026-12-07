# Part 3 — Frontend/backend integration summary

## Scope and implementation

Frontend implementation changes are confined to `frontend_12`.

- Transformer live monitoring polls the dashboard/history REST endpoints and consumes the flat telemetry WebSocket frame at `/ws/transformers/{transformer_id}`.
- Transformer anomaly status/history uses the frozen Layer 2 model status and persisted Layer 2 event-history endpoints.
- Transformer replay uses the backend cases/start/status/events/pause/resume/step/stop/reset/speed APIs. Its UI now enables recovery for `FAILED(worker_lost)` and explains that the Layer 2 replay buffer is rebuilt from persisted events.
- Motor live monitoring uses `/motor/readings/latest`, `/motor/health`, `/motor/dq`, `/motor/rules/status`, `/motor/state`, `/motor/runs`, and `/motor/alerts`; the WebSocket subscribes to `/ws/motor?motor_id=...&source=...`.
- Both FE12 WebSocket clients now avoid reconnecting after intentional disconnect/unmount, while retaining reconnect after an unexpected server close. Focused fake-WebSocket tests cover both paths.
- Motor workspace availability now checks the Motor overview endpoint; its page headers no longer show Transformer selection/simulation controls.
- Transformer dashboard data comes from one overview response, eliminating the metadata-only asset endpoint mismatch. It displays temperature, ambient, humidity, vibration, current, voltage, load, power factor, timestamp, and source.
- Landing-page model description now reflects the frozen Transformer LSTM-VAE and Motor R1–R7 pipeline.

## Verification

- `npm test --prefix frontend_12`: **12 passed**.
- `npm run build --prefix frontend_12`: succeeded. Vite reports a large JavaScript chunk (>500 kB); this is a bundle-size warning, not a build failure.
- `oxlint` on the changed FE12 components/tests: passed.
- Consolidated Transformer verification (Layer 1, frozen Layer 2, Layer 3, replay, and event logic): **182 passed, 1 warning**.
- After the Layer 2 buffer fix, `pytest backend/tests/test_transformer_integration.py -q`: **13 passed**.
- Expanded Layer 3 lifecycle/combination module: **10 passed, 1 warning**; all 18 specified decision scenarios are represented across these tests and the runner.
- Motor backend suite: **61 passed**.
- Transformer live telemetry persistence/history test passed with actual frozen model output.
- Manual FE12 browser session against the already-running local API displayed actual Transformer telemetry and Motor overview/latest readings/features/R1–R7 results. Direct Transformer WebSocket ping/pong and Motor WebSocket handshake checks succeeded.

## Not verified

No telemetry mutation was sent to the existing backend. Therefore, equality for one newly persisted event across the database row, REST response, pushed WebSocket data frame, and rendered FE12 view remains **NOT VERIFIED**. Browser verification confirmed the existing REST-backed values render correctly; WebSocket checks confirmed connection/ping behavior but not a telemetry broadcast. The first Transformer WebSocket from React StrictMode was cancelled during development remount; the subsequent connection remained active.

## File scope

Backend/replay/inference files changed in this continuation:

- `backend/app/ml/frozen_layer2.py`
- `backend/app/modules/replay/worker.py`
- `backend/app/modules/replay/router.py`
- `backend/app/modules/incidents/engine.py`
- `backend/app/modules/incidents/repository.py`
- `backend/app/modules/incidents/models/layer_source_event.py`
- `backend/tests/test_layer3_and_replay.py`
- `backend/tests/transformer/test_layer3_incident_lifecycle.py`
- `backend/tests/test_transformer_integration.py`
- `ml/conditional_lstm_vae/gridguard_lstm_vae/layer2_runtime.py`

FE12 files changed in this continuation:

- `frontend_12/src/components/ReplayControlPanel.jsx`
- `frontend_12/src/services/websocketClient.js`
- `frontend_12/src/features/motor/services/motorWebSocket.js`
- `frontend_12/tests/services/websocketClients.test.js`
- `frontend_12/src/components/layout/Header.jsx`
- `frontend_12/src/components/layout/WorkspaceHeader.jsx`
- `frontend_12/src/features/dashboard/pages/Home.jsx`
- `frontend_12/src/features/dashboard/pages/Dashboard.jsx`
- `frontend_12/tests/components/workspaceHeaders.test.jsx`
- `frontend_12/tests/features/transformerDashboard.test.jsx`
- `ml/conditional_lstm_vae/gridguard_lstm_vae/layer2_runtime.py`
- `backend/tests/test_transformer_integration.py`

The original `frontend/` directory was not edited in this continuation.
