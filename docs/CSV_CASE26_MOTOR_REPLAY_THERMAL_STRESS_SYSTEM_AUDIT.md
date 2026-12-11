# CSV Telemetry Upload, Case 26, Thermal Stress Trend, Transformer Anomaly UI & Motor Replay Repair — Implementation and Inspection Report

Date: 2026-12-11 · Backend: single instance `uvicorn app.main:app` on 127.0.0.1:8000 (vite proxy target) · Frontend: vite dev server on 3000
Status legend: **PASS** / **FAIL** / **NOT VERIFIED** / **BLOCKED**

---

## Section 1 — Initial system architecture (as inspected, before changes)

### Transformer
- **Ingestion**: `POST /api/v1/telemetry` (`modules/telemetry/router.py` → `service.py`) → Layer 1 (`transformer/layer1_adapter.py` → `layer1_safety/config/rules.json`, six rules) → frozen 5-feature PyTorch LSTM-VAE Layer 2 (`ml/frozen_layer2.py`, threshold `1.2131887987199024`, cold-start bootstrap against the approved CASE-01 baseline) → Layer 3 incident engine → `AnomalyResult` / `SensorReading` / `HealthScore` persistence.
- **Live summary endpoints**: `/anomaly`, `/dashboard/summary`, `/maintenance`, `/thermal-stress` all read the latest persisted `AnomalyResult` and derive health/risk via `ml/inference.py::_calculate_scores`.
- **Replay (authoritative)**: `modules/replay/` — `cases.py` (25-case inventory from `baseline_precheck/phase6_25_case_demo.json` + per-case sources in `normal_cases.json` / `segment_manifest.csv` / `synthetic_sensor_sources/manifest.json`), `worker.py` (DB-backed worker, heartbeats, event persistence in `replay_events`), `active_state.py` (`/replay/active` snapshot used by every Transformer page), `router.py` (start/pause/step/stop/reset/speed/status/events).
- **Frontend**: `ActiveReplayContext` (polls `/replay/active`, event-derived chart series only), pages under `/transformer/*`.

### Motor
- **Live ingestion**: `POST /api/v1/motor/ingest` (`modules/motor/routes/ingest.py`) → `MotorService.process_ingest` (`service.py`, ~1100 lines): per-channel sensor validation (`validity.py`), state machine, feature extraction, **rule engine R1–R7** (`plan_engine.py`, weights R1:5 R2:18 R3:17 R4:20 R5:12 R6:10 R7:18, multipliers NORMAL 0 / WARNING 0.35 / CRITICAL 1.0), weighted health, protective trips, per-source persistence (`MotorReading`, `MotorRuleEvent`, `MotorHealthHistory`, `MotorAlert`, all keyed by `source` + `run_id`).
- **Simulation (six scenarios)**: `simulation.py` — NORMAL, HIGH_TEMPERATURE, VERY_HIGH_TEMPERATURE (→R1), HIGH_LOAD (→R2), ABNORMAL_HEATING (→R3), COOLING_PROBLEM (→R5); 1 tick/s of simulated time, `speed_multiplier` accelerates wall-clock.
- **Replay (authoritative, independent from Transformer)**: `replay.py` — replays a recorded `MotorRun`'s readings through the **same** `MotorService.process_ingest` with `source="REPLAY"`; per-motor single-active enforcement; isolated REPLAY runtime state, baselines and histories.
- **Frontend**: `pages/motor/*`, `services/motor_api.js`, `MotorContext`.

### Live sensor path
ESP32 → Wi-Fi → `POST /api/v1/motor/ingest` (JWT `require_auth` at router level, no-op unless `AUTH_REQUIRED=true`) → validation → `motor_readings` (source=LIVE) → REST/WebSocket → Motor frontend. Observed ESP32 cadence in the DB: **15.0 s ± 0.0** (`motor-A-live-1796928724-ef9abb58`, 59 readings, gap min=max=avg=15.0 s).

### Thermal Stress
- Authoritative formula: `ThermalStressService.calculate_stress_index` (`thermal_stress/service.py`): `clamp((rise/45)*0.65 + (ambient/40)*0.35, 0, 1)`.
- Persistence: no dedicated index table; index is recomputed per persisted `SensorReading` (temperature + ambient) by `/thermal-stress`; replay branch reads the replay snapshot's per-point `thermal_stress_index` (same formula, computed in `active_state.build_replay_snapshot`).

### Dependency map (implementation touchpoints)
`replay/router.py` → `replay/cases.py` → `replay/uploads.py` (new) → stored CSV → `worker.py` (unchanged) → L1/L2/L3.
`thermal-stress/router.py` → `ThermalStressService` + replay snapshot.
`motor/replay.py` → `is_live_motor_active` → `motor_readings(source=LIVE)`; `motor/routes/replay_route.py` → `/motor/live/status`.
Frontend: `ReplayControlPanel` (upload UI) → `api.uploadReplayCsv`; `TransformerStatusContext` (new) → `/dashboard/summary` + replay snapshot → `TransformerAnomalyFrame` (new) on 6 Transformer pages; `ThermalStress.jsx` → `/thermal-stress`; `Sidebar.jsx` + `index.css`; `motor/Replay.jsx` → `motorApi.getLiveStatus` + `/motor/rules/status?source=REPLAY`.

---

## Section 2 — Initial problems discovered (before changes)

| # | Problem | Root cause | Affected | Severity | Evidence | Pre-existing impact |
|---|---|---|---|---|---|---|
| P1 | Motor replay produced truncated replays | Replaying a still-RUNNING simulation snapshotted only the readings that existed at start (66 of 180), then marked the replay COMPLETED | `motor/replay.py` worker + `pages/motor/Replay.jsx` | **High** | DB: `replay_02c154a3…` COMPLETED with 66 readings vs original 180 | Yes — wrong "six rules" results |
| P2 | Simulation runs never finalize | `simulation.py` worker never sets `MotorRun.status` past RUNNING → source runs stuck RUNNING forever, unreplayable | `motor/simulation.py` | **High** | DB: 4 sim runs RUNNING from Dec 8–10, none active | Yes — replay source list unusable over time |
| P3 | Replay page offered REPLAY runs as sources | `getRuns()` unfiltered; backend excludes REPLAY-source readings → guaranteed 404 "Replay source run not found or empty" | `pages/motor/Replay.jsx` | Medium | Run list contained `replay_02c154a3…` etc. | Yes — broken buttons |
| P4 | Orphaned RUNNING replays never reconciled | Motor replay workers are in-process threads; after a backend restart their MotorRun rows stayed RUNNING forever (Transformer replay has `_mark_worker_lost_if_needed`; Motor had nothing) | `motor/replay.py` | Medium | DB: `replay_ce690094…` RUNNING since Dec 7 | Yes |
| P5 | No replay/live isolation guard | Nothing prevented a replay from running (or starting) while the ESP32 was actively streaming; replay ticks and live ticks could interleave | `motor/replay.py` | **High** (requirement 9) | Latest LIVE reading 15 s cadence; replays freely startable | Yes |
| P6 | Replay rule results invisible | Motor Replay page showed only temp/current/sample tiles — no rule statuses, no health; users could not see the six rules at all | `pages/motor/Replay.jsx` | **High** (requirement F) | Page code had no rules rendering | Yes |
| P7 | Thermal trend empty during/after replay | `ThermalStress.jsx` skipped backend polling during replay and built the trend from context points whose `thermalStressIndex` is null (per the "no React-side calculation" rule) → empty chart | `pages/ThermalStress.jsx` | Medium | Page showed "No valid thermal stress data" during replay | Yes |
| P8 | No Transformer anomaly visual state; risk of theme bleed | Nothing mapped authoritative backend status to UI; requirement demands Transformer-only red treatment | Frontend | Medium | — | Requirement gap |
| P9 | Thermal-stress source not labelled | `/thermal-stress` did not say whether the payload was LIVE or REPLAY | `thermal-stress/router.py` | Low | — | Requirement gap |

Not changed (by design): frozen Layer 2 model/scaler/threshold, Layer 1 rule thresholds, Layer 3 incident logic, Motor R1–R7 thresholds/weights/health formula, the 25 Transformer cases, ESP32 firmware config.

---

## Section 3 — Implementation details

### Feature A — 96-reading CSV upload
- **New** `backend/app/modules/replay/uploads.py`: validation (extension, empty file, required columns `DeviceTimeStamp,ATI,OTI,OTI_ATI_DIFF,CURRENT_AGG,VOLTAGE_AGG`, exactly 96 rows, ISO timestamps, strict chronological order, no duplicates, uniform interval (1 s tolerance), finite numerics, no NaN/Inf, physical plausibility ranges, `OTI_ATI_DIFF ≈ OTI−ATI` within the existing Layer-1 tolerance 0.01), SHA-256 checksum, server-side storage to `backend/uploads/replay_cases/CASE-26_<checksum10>_<stamp>.csv`, registry `baseline_precheck/uploaded_cases.json` (single CASE-26 slot; old files retained so previous runs' `source_file` paths stay valid).
- `replay/router.py`: `POST /replay/cases/upload` (multipart, 2 MB cap, UTF-8 enforcement) returning the registry entry or 422 with fielded errors; CASE-26 replay status written back to the registry from `GET /replay/{run_id}/status`.
- **96 ↔ 96-step confirmation**: the pipeline replays row-by-row; a 96-row dataset produces exactly one full Layer-2 window at reading 96 (verified: `L2_window_scores=1`). The 15-minute interval of the model-ready sources (96 × 15 min = 24 h) is enforced as *uniformity*, not hardcoded to 900 s; any consistent interval is accepted and recorded.
- Frontend: `ReplayControlPanel.jsx` gains an "Upload 96-reading telemetry CSV" section (file picker, filename, validating state, validation summary with feature min/max table, checksum, first/last timestamp, interval, errors); `api.uploadReplayCsv`. On success the case list reloads and CASE-26 is auto-selected.

### Feature B — dynamic CASE-26
- `replay/cases.py`: `load_case_inventory()` appends CASE-26 from the registry (original 25 untouched); `_case_source_record` resolves it (`source_type: USER_UPLOAD`); `resolve_case_source` accepts the stored path (repo-confined check retained); `case_inventory_with_sources` marks it replayable with a provenance note. CASE-26 then flows through the **unchanged** worker/L1/L2/L3 path — no second engine.

### Feature C — Thermal Stress Index trend
- `thermal-stress/router.py`: response now carries `source: "LIVE" | "REPLAY"` (+ `case_id`, `run_id` in replay mode). No formula change; no second index.
- `ThermalStress.jsx`: backend polling is no longer skipped during replay (the same endpoint returns the backend-computed replay-snapshot trend), the context-derived trend override was removed (points carry no client-side TSI), timestamps drive dedupe, `connectNulls={false}` prevents misleading lines, and a LIVE/REPLAY·CASE-xx/DEMO badge was added.

### Feature D — darker sidebar
- `index.css`: `--gg-sidebar: #050407`; `.sidebar-transformer, .sidebar-motor { background: linear-gradient(180deg,#060508,#020203) !important; border-right-color: rgba(255,255,255,0.06); }` plus the `.app-shell .sidebar-motor` override aligned. `Sidebar.jsx` inline `bg-[#0b0810]` → `bg-[#040306]`. Scoped to the sidebar only; active/hover accents (`gg-nav-active`, violet) unchanged.

### Feature E — Transformer-only red anomaly UI
- **New** `context/TransformerStatusContext.jsx`: derives `NORMAL | ANOMALY | CRITICAL | WARMING_UP | UNAVAILABLE` from (1) the replay snapshot when a replay is the primary target, else (2) `/dashboard/summary`. Health-band "Warning" without `is_anomaly` maps to NORMAL (no red). Missing data → UNAVAILABLE (never red, never fake-normal).
- **New** `components/TransformerAnomalyFrame.jsx`: red banner (mode chip + LIVE/REPLAY source + backend detail) and a red frame (`.anomaly-frame-critical/-anomaly` in `index.css`) applied only when anomalous.
- Wrapped into six Transformer pages (Dashboard, AIAnomalyDetection, LiveMonitoring, ThermalStress, PredictiveMaintenance, TransformerDemo) and provided in `App.jsx`. Motor pages never mount the frame; styles are scoped to `.anomaly-frame*`.

### Feature F — Motor replay repair
- `motor/simulation.py`: worker finalizes the source run (`COMPLETED`, `ended_at`) so replays see a finished recording (fixes P2).
- `motor/replay.py`:
  - rejects REPLAY-source runs (P3) and still-recording runs (P1) with explicit 422 messages; orphaned (worker-lost) source runs are marked `SUSPENDED` with the reason recorded in `runtime_state_snapshot`, then replayable;
  - `reconcile_orphaned_replays` marks RUNNING replays absent from the in-process registry as `SUSPENDED` (P4);
  - all fixes reuse the existing engine — **no replay-only rule implementation, no threshold changes**.
- `pages/motor/Replay.jsx`: run list filtered to replayable sources; **new rule-evaluation panel** (R1–R7 status/level/value/reason from `/motor/rules/status?source=REPLAY` + weighted health from `/motor/health?source=REPLAY`, refreshed during replay) with NOT_EVALUATED surfaced honestly.

### Section 9 requirement — suspend Motor replay during live ESP32 activity
- Freshness rule: `LIVE_FRESH_WINDOW_S = 45.0` (`motor/config.py`) = 3× the observed 15 s ESP32 cadence (tolerates two missed frames + latency). Determined **only** from persisted `MotorReading(source=LIVE)` timestamps — never a frontend flag or WebSocket state.
- Enforcement at the backend execution boundary (`motor/replay.py`): `start_motor_replay` refuses with `422 "Motor replay is suspended because live ESP32 sensor readings are currently active. Live monitoring has priority."`; the worker loop re-checks before **every** reading and suspends mid-run: status `suspended` + reason in the live status list, MotorRun → `SUSPENDED`, WS `motor_replay_suspended` event, completed portion preserved.
- `GET /motor/live/status?motor_id=` exposes `{live_active, last_live_ts, freshness_s, window_s}`; the Motor Replay page polls it every 3 s, disables all Replay buttons and shows the banner; after live goes stale, replay requires an explicit user click (no auto-resume).
- Concurrency: per-motor single-active enforcement (existing) + live-priority gate + per-source isolation (REPLAY writes never touch LIVE runtime state, health history, or alerts — all rows keyed by `source`). Transformer replay is untouched by Motor liveness.

---

## Section 4 — Motor replay and live-sensor protection (summary)

- **Six-scenario mapping**: NORMAL→all rules baseline; HIGH_TEMPERATURE→R1 window (36 °C < 40 ⇒ Normal); VERY_HIGH_TEMPERATURE→R1 Critical (46 °C ≥ 45); HIGH_LOAD→R2 (1.3× rated); ABNORMAL_HEATING→R3 (rise ≈ 14 °C/min); COOLING_PROBLEM→R5 episode (R4 also fires from residual — engine's own verdict, untouched). R7 and short-run R5 legitimately show NOT_EVALUATED (60-min window coverage / 120-s cooling episode not yet met) — the UI shows NOT_EVALUATED, never fake NORMAL.
- **Suspension mechanism**: start-gate + per-tick worker gate (both backend), DB `SUSPENDED` status with reason, WS event, UI banner + disabled controls.
- **Recovery**: when live goes stale ≥ 45 s, `/motor/live/status` flips to `live_active:false`; the user explicitly starts a replay. Orphaned runs are reconciled to SUSPENDED on next start.

---

## Section 5 — Test results

### Backend tests
`pytest tests/transformer/test_transformer_contract.py tests/test_transformer_integration.py -q` → **17 passed** (contract updated: 25 configured cases + optional CASE-26).

### CSV upload validation (curl, real files)
| Input | Result |
|---|---|
| missing `OTI_ATI_DIFF` column | **PASS** — 422 "Missing required columns: OTI_ATI_DIFF" |
| 95 rows | **PASS** — 422 "exactly 96 readings … found 95" |
| `NaN` in OTI | **PASS** — 422 "Row 5: OTI value 'NaN' is NaN or infinite" |
| duplicate timestamp | **PASS** — 422 "Row 10: duplicate timestamp …" + non-uniform interval |
| out-of-order rows | **PASS** — 422 "not in chronological order …" |
| valid 96-reading CSV (sliced from the approved `validation.csv` historical segment, checksum `e6804535aa…`) | **PASS** — registered CASE-26, 96 readings, interval 900 s, window `2019-12-05T09:30:00 → 2019-12-06T09:15:00` |

### CASE-26 through the existing pipeline
- Case list: **26 cases**, first 25 identical (`CASE-01…CASE-25`), CASE-26 `replayable=true`, `source_type=USER_UPLOAD`, 96 source readings.
- Replay `tr_replay_5173fd331f52`: **COMPLETED 96/96, valid=96**; Layer 1 evaluated (5 alert ticks from the uploaded values); frozen Layer 2 produced **1 window score = 1.1188723912406198 < 1.2131887987199024** (exactly one full 96-step window — correct); Layer 3 evaluated; final snapshot health 63.9 / MEDIUM / layer2 normal.

### Motor six-rule replay matrix (replay through the unchanged engine, source=REPLAY)
| Scenario | Processed | R1 | R2 | R3 | R4 | R5 | R6 | R7 |
|---|---|---|---|---|---|---|---|---|
| NORMAL | 120/120 | Normal | Normal | Normal | Normal | NOT_EVAL | Normal | NOT_EVAL |
| HIGH_TEMPERATURE | 120/120 | Normal | Normal | **Warning** (3.24 °C/min) | **Warning** (11.16 K) | NOT_EVAL | Normal | NOT_EVAL |
| VERY_HIGH_TEMPERATURE | 120/120 | **Critical** (45.95 °C) | Normal | Normal | **Critical** (27.77 K) | NOT_EVAL | Normal | NOT_EVAL |
| HIGH_LOAD | 120/120 | **Warning** (39.98 °C) | **Warning** | Normal | Normal | NOT_EVAL | Normal | NOT_EVAL |
| ABNORMAL_HEATING | 120/120 | Normal | Normal | **Critical** (14.33 °C/min) | **Critical** (54.05 K) | NOT_EVAL | Normal | NOT_EVAL |
| COOLING_PROBLEM | 220/220 | Normal | Normal | Normal | **Warning** (16.62 K) | Normal (episode evaluated) | Normal | NOT_EVAL |

All replays now process **100 % of readings** (previously 66/180). Weighted health verified in replay (e.g. R4 Warning ⇒ 20 × 0.35 = 7.0 ⇒ score 93.0, band Healthy, PROVISIONAL during cold start). Thresholds/weights untouched.

### Live-vs-replay isolation (Motor)
- `GET /motor/live/status` with a fresh test LIVE reading → `live_active: true`.
- Replay start while live active → **422** with the exact required message ✓.
- Mid-replay live arrival → replay **self-suspended** (`status: suspended`, MotorRun `SUSPENDED`) ✓.
- Test artifact fully removed afterwards (0 remaining rows across motor tables); the 3 test readings' effect on the LIVE runtime accumulators (EWMA/CUSUM) decays with λ=0.1 and per-sensor last-valid values are overwritten by the next real ESP32 frame — documented as a negligible, self-healing test side-effect.
- Transformer replay independence: no Motor liveness check exists in `modules/replay/` (verified by code inspection).

### Thermal Stress
- `/thermal-stress` returns `source`, chronological trend (48 pts), no duplicate timestamps; LIVE mode computes from persisted `SensorReading`s with the unchanged formula; REPLAY mode from the snapshot (e.g. CASE-26 → 48 pts, 0.48).
- Browser: chart renders (`recharts-area-curve` present, axis labels, no empty message) with the `REPLAY · CASE-xx` / `LIVE` badge; updates on the 5 s poll.

### Transformer anomaly UI (browser)
- Normal state (CASE-26 last run): **no** banner/frame.
- CRITICAL replay (CASE-08, health 1.7): banner `Transformer CRITICAL anomaly · CRITICAL · REPLAY` + red frame (`border rgba(229,72,77,0.55)`, red glow) on Dashboard and AI Anomaly; reverts when status normalises.
- Motor Replay page: **no** `.anomaly-frame` element (module isolation), black/purple theme intact.

### Frontend
- `npm run build` → **✓ built** (vite 8.3.1, 2501 modules; only the pre-existing chunk-size notice).
- `npm run lint` (oxlint) → **exit 0**, warnings only (pre-existing `set-state-in-effect`/`only-export-components`/`exhaustive-deps`/`no-unused-vars` categories + 2 new `only-export-components` infos from the two new context files; no errors).
- Browser console: no new runtime errors on Dashboard / Simulation / Thermal / Motor Replay.
- Regression: CASE-01 re-run after all testing → `tr_replay_18e3833ee484 COMPLETED 413/413, health 75.9, risk LOW, L2 0.8338/normal` (DB ends clean).

---

## Section 6 — Existing problems still unresolved

| Issue | Severity | Fix before demo? |
|---|---|---|
| `motor/routes/scenario.py` (`/motor/scenario/start|stop`) registers scenarios but no feeder ticks them — vestigial dead API alongside `/motor/simulation/*` | Low | No (harmless; not wired into UI) |
| Live LIVE runs never leave `RUNNING` status (they are streams by nature); run list shows many old RUNNING LIVE runs | Low | No (cosmetic; replay of them is allowed by design when live is stale) |
| `motor_config.yaml` has no `iot:` section in the live backend (auth_mode/device-key logic exists only in `motor_export`); live ingest is protected only by JWT-if-`AUTH_REQUIRED` | Medium | Only if device-key auth is wanted for the demo; current single-user demo is fine (documented decision pending owner input on key value) |
| A test LIVE reading during suspension verification transiently touched LIVE accumulators (EWMA/CUSUM); self-heals on next real frames | Low | No |
| React `set-state-in-effect` warnings across pages (pre-existing pattern) | Low | No (warning-level only) |
| `replay_runs` watchdog marks cross-process replays `FAILED(worker_lost)` if two backend instances ever run against one SQLite DB (observed Dec 10) | High (operational) | **Yes — run exactly one backend instance** (now the standing setup; documented) |
| `uploads.py` registry keeps only the latest CASE-26; re-uploading replaces the CASE-26 source (previous run rows/events remain intact and labelled with their own `source_file`) | Low | No (per requirement "one uploaded dataset") |
| R5 in COOLING_PROBLEM replay reports Normal (fitted tau ratio below warn 1.5 for this segment) while R4 catches the same anomaly — engine's own verdict; not tuned per instructions | Info | No |

---

## Section 7 — Final modified-file list

**Created**
- `backend/app/modules/replay/uploads.py` — CSV validation/storage/registry for CASE-26.
- `frontend/src/context/TransformerStatusContext.jsx` — authoritative Transformer anomaly status.
- `frontend/src/components/TransformerAnomalyFrame.jsx` — Transformer-only red anomaly frame.
- `docs/CSV_CASE26_MOTOR_REPLAY_THERMAL_STRESS_SYSTEM_AUDIT.md` — this document.
- `backend/uploads/replay_cases/CASE-26_e6804535aa_*.csv` + `baseline_precheck/uploaded_cases.json` — the registered dataset (runtime artifacts).

**Modified**
- `backend/app/modules/replay/cases.py` — merge CASE-26 into inventory; resolve USER_UPLOAD sources.
- `backend/app/modules/replay/router.py` — `POST /replay/cases/upload` (2 MB cap, UTF-8), CASE-26 replay-status write-back.
- `backend/app/modules/thermal_stress/router.py` — `source`/`case_id`/`run_id` labels on both branches.
- `backend/app/modules/motor/config.py` — `LIVE_FRESH_WINDOW_S`, `REPLAYABLE_SOURCES`.
- `backend/app/modules/motor/replay.py` — live-activity gate + mid-replay suspension, orphan reconciliation, source-run validation.
- `backend/app/modules/motor/simulation.py` — finalize MotorRun on completion.
- `backend/app/modules/motor/routes/replay_route.py` — `GET /motor/live/status`.
- `backend/tests/test_transformer_integration.py` — case-count contract (25 configured + optional CASE-26).
- `frontend/src/services/api.js` — `uploadReplayCsv`.
- `frontend/src/services/motor_api.js` — `getLiveStatus`.
- `frontend/src/components/ReplayControlPanel.jsx` — upload section + CASE-26 selection.
- `frontend/src/pages/motor/Replay.jsx` — run filtering, live-priority banner + disabled controls, suspension message, six-rule results panel.
- `frontend/src/pages/ThermalStress.jsx` — backend-driven trend, source badge, dedupe/gap handling.
- `frontend/src/pages/Dashboard.jsx`, `AIAnomalyDetection.jsx`, `LiveMonitoring.jsx`, `PredictiveMaintenance.jsx`, `TransformerDemo.jsx` — wrapped in `TransformerAnomalyFrame`.
- `frontend/src/index.css` — deep-black sidebar variables, `.anomaly-frame*` styles.
- `frontend/src/components/layout/Sidebar.jsx` — darker background class.
- `frontend/src/App.jsx` — `TransformerStatusProvider`.

**Deleted** — none.

---

## Section 8 — Final system status

- **Working**: all 25 Transformer cases; CSV upload → validation → CASE-26; CASE-26 through the unchanged L1→frozen-L2→L3 replay pipeline; Thermal Stress Index trend (LIVE and REPLAY, labelled); darker sidebar; Transformer-only red anomaly state driven by backend status (with WARMING_UP/UNAVAILABLE handled honestly); Motor replay repaired (complete replays, source-run validation, orphan reconciliation, six-rule results panel with weighted health and NOT_EVALUATED semantics); Motor replay start-gate and mid-run suspension during live ESP32 activity; existing APIs/WebSocket contracts unchanged.
- **Repaired**: P1–P7 from Section 2 (Motor replay truncation, never-finalizing simulations, REPLAY-as-source 404s, orphaned replays, missing live protection, invisible rule results, empty thermal trend).
- **Incomplete / NOT VERIFIED**: real-hardware ESP32 live streaming was not active during testing — the suspension logic was verified with one clearly-labelled, fully-removed test LIVE reading plus the authoritative freshness endpoint; a live hardware demo will exercise the same code path.
- **Could not be tested**: multi-day R6/R7 accumulation (needs ≥40 min / ≥60 min of continuous data — engine correctly reports NOT_EVALUATED before that).
- **Demonstration readiness**: **Ready**, with one operational rule — run exactly **one** backend instance against the SQLite DB (two instances' watchdogs kill each other's replays; documented in Section 6). DB ends in the clean CASE-01 state (`COMPLETED 413/413, health 75.9, risk LOW, L2 0.8338 < 1.2132`).
