# Replay Export Manifest

- **Repo Root:** `C:\Users\SHAIKH SANIYA\Downloads\Transformer-and-motor-Anomaly-detector-main\Transformer-and-motor-Anomaly-detector-main\transformer_system`
- **Timestamp:** `2026-12-07T04:04:52.221346+00:00`

## Files

| Category | Relative Path | Bytes | Purpose |
|---|---|---:|---|
| replay-backend-transformer | `backend/app/replay_engine.py` | 19301 | Transformer async replay manager (1x/2x/5x/10x) |
| replay-routes-transformer | `backend/app/api/routes_replay.py` | 2563 | Transformer replay REST & /ws/replay endpoints |
| replay-frontend-transformer | `frontend/src/context/ReplayContext.tsx` | 8260 | Transformer ReplayContext & WebSocket state |
| replay-report | `reports/layer2_replay_scores.csv` | 370396 | Layer 2 replay evaluation scores |
| replay-test | `tests/test_replay_and_api.py` | 4478 | Transformer replay & API tests |
| replay-backend-motor | `backend/app/motor/replay.py` | 12217 | Motor chronological run replay engine |
| replay-routes-motor | `backend/app/motor/routes/replay_route.py` | 2584 | Motor replay REST endpoints |
| replay-frontend-motor | `frontend/src/modules/motor/MotorReplayPage.tsx` | 10805 | Motor Replay & CSV Lab page |
| replay-test | `tests/motor/test_motor_simulation_replay.py` | 5132 | Motor simulation & replay tests |
| shared-dependency | `_shared/backend/app/config.py` | 8353 | Shared config & frozen thresholds |
| shared-dependency | `_shared/backend/app/schemas.py` | 3165 | ReplayStartRequest & ReplaySpeedRequest schemas |
| shared-dependency | `_shared/backend/app/layer1_rules.py` | 12655 | Transformer Layer 1 rule engine |
| shared-dependency | `_shared/backend/app/layer2_anomaly.py` | 5120 | Transformer Layer 2 LSTM detector |
| shared-dependency | `_shared/backend/app/layer3_engine.py` | 17462 | Transformer Layer 3 combined engine |
| shared-dependency | `_shared/frontend/src/services/api.ts` | 4273 | Transformer API & WS URL client |
| shared-dependency | `_shared/frontend/src/types/monitoring.ts` | 5985 | Transformer ReplayState & observation types |
| shared-dependency | `_shared/frontend/src/services/motorApi.ts` | 10384 | Motor API client |
| shared-dependency | `_shared/frontend/src/types/motor.ts` | 6045 | Motor TypeScript types |
| shared-dependency | `_shared/frontend/src/context/MotorContext.tsx` | 7279 | MotorContext state provider |
