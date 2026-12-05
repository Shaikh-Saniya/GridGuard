Motor Predictive Maintenance — Detailed Implementation Plan
==========================================================

> Historical plan. The motor module is complete. Paths were updated for the
> monorepo layout (`backend/app/modules/motor/`), but the plan describes the
> original build sequence rather than current architecture. See
> [`../architecture/backend-architecture.md`](../architecture/backend-architecture.md)
> and [`implementation-status.md`](implementation-status.md).

Purpose
-------

Implement an isolated motor predictive-maintenance module with a Dummy Feed first and an unchanged
ESP32-ready `/api/v1/motor/ingest` contract. The existing transformer REST APIs, database model,
ML training artifacts, Docker runtime behavior, and transformer ML prediction path must remain
unchanged. No existing transformer file may have behavior changed as part of motor feature work
except narrowly scoped shared application assembly/configuration changes that preserve transformer
behavior and are explicitly verified.

Repository baseline
-------------------

- Backend: FastAPI, SQLAlchemy, Alembic, Pydantic 2, PyJWT, ReportLab.
- Frontend: React 19, React Router 7, Vite 8, Tailwind 4, Recharts 3.
- Existing transformer entry point: `backend/app/main.py`.
- Existing database migration environment already derives runtime `DATABASE_URL` in
  `backend/alembic/env.py`.
- No backend test suite or motor package exists in the repository at present.
- Existing frontend has no login/register page; auth context is present.
- No implementation work is to begin under this plan until the plan is approved.

Hard guardrails
---------------

1. Create the motor implementation only under `backend/app/motor/` and `frontend/src/pages/motor/`,
   `frontend/src/components/motor/`, and the motor-specific service files.
2. Do not import or write `backend/app/models/sensor_reading.py`, transformer routes, or transformer
   ML services from motor code.
3. Do not modify transformer model artifacts, transformer anomaly logic, transformer health logic,
   transformer LSTM/scaler files, or transformer Docker `ML_MODE`.
4. Every motor row is isolated by `(motor_id, source, run_id, timestamp)`.
5. Valid motor sources are exactly `LIVE`, `DUMMY`, `RECORDED`, and `REPLAY`.
6. Invalid sensor readings must never reach features or rules. Store only raw/validity observability
   while forwarding `None` to calculations.
7. Every threshold is loaded from `backend/app/motor/motor_config.yaml` through typed
   `backend/app/motor/config.py`. No motor threshold literal may be duplicated in motor `.py`
   code.
8. Health and data quality are separate:
   - Health uses R1–R7 weights and bands only.
   - Data Quality is `valid_sensor_count / 5 * 100`.
   - Sensor validity never deducts health.
9. One ingest service is the only motor ingestion code path for LIVE, DUMMY, RECORDED, and REPLAY.
10. A protective trip is an override/latch, not a weighted rule.
11. No SIMULATED, DUMMY, or RECORDED row may be presented to the UI as LIVE. The source banner is
    derived from the current source and must never be inferred.
12. Shared application changes must be feature-isolated and have transformer regression verification.

Canonical units and contract
----------------------------

- Ambient temperature: °C
- Humidity: %RH
- Motor temperature: °C
- Current: mA
- Voltage: V
- Power: W
- Vibration count: integer
- PWM setting: integer
- Timestamp: ISO-8601 UTC with millisecond precision
- Current motor range: 0–3000 mA
- Dummy spike baseline: 1000 mA
- Dummy spike delta: 1500 mA
- Dummy spike final value: 2500 mA
- Spike threshold: 1000 mA of change per one-second elapsed period

The spike values are deliberately in-range so the validity short-circuit order reaches the SPIKE
check instead of rejecting the reading as OUT_OF_RANGE.

Core implementation structure
-----------------------------

Backend motor package:

```text
backend/app/motor/
  __init__.py
  config.py
  motor_config.yaml
  models/
  schemas/
  validity.py
  state_machine.py
  features.py
  physics.py
  baseline.py
  health.py
  data_quality.py
  protective.py
  rules/
  dummy_feed.py
  replay.py
  alerting.py
  ws.py
  service.py
  routes/
```

Frontend motor package:

```text
frontend/src/pages/motor/
  Monitor.jsx
  Rules.jsx
frontend/src/components/motor/
frontend/src/services/motor_api.js
frontend/src/services/motor_ws.js
```

Documentation structure:

```text
docs/project/overview.md
docs/project/implementation-status.md
docs/project/changelog.md
docs/project/known-issues.md
docs/architecture/decisions.md
docs/session-handoffs/
docs/phases/
```

Independent work package
========================

Independent work can begin before wiring and can be completed without real motor hardware:

1. Documentation baseline
   - Create `docs/project/overview.md` describing existing transformer functionality and the isolated
     motor module.
   - Create `docs/project/implementation-status.md` with implementation, tested, partial, unverified,
     pending, and failed sections.
   - Create `docs/project/changelog.md`, `docs/project/known-issues.md`, `docs/architecture/decisions.md`.
   - Create `docs/phases/phase-01.md` before phase work begins.
   - Create the first `docs/session-handoffs/session-001.md`.
   - Record the no-transformer-change constraint and the existing transformer prediction model as
     protected infrastructure.

2. Motor configuration model
   - Add typed Pydantic or dataclass configuration in `config.py`.
   - Add `motor_config.yaml` containing every threshold, weight, band, sample window, physics constant,
     protective value, persistence value, scenario default, and alert interval.
   - Fail startup for invalid configuration.
   - Required startup validations:
     - `starting_watchdog_s >= starting_min_s`
     - `starting_watchdog_s > 0`
     - Spike threshold is less than maximum current range
     - Health weights sum exactly to 100
     - Health bands are contiguous with no gaps or overlap
     - Required YAML sections and keys exist
     - Every source enum is one of the four allowed values
   - Add a read-only `/api/v1/motor/config` endpoint later, but keep config loading independent now.

3. Schema and database design
   - Define Pydantic ingest payload and response schemas.
   - Define source, state, rule, health, and data-quality types.
   - Design motor-only SQLAlchemy models.
   - Include no foreign-key relationship to transformer tables.
   - Add a motor migration revision that creates motor tables and CHECK constraints.
   - Preserve timestamps with millisecond precision and UTC behavior.
   - Ensure `motor_readings`, `motor_features`, and all source-specific tables carry both `motor_id`
     and `source`.

4. Unit-test foundation
   - Add Pytest configuration and motor test package.
   - Add SQLite test fixtures and Alembic test setup.
   - Add reusable factories for motor readings, runtime state, baselines, and rule results.
   - Add configuration-loader tests.
   - Add AST threshold scan and transformer-isolation static tests.

5. Frontend-independent API types and component shells
   - Add route shells for `/monitor` and `/monitor/rules`.
   - Add motor API/WS client modules only after endpoint contracts are stable.
   - Do not modify existing transformer routes or pages.
   - Create source-banner and health/DQ presentation components later in the frontend phase.

Independent documentation and test work is complete only when the repository can describe and verify
the contract before dependent services are implemented.

Dependent implementation sequence
=================================

Phase 1 — Foundation
--------------------

Objective:

- Add package skeleton, typed config, schemas, models, migration, and documentation baseline.

Work:

1. Create `backend/app/motor/__init__.py`.
2. Create `motor_config.yaml` and `config.py`.
3. Create motor Pydantic schemas:
   - ingest payload/response
   - run
   - rule
   - health
   - data quality
   - validity
4. Create SQLAlchemy models:
   - motor reading
   - motor feature
   - motor rule event
   - motor run
   - motor baseline
   - motor state event
   - motor health history
   - motor alert
   - motor alert hit history
   - motor runtime state
5. Create a motor Alembic revision with:
   - source CHECK constraints
   - rule-id CHECK constraints
   - level CHECK constraints
   - band/status/severity constraints
   - motor/source/time indexes
   - motor/run indexes
   - unique `(motor_id, source, metric)` baselines
   - unique `(motor_id, source)` runtime state
6. Update `backend/app/main.py` by mounting a motor router only. Do not alter transformer router
   registration or existing startup behavior.
7. Keep existing Alembic runtime database behavior. Verify that motor migration metadata is loaded
   without changing transformer migration revisions.
8. Add motor dependencies:
   - `pyyaml`
   - `numpy`
   - `pandas`
   - `pytest`
   - `pytest-cov`
   - `httpx`
   - `slowapi` only if rate limiting is needed for motor endpoints

Phase gate:

- Alembic upgrade/downgrade/upgrade succeeds in an isolated test database.
- Motor migration creates and removes only motor tables.
- Config loader passes all startup validation tests.
- No motor threshold literal appears outside YAML/config loader.
- Empty motor test suite passes.

Documentation update:

- Complete `docs/phases/phase-01.md`.
- Update implementation status, changelog, architecture decisions, known issues, and a session
  handoff.

Phase 2 — Validity, state machine, and feature calculations
------------------------------------------------------------

Validity:

1. Implement five independent sensor statuses:
   - DHT22 temperature
   - DHT22 humidity
   - DS18B20
   - INA219
   - SW420
2. Implement check order exactly:
   - NAN
   - OUT_OF_RANGE
   - FLATLINE
   - SPIKE
   - TIMEOUT
3. DS18B20 rejects `-127.0` and `85.0` as OUT_OF_RANGE.
4. Store `validity_status` JSON and raw values.
5. Never pass an invalid value to feature, rule, protective, or physics code.
6. Keep per-process sensor histories in locked deques and maintain last valid values/timestamps in
   runtime state for persistence/replay.

State machine:

- States: OFF, STARTING, RUNNING, COOLING, SENSOR_ERROR.
- Implement hysteresis using current fractions and durations from YAML.
- Implement:
  - STARTING watchdog at `starting_watchdog_s`
  - watchdog once per continuous STARTING episode
  - watchdog alert kind `RULE_WARNING`, rule ID `STARTUP_WATCHDOG`
  - SENSOR_ERROR recovery Path A to RUNNING, then Path B to OFF
  - protect against arbitrary state-order ambiguity
- Persist every state transition.

Starting rule matrix:

- R1 evaluated normally.
- R2, R3, R4 SKIPPED with reason `STARTING`.
- R5 SKIPPED with reason `SKIPPED_STATE`.
- R6/R7 evaluated unless an actual dependency is unavailable.
- SKIPPED evaluations preserve the persisted rule debounce state byte-for-byte.

Features:

- Median DHT22 temperature and humidity.
- EMA motor temperature.
- Three-reading means for current and voltage.
- Derived power in watts: `voltage_V * current_mA / 1000`.
- Use device power only within the configured 5% consistency bound.
- Vibration rate per minute.
- Delta temperature.
- OLS rise rate over 300 seconds and 30 samples.
- Cooling time constant fit in COOLING only.
- Abnormal cycle count based on 55°C reference plus the configured 20°C swing, or R3 threshold
  during heat-up, with a minimum gap.
- Rolling 60-minute degree-minutes.
- Lifetime degree-minutes.
- Persist every feature bundle and runtime state.

Tests:

- Validity for every reason code and DS18B20 forbidden markers.
- Every state transition.
- STARTING watchdog, one alert per episode, and both SENSOR_ERROR recovery paths.
- STARTING exact R1–R7 matrix.
- Median, EMA, OLS, cooling fit, abnormal cycle, degree-minute window/lifetime.
- SKIPPED debounce-state preservation.

Phase gate:

- Validity, state-machine, feature, and runtime-state tests pass.
- NaN/Inf reaches the validity layer and is never forwarded.

Documentation update:

- `phase-02.md`, implementation status, changelog, known issues, and session handoff.

Phase 3 — Physics, baselines, health, rules, protective, and DQ
----------------------------------------------------------------

Physics:

- Convert current from mA to amperes before `I²` calculations.
- Implement steady-state temperature, transient temperature, residual, EWMA, sigma, and CUSUM.
- Persist EWMA/CUSUM and other runtime state for restart/replay.

Baselines:

- Key: `(motor_id, source, metric)`.
- LIVE: cold start.
- DUMMY: seeded with minimum sample count.
- RECORDED: cold start.
- REPLAY: snapshot baseline copy.
- Cross-source reads are forbidden.
- Rolling window: 500 valid samples.
- Store mean, std, min, max, p50, p95, sample count, seeded, source, and update time.
- Baseline-dependent rules cannot cold-start after seeded DUMMY baselines.

Health:

- R1 5%, R2 18%, R3 17%, R4 20%, R5 12%, R6 10%, R7 18%.
- Severity factors: Normal 0, Warning 0.35, Critical 1.
- R2 suppresses R1 health penalty while R2 is Warning or Critical.
- Bands: Healthy ≥85, Good 70–<85, Degraded 50–<70, Poor 25–<50, Critical <25.
- UNAVAILABLE or SKIPPED makes status PROVISIONAL while contributing zero health penalty.
- Protective latch forces score 0, Critical band, and `PROTECTIVE_TRIP`.
- Highest active severity is separate from the band.

Data Quality:

- Five sensors and exact `valid / 5 * 100` formula.
- DQ never changes health.

R1–R7 final semantics:

- R1 high ambient.
- R2 high load plus high ambient.
- R3 abnormal rise rate.
- R4 excess temperature under normal load.
- R5 slow cooling.
- R6 abnormal repeated thermal cycles.
- R7 rolling window cumulative thermal stress.
- No Watch level remains. Use Normal, Warning, and Critical.

Rule behavior:

- Invalid required sensor: UNAVAILABLE/INVALID_INPUT.
- COLD_START: SKIPPED.
- STARTING: R2/R3/R4 SKIPPED.
- SKIPPED_STATE: R5 when not cooling.
- Shared persistence warn/crit/clear counters.
- Persist one rule event per evaluation.
- No skipped/unavailable evaluation changes persistence counters.

Protective:

- Casing trip: 85°C for three consecutive samples.
- Current trip: 1.5× rated current for two consecutive samples.
- Invalid sensor values cannot trip.
- Protective latch survives restart.
- Authenticated reset requires conditions clear for 30 seconds and at least three valid sensors.
- Protective alert stays active until reset.

Alert preview and escalation:

- Escalation is emitted when at least two rules are Critical within 60 seconds.
- Implement alert deduplication and hit-history behavior in Phase 5.
- Define alert status, acknowledged, and auto-cleared semantics only once in the alert service.

Tests:

- Physics, baselines, health exact acceptance values, all rule OK/warning/critical/skipped/unavailable
  branches, overlap, protective latch/reset, escalation, DQ separation.

Phase gate:

- Health exact values pass.
- R1–R7 tests pass.
- Transformer code is not imported or called.

Documentation update:

- Phase document and handoff.

Phase 4 — Ingest, Dummy Feed, Replay, and scenario control
-----------------------------------------------------------

Ingest:

- Pydantic payload validation.
- Reject out-of-order timestamp for the same motor/run pair with HTTP 422.
- New run ID resets timestamp sequence.
- Run validity, state, features, baseline, protective, R1–R7, health, DQ, and escalation.
- Use one SQL transaction for a single ingest.
- Commit before broadcast.
- Replay batches ten ingests per transaction.
- Broadcast WS after each successful committed replay row.
- Never echo internal exception text; log server-side and return correlation ID.

Dummy Feed:

- Implement all nine scenarios.
- Base current 1000 mA.
- Normal, high ambient, high load, restricted airflow, slow cooling, repeated cycling,
  sensor unplugged, spike, and flatline behavior.
- Scheduler starts/stops by run ID and uses the same `MotorService.process_ingest` path.

Replay:

- Read source DUMMY/RECORDED only.
- Generate a new replay run ID.
- Snapshot runtime and baseline state before replay.
- Restore EWMA, CUSUM, cycle state, degree-minute state, rule counters, last valid values/timestamps,
  calibration state, protective state, motor state, and last timestamp.
- Preserve original timestamps and milliseconds.
- Sleep according to source timestamp gaps and speed multiplier.
- Write only source REPLAY.
- Match at least 95% of rule status sequence.

Scenario routes:

- Start
- Stop
- Active list

Tests:

- Ingest happy path and invalid state.
- Out-of-order timestamp.
- Invalid sensor stored with validity JSON.
- Dummy scenarios.
- Replay state snapshot and 95% match.
- Original rows unchanged.

Phase gate:

- Ingest API, replay, and scenario tests pass.
- Manual smoke for spike, unplugged, flatline, and restricted airflow.

Documentation update:

- Phase document and handoff.

Phase 5 — WebSockets, read APIs, alerts, and auth integration
--------------------------------------------------------------

Motor WebSocket:

- Channel `motor:{motor_id}:source:{source}`.
- State channel `motor:{motor_id}:state`.
- Query-param JWT only when auth is required.
- Heartbeat every configured 20 seconds.
- Payload is a complete ingest response plus reading timestamp.
- Broadcast after commit only.
- No transformer WebSocket reuse.

Read APIs:

- Runs
- Run readings
- Readings latest/history
- Rule events
- Rule status
- Health
- State and state controls
- Baselines
- DQ
- Validity
- Config
- Alerts

Alert lifecycle:

- Alert kinds: RULE_WARNING, RULE_CRITICAL, ESCALATION, PROTECTIVE_TRIP.
- Watchdog also uses RULE_WARNING with `rule_id=STARTUP_WATCHDOG`.
- Status ACTIVE/CLEARED.
- Severity WARNING/CRITICAL.
- Separate acknowledgement fields.
- Deduplicate per motor/source/kind/rule/reason.
- Increment hit count only for qualifying new trigger events.
- Store evidence history in `motor_alert_hit_history`.
- Downgrade and clear under confirmed clear_n evaluations.
- SKIPPED/UNAVAILABLE never clear or refresh.
- DUMMY alerts suppressed by default.
- Protective alert only clears via authenticated reset.

Auth:

- Preserve existing auth behavior.
- Add motor-specific dev-token route only in non-production environments.
- Require bearer auth for protected motor control/ack/reset routes.
- Do not expose JWT secret or user password values.

Tests:

- WS payload and channel isolation.
- All read APIs and source filters.
- Alert lifecycle, hit history, transactional integrity, acknowledgements, protective reset,
  watchdog alerting, and alert filters.

Phase gate:

- WS and alert tests pass.
- Config endpoint is redacted.
- Dev-token route is disabled in production.

Documentation update:

- Phase document and handoff.

Phase 6 — Frontend
------------------

Routes:

- `/monitor`
- `/monitor/rules`

Monitor page:

- Sticky source banner derived from response.
- Motor and state chips.
- Separate health ring and DQ ring.
- Highest severity always visible.
- PROVISIONAL and protective-trip banners.
- Seven rule tiles.
- Live value cards and sparklines.
- Recharts four-chart layout.
- Scenario controls for DUMMY/REPLAY.
- Run list and replay controls.
- Alert filters and hit-history drawer.

Motor API and WS clients:

- Every motor fetch uses `motor_api.js`.
- All motor WS connections use `motor_ws.js`.
- WS fallback polling every three seconds.
- No `/api/v1/transformers/*` call from motor UI.
- Source banner never assumes LIVE.

Rules page:

- R1–R7, protective, and DQ cards.
- Threshold values from `/api/v1/motor/config`.
- Formula, inputs, protection purpose, and example reason.

Tests:

- Frontend build and lint.
- Manual source banner and controls smoke.
- Responsive layout smoke.
- No console errors in normal DUMMY and LIVE views.

Phase gate:

- `npm run build` and `npm run lint` pass.
- Manual smoke checklist passes.

Documentation update:

- Phase document and handoff.

Phase 7 — CSV, isolation, cleanup, and final safety checks
------------------------------------------------------------

CSV:

- Import `source=RECORDED` and new run ID.
- Report per-row line errors.
- Export exact ingest column order.
- Preserve UTC milliseconds.
- Test export/import/replay equivalence.

Isolation cleanup:

- Remove tracked `backend/venv/`.
- Remove tracked `.pyc` and `__pycache__`.
- Add ignore rules.
- Move committed secrets to environment references.
- Restrict CORS to configurable localhost origins.
- Add correlation-ID exception handling to shared app only if it preserves existing transformer
  behavior and is explicitly verified.
- Do not alter existing transformer `ML_MODE` or model runtime.

Isolation tests:

- No motor module import of transformer models.
- No motor route write to `sensor_readings`.
- Every motor row source passes CHECK constraints.
- Manual/DUMMY/RECORDED/REPLAY do not alter LIVE baselines.

Phase gate:

- Isolation tests pass.
- Cleanup git diff contains no unrelated deletions.
- Existing transformer tests, if present, pass.

Documentation update:

- Phase document and handoff.

Phase 8 — CI and final acceptance
---------------------------------

CI:

- Motor Pytest with 85% coverage.
- Ruff motor package/tests.
- Frontend lint/build.
- Transformer regression test command.
- Migration upgrade/downgrade/upgrade.
- Isolation and threshold AST scans.
- Frontend console smoke if available.

Acceptance:

- Dummy and LIVE source separation.
- NaN and invalid sensor behavior.
- All health/dq exact values.
- Protective trip/reset.
- Alert lifecycle and hit history.
- Replay runtime and baseline equality.
- CSV round trip.
- WebSocket payload.
- Hardware sender smoke test.
- Documentation complete and no stale implementation claims.

Documentation update:

- Final phase document.
- Implementation status.
- Changelog.
- Known issues.
- Session handoff with exact next work or final sign-off.

Cross-phase dependency graph
============================

Independent first:

- Documentation framework
- Typed configuration
- Pydantic contract
- SQLAlchemy models/migration
- Test fixtures
- AST isolation test structure

Then:

- Config -> validity
- Config -> state machine
- Validity -> features
- State + features -> physics
- Physics + features -> baselines
- Baselines -> R1–R7
- R1–R7 + protective -> health
- Ingest -> Dummy
- Ingest -> replay
- Ingest + runtime state -> alerts
- Ingest -> WS
- DB/API -> frontend
- Tests + cleanup -> CI

Implementation order summary:

1. Docs and contract
2. YAML/config and migration
3. Validity
4. State machine
5. Features
6. Physics/baselines
7. Health/DQ
8. Rules/protective/escalation
9. Ingest orchestration
10. Dummy scheduler/scenarios
11. Replay
12. WS/read APIs/alerts
13. Frontend
14. CSV/isolation/cleanup
15. CI/acceptance

Mandatory documentation workflow
--------------------------------

After every meaningful milestone and every phase:

1. Update `docs/phases/phase-NN.md`.
2. Update `docs/project/implementation-status.md`.
3. Update `docs/project/changelog.md`.
4. Add every significant mistake to `docs/project/known-issues.md`.
5. Add new decisions to `docs/architecture/decisions.md`.
6. Create or update a session handoff.

Each phase document must include objective, implemented features, files created/modified/deleted,
design decisions, dependencies/configuration changes, database/API changes, test commands and actual
results, errors and debugging attempts, unresolved issues, limitations, remaining tasks, and next
phase prerequisites.

Session handoff template must contain project context, current state, work completed, files changed,
mistakes/debugging, testing status, current problems, pending tasks, exact next step, and constraints
that future agents must preserve.

Do not mark planned work complete. A status may only be `Implemented`, `Tested`, `Partially tested`,
`Unverified`, `Pending`, or `Failed`.

Transformer protection verification
-----------------------------------

Before every major motor backend milestone:

- Confirm `backend/app/models/sensor_reading.py` is unchanged.
- Confirm transformer route files are unchanged.
- Confirm transformer ML model files and notebook are unchanged.
- Confirm `docker-compose.yml` retains existing transformer `ML_MODE=mock`.
- Run a focused baseline check against transformer startup, dashboard, and telemetry only if existing
  test tooling exists or add isolated smoke checks that do not alter the transformer implementation.

No implementation should proceed until this plan is approved.
