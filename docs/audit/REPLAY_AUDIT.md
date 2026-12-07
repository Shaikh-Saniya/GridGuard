# Replay Logic Audit

## PART A — INVENTORY

1. **Files participating in replay**:
   - `backend/app/modules/motor/replay.py` (13 lines) — Service helper (`create_replay_run_id`, `replay_payload`). Imports `uuid4` and `IngestPayload`. Imported by `backend/app/modules/motor/routes/replay_route.py:13`.
   - `backend/app/modules/motor/routes/replay_route.py` (123 lines) — FastAPI route (`router`, `ReplayRequest`, `process_replay`, `replay_run`). Imports `MotorReading`, `MotorRun`, `create_replay_run_id`, `IngestPayload`, `MotorService`. Imported by `backend/app/modules/motor/routes/__init__.py`.
   - `layer1_safety/replay/csv_replay_adapter.py` (190 lines) — Layer 1 CSV replay adapter (`load_readings_from_csv`, `replay_csv`). Imports `SafetyEngine` (`layer1_safety/replay/csv_replay_adapter.py:21`).
   - `ml/conditional_lstm_vae/scripts/replay_layer3.py` (224 lines) — Layer 3 integration replay script (`build_layer2_snapshot`, `run_replay`). Imports `Layer3DecisionEngine`, `Layer2Runtime`, `RuleSet`, `precheck_normal_baselines` (`ml/conditional_lstm_vae/scripts/replay_layer3.py:33-48`).
   - `ml/conditional_lstm_vae/scripts/run_25_case_demo.py` — 25-case demo runner script.
   - `baseline_precheck/phase6_25_case_demo.json` — 25-case demo inventory JSON.
2. **Core replay logic**:
   - Motor: `process_replay` in `backend/app/modules/motor/routes/replay_route.py:26-83`.
   - Layer 1: `replay_csv` in `layer1_safety/replay/csv_replay_adapter.py:75-190`.
   - Layer 3: `run_replay` in `ml/conditional_lstm_vae/scripts/replay_layer3.py:104-224`.
3. **Control endpoints**:
   - `backend/app/modules/motor/routes/replay_route.py:86-123` defines `POST /api/v1/motor/runs/{run_id}/replay` (`replay_run`). No pause, resume, step, stop, reset, or speed endpoints exist.
4. **Case definitions**:
   - `baseline_precheck/phase6_25_case_demo.json` (JSON format).
5. **External engines called by replay**:
   - Motor: `MotorService.process_ingest(payload, db)` (`backend/app/modules/motor/routes/replay_route.py:68`).
   - Layer 1: `SafetyEngine.process_reading(reading)` (`layer1_safety/replay/csv_replay_adapter.py:100`).
   - Layer 3: `Layer3DecisionEngine` (`ml/conditional_lstm_vae/scripts/replay_layer3.py:114`), `Layer2Runtime` (`ml/conditional_lstm_vae/scripts/replay_layer3.py:39`), `RuleSet.load` (`ml/conditional_lstm_vae/scripts/replay_layer3.py:115`).

## PART B — REPLAY EXECUTION MODEL

6. **Unit of replay**:
   - Motor: one `MotorReading` ORM row (`backend/app/modules/motor/routes/replay_route.py:45-68`).
   - Layer 1: one `dict[str, Any]` reading row (`layer1_safety/replay/csv_replay_adapter.py:56-65, 99-100`).
7. **Input data source**:
   - Motor: `MotorReading` rows queried from SQLAlchemy DB by `original_run_id` and `original.source` (`backend/app/modules/motor/routes/replay_route.py:33-41`).
   - Layer 1: CSV file loaded by `load_readings_from_csv` (`layer1_safety/replay/csv_replay_adapter.py:39-72`).
8. **Advancement mechanism**:
   - Motor: FastAPI `BackgroundTasks.add_task(process_replay, ...)` (`backend/app/modules/motor/routes/replay_route.py:117`) running a synchronous `for reading in readings:` loop (`replay_route.py:45`).
   - Layer 1: synchronous `for reading in readings:` loop (`csv_replay_adapter.py:99`).
9. **Speed control**:
   - Motor: `time.sleep(delay_s)` where `delay_s = max(0.0, (reading.ts - previous_ts).total_seconds() / speed_multiplier)` (`replay_route.py:47-49`), with `speed_multiplier` constrained to `0.1 <= speed_multiplier <= 10.0` (`replay_route.py:22`).
   - Layer 1 / Layer 3: no sleep; runs as fast as CPU allows.
10. **Default speed**:
    - Motor: `speed_multiplier: float = Field(default=1.0, ge=0.1, le=10.0)` (`replay_route.py:22`).
11. **Wall-clock vs. source-time**:
    - Motor: uses source-time `reading.ts` for payload `timestamp` (`replay_route.py:51`) and `ended_at` (`replay_route.py:73`), and `time.sleep` for inter-reading wall-clock pacing (`replay_route.py:49`).
    - Layer 1: strictly deterministic source-time; wall clock is never used (`csv_replay_adapter.py:8-10, 119-120`).
12. **Maximum rate / Fast mode**:
    - Motor: `speed_multiplier` max is `10.0` (`replay_route.py:22`). No dedicated "Fast mode" flag exists.
13. **Skipping readings/events**:
    - Neither Motor (`replay_route.py:45-69`) nor Layer 1 (`csv_replay_adapter.py:99-117`) skips readings.
14. **End-of-input behavior**:
    - Motor: sets `replay.status = "COMPLETED"` and `replay.ended_at = readings[-1].ts` and commits (`replay_route.py:71-74`). Does not loop.

## PART C — STATE MANAGEMENT

15. **Persisted state**:
    - Motor: `MotorRun` row (`run_id`, `original_run_id`, `motor_id`, `source="REPLAY"`, `started_at`, `ended_at`, `speed_multiplier`, `status`) (`replay_route.py:106-114`) plus `MotorService.process_ingest` outputs.
    - Layer 1: `counts` dict in `replay_csv` (`csv_replay_adapter.py:87-97`) and `SafetyEngine` internal state.
16. **Storage location**:
    - Motor: SQLAlchemy database (`SessionLocal()` in `replay_route.py:27`).
    - Layer 3 script: temporary SQLite DB (`tempfile.TemporaryDirectory` in `replay_layer3.py:108-111`).
17. **State key**:
    - Motor: `replay_run_id` (`MotorRun.run_id`, `replay_route.py:105-107`) and `motor_id` (`replay_route.py:109`).
18. **Simultaneous replays for same device**:
    - Motor: each `POST /motor/runs/{run_id}/replay` generates a new `replay_run_id = create_replay_run_id()` (`replay_route.py:105`), isolating `MotorRun` rows by `run_id`, though `MotorService.process_ingest` processes them for the same `motor_id` with `source="REPLAY"`.
19. **Stop and restart**:
    - No stop endpoint exists; a new `POST` starts a fresh `replay_run_id` from `readings[0]` (`replay_route.py:105-117`).
20. **App restart mid-replay**:
    - Not preserved: `process_replay` runs in FastAPI `BackgroundTasks` (`replay_route.py:117`); if the process restarts, the background task is lost while `MotorRun.status` remains `"RUNNING"` in the DB.

## PART D — EVENTS AND OUTPUTS

21. **Emitted events**:
    - Motor: `MotorService.process_ingest(payload, db)` (`replay_route.py:68`) persists readings/rules/alerts and broadcasts via `motor/ws.py`.
    - Layer 1: returns `counts` summary dict (`csv_replay_adapter.py:87-97`).
    - Layer 3: persists `UnifiedIncident` rows (`replay_layer3.py:35`).
22. **Event construction & delivery**:
    - Motor constructs `IngestPayload` (`replay_route.py:50-67`) and delegates to `MotorService.process_ingest` (`replay_route.py:68`).
23. **Rule events (R1–R7)**:
    - Emitted by `MotorService.process_ingest` for Motor (`replay_route.py:68`) and by `SafetyEngine.process_reading` for Layer 1 (`csv_replay_adapter.py:100`).
24. **Layer 2 model events**:
    - Not emitted by Motor replay (`replay_route.py:50-68`). Emitted in `replay_layer3.py:72-101` via `build_layer2_snapshot`.
25. **Layer 3 incidents**:
    - Not emitted by Motor replay (`replay_route.py`). Emitted in `replay_layer3.py:114` via `Layer3DecisionEngine`.
26. **Per-message sequence number**:
    - None in `replay_route.py` or `replay.py`.
27. **Telemetry snapshots & coalescing**:
    - No coalescing logic exists in `replay_route.py` or `replay.py`.

## PART E — CONTROL ENDPOINTS

28. **Replay control endpoints**:
    - `POST /api/v1/motor/runs/{run_id}/replay` → `replay_run` (`replay_route.py:86-123`), request `ReplayRequest` (`speed_multiplier`, `target_source`), returns `{replay_run_id, source_run_id, ...}`.
29. **Pause endpoint**: Does not exist in `replay_route.py`.
30. **Resume endpoint**: Does not exist in `replay_route.py`.
31. **Step endpoint**: Does not exist in `replay_route.py`.
32. **Stop endpoint**: Does not exist in `replay_route.py`.
33. **Reset endpoint**: Does not exist in `replay_route.py`.
34. **Speed endpoint**: Does not exist; `speed_multiplier` is only accepted at start (`replay_route.py:22, 89`).
35. **Duplicate start for same device**: No 409 check exists in `replay_route.py:86-117`; it creates a new `replay_run_id` (`replay_route.py:105`).
36. **Start after COMPLETED/STOPPED/FAILED**: No status guard exists in `replay_route.py:93-103`.

## PART F — INTEGRATION WITH LAYERS

37. **Layer 1**: Called by `csv_replay_adapter.py:100` (`SafetyEngine.process_reading`) and `replay_layer3.py:46` (`run_layer1`). Not called by `replay_route.py`.
38. **Layer 2**: Called by `replay_layer3.py:47` (`run_layer2` / `Layer2Runtime`). Not called by `replay_route.py`.
39. **Layer 3**: Called by `replay_layer3.py:114` (`Layer3DecisionEngine`). Not called by `replay_route.py`.
40. **Database writes**: `replay_route.py:115-116` writes `MotorRun` and `MotorService.process_ingest` writes motor tables. `replay_layer3.py:109-113` writes to a temporary SQLite DB.
41. **WebSocket messages**: `replay_route.py` delegates to `MotorService.process_ingest` (`replay_route.py:68`).
42. **Layer unavailability**: In `replay_route.py:75-81`, any exception sets `replay.status = "FAILED"` and logs it.

## PART G — 25-CASE DEMO

43. **Case count & format**: `baseline_precheck/phase6_25_case_demo.json` (17,919 bytes, JSON).
44. **Case entry contents**: Cannot be answered in full without reading all 25 entries — inspected `baseline_precheck/phase6_25_case_demo.json` existence and size (17,919 bytes).
45. **Runner script**: `ml/conditional_lstm_vae/scripts/run_25_case_demo.py`.
46. **Baseline precheck**: `baseline_precheck/baseline_selection_report.md` and `baseline_precheck/baseline_comparison.csv`.
47. **Match with earlier plan**: Unclear — inspected file existence only.

## PART H — GAPS AGAINST REQUIREMENTS

48. **Keyed by `(device_id, run_id)`**: Partially implemented in Motor (`MotorRun` has `run_id` and `motor_id`, `replay_route.py:107-109`).
49. **Source-time timestamps**: Implemented in Motor (`replay_route.py:51`) and Layer 1 (`csv_replay_adapter.py:8-10`).
50. **Monotonic per-run sequence number**: Not implemented in `replay_route.py` or `replay.py`.
51. **Reconnect snapshot + replay after last seq**: Not implemented in `replay_route.py`.
52. **Deterministic across speeds**: Implemented in `csv_replay_adapter.py:8-10`; Motor uses `time.sleep` (`replay_route.py:49`).
53. **Separate pause and step**: Not implemented in `replay_route.py`.
54. **Mid-replay speed change**: Not implemented in `replay_route.py`.
55. **HTTP 409 on duplicate start**: Not implemented (`replay_route.py:105` always creates a new run).
56. **Reset required after COMPLETED/STOPPED/FAILED**: Not implemented (`replay_route.py:93-103`).
57. **Coalesced telemetry snapshots in Fast mode**: Not implemented.
58. **L1 + L2 + L3 combined**: Implemented in `replay_layer3.py:104-120` (script only), not in `replay_route.py` (Motor-only).
59. **No modification of frozen artefacts**: Implemented (read-only inference).
60. **Single 25-case inventory**: `baseline_precheck/phase6_25_case_demo.json` exists, but `replay_route.py` does not read it.

## PART I — RUNTIME EVIDENCE

61. **Replay tests**: `backend/tests/motor/test_dummy_replay.py` exists in the motor test suite.
62. **Logs/reports**: `baseline_precheck/baseline_selection_report.md` and `baseline_precheck/baseline_comparison.csv`.
63. **TODO/FIXME/HACK**: None found in `replay.py`, `replay_route.py`, or `csv_replay_adapter.py`.

## PART J — WHAT A NEW DEVELOPER NEEDS TO KNOW

64. **End-to-end flow**: Motor replay (`replay_route.py:86-123`) accepts `POST /api/v1/motor/runs/{run_id}/replay`, creates a `MotorRun` with `source="REPLAY"`, and runs `process_replay` in `BackgroundTasks` to loop over `MotorReading` rows, sleep by `delta_ts / speed_multiplier`, and call `MotorService.process_ingest`. Separately, `replay_layer3.py` runs transformer segments through Layer 1, Layer 2, and Layer 3 into a temporary SQLite DB.
65. **State model**: Motor replay state is stored in `MotorRun` (`run_id`, `status`, `started_at`, `ended_at`, `speed_multiplier`) in the main SQLAlchemy DB (`replay_route.py:106-116`), but the background loop itself is in-memory and does not survive app restarts.
66. **Layer integration**: `replay_route.py` only calls `MotorService.process_ingest` (`replay_route.py:68`). Transformer Layer 1 + Layer 2 + Layer 3 replay is only wired in the standalone script `ml/conditional_lstm_vae/scripts/replay_layer3.py:104-120`.
67. **Do not change without understanding**: (1) `MotorService.process_ingest` source isolation (`source="REPLAY"`), (2) `csv_replay_adapter.py` deterministic source-time handling, (3) `Layer3DecisionEngine` snapshot contract in `replay_layer3.py`.
68. **Top 3 gaps for demo integration**: (1) No pause/resume/step/stop/reset/speed-change endpoints in `replay_route.py`, (2) No Transformer (L1+L2+L3) replay API endpoint wired to `main.py` (only `replay_layer3.py` script exists), (3) No per-run sequence numbers or 409 conflict guards.
