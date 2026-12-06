# GridGuard AI — Layer 1 Independent Rule-Based Safety Monitoring

Status: **implemented, tested, replayed and verified** (134 engine/API/persistence/replay tests pass; 55/55 existing backend regression tests still pass).

Layer 1 is an **independent, rule-based safety monitoring system**. It evaluates timestamped
transformer readings against fixed configured rules and never uses an anomaly score or any
machine-learning output. It has **no import of Layer 2 (LSTM-VAE), Layer 3, the dashboard, the
existing `backend/` package or `ml/`** — verified by an automated import scan
(`reports/layer1_final_verification.json`).

> **Scope note:** the implementation plan specifies `backend/layer1_safety/`; per the user's
> instruction it was built as this separate top-level folder so the existing backend is untouched.
> The FastAPI router stays mountable into the main app later without code changes here.

## 1. Architecture

```text
layer1_safety/
├── config/       rules.json + settings.json (validated at startup)
├── models/       reading, rule, rule_state, alert, device_status
├── engine/       validator, rule_evaluator, state_machine, stale_manager, alert_manager, safety_engine
├── persistence/  database (SQLite WAL), repositories, retry_manager
├── api/          routes, schemas, standalone FastAPI app
├── replay/       csv_replay_adapter (same engine as the API)
├── tests/        15 test modules (engine, persistence, API, replay)
├── scripts/      run_historical_replay.py, verify_layer1.py
└── reports/      machine-readable replay + verification reports
```

The engine (`layer1_safety.engine.safety_engine.SafetyEngine`) is directly importable; the API and
the CSV replay adapter use **exactly the same engine**. Processing pipeline per reading:

```text
validate (422) → pending/failed-persistence block (503) → duplicate/conflict (200/409)
→ ordering + interval (409) → gap handling (stale/timeout) → per-rule evaluation
(independent per device and per rule) → alert lifecycle → persistence commit
```

## 2. Rules (exact configuration)

All thresholds are **simulation/demo thresholds, not certified engineering protection limits**.

| Rule ID | Parameter | Activation | Recovery | Type | Classification |
|---|---|---:|---:|---|---|
| L1_ATI_HIGH | ATI | ≥42 °C | ≤39 °C | upper | provisional_demonstration_threshold |
| L1_OTI_WARNING | OTI | ≥45 °C | ≤42 °C | upper + critical tier (≥50 / ≤47) | provisional_demonstration_threshold |
| L1_DIFF_HIGH | OTI_ATI_DIFF | ≥8 °C | ≤6 °C | upper | provisional_demonstration_threshold |
| L1_CURRENT_HIGH | CURRENT_AGG | ≥150 A | ≤135 A | upper | data_derived_demonstration_threshold |
| L1_VOLTAGE_LOW | VOLTAGE_AGG | ≤220 V | ≥223 V | lower | data_derived_demonstration_threshold |
| L1_VOLTAGE_HIGH | VOLTAGE_AGG | ≥260 V | ≤257 V | upper | simulation_test_threshold |

Common settings (§5.1): `EXPECTED_INTERVAL_SECONDS=900`, accepted interval 840–960 s,
`N_ENTER=3`, `N_EXIT=2`, `MINIMUM_HOLD_SECONDS=0` (no minimum hold, no latching, no merge
window), `STALE_TIMEOUT_SECONDS=21600`, `MISSING_READINGS_TO_STALE=4`,
`DIFF_VALIDATION_TOLERANCE=0.01`, `source_timezone=Asia/Kolkata`.

## 3. Hysteresis, activation and recovery

* **Upper rules:** activation `value >= activation`; recovery `value <= recovery`; values in the
  band neither activate nor recover (e.g. 135–150 A holds an existing current alert ACTIVE).
* **Lower rule (voltage low):** activation `value <= 220`; recovery `value >= 223`.
* **Activation:** three **consecutive** valid readings meeting the activation condition create the
  alert (`started_at` = first abnormal reading, `confirmed_at` = third).
* **Recovery:** two **consecutive** valid readings meeting the recovery condition close the alert
  (`closure_reason=recovered`). Any interruption resets the relevant counter.
* Candidates never continue across a data gap, missing parameter, invalid parameter or restart
  without verified state restoration.

## 4. OTI WARNING/CRITICAL behaviour (§6.4)

One alert lifecycle, two severities — never two simultaneous OTI alerts:

* New alert: 3 consecutive readings ≥45 °C; if **all three** are ≥50 °C the alert is created
  directly as CRITICAL, otherwise WARNING.
* Escalation: while WARNING, 3 consecutive readings ≥50 °C escalate the same alert ID.
* Downgrade: while CRITICAL, 2 consecutive readings ≤47 °C downgrade to WARNING.
* Close: 2 consecutive readings ≤42 °C close either severity; for CRITICAL the **close condition
  is checked before the downgrade condition** (2×≤42 °C closes directly, never downgrades first).
* A CRITICAL alert that becomes STALE retains CRITICAL severity; resuming never silently
  downgrades. `initial_severity` and `current_severity` are both stored.

## 5. Data gaps, stale alerts and the six-hour timeout (§9)

* A gap is an interval **≥961 s** (exactly 840–960 s is accepted; ≤839 s is rejected as irregular).
* On a gap: candidate/recovery/escalation counters reset; ACTIVE alerts become STALE with
  `stale_since` = **last valid reading timestamp before the gap** (never the discovery time;
  set only once per stale episode).
* Timeout: `reading_timestamp - stale_since >= 21600` closes the alert with
  `closure_reason=stale_timeout` — **never described as recovery**. Post-timeout abnormal readings
  start a fresh candidate (new alert ID after 3 readings).
* Resumption before the timeout: activation/hysteresis readings resume the same alert ID (status
  ACTIVE, original `started_at`, severity preserved); recovery readings resume the recovery
  process at count 1.
* Live mode: a background sweeper thread (configurable interval) performs the same stale/timeout
  logic from the last valid reading without any API request.
* Replay: timeouts are evaluated from **source timestamps only**; end-of-stream never invents a
  reading, and an unresolved stale alert stays STALE unless an explicit replay end timestamp is
  supplied.

## 6. Missing and invalid data (§10)

* Data quality is separate from rule state: `VALID / MISSING / INVALID / STALE`.
* A missing parameter: rule not evaluated, candidate reset, recovery counters untouched, existing
  alert preserved; after 4 consecutive missing readings its alert becomes STALE
  (`parameter_unavailable`, `stale_since` = last valid value for that parameter).
* Missing values are **never converted to zero**.
* `OTI_ATI_DIFF` is validated against `OTI − ATI` within ±0.01; a conflict marks the parameter
  INVALID (rule skipped, other rules continue); missing ATI/OTI makes the difference UNKNOWN.
* Invalid timestamps, non-finite numbers, bad types and empty device IDs are rejected (HTTP 422)
  without mutating state.

## 7. Timestamps and timezone (§8)

`source_timezone=Asia/Kolkata` is the project convention for the supplied dataset. Naive source
timestamps are interpreted in that zone and converted to UTC for ordering, persistence and
elapsed-time math; both the source timestamp and the normalized UTC timestamp are returned.
Timestamps carrying an explicit offset are respected as supplied and flagged when they differ from
the source convention — never silently reinterpreted.

## 8. Persistence and failure behaviour (§11)

* Standalone SQLite database (`WAL`, finite `busy_timeout`, `BEGIN IMMEDIATE` transactions).
  Note: SQLite serializes writes at the database level even though application locks are per device.
* Per-reading transaction commits reading identity (idempotency), all rule states and all alerts.
* Failed write: the result is returned with `persisted=false`, `monitoring_status=DEGRADED`;
  the exact input + computed transition is stored as a retryable pending write; bounded retries
  (`MAX_PERSISTENCE_ATTEMPTS=5` within 60 s, bounded backoff) — never unbounded.
* While a write is pending (or retries are exhausted), further readings for that device return
  **HTTP 503** (`device_write_pending` / `device_monitoring_failed`) and are **not consumed**.
* Retry exhaustion sets `MONITORING_FAILED`; the in-memory health response exposes the failure
  even if the database stays unavailable. Recovery requires successful reconciliation of the
  pending write; otherwise the device stays `MONITORING_FAILED`. Uncertain state after a crash is
  never reported as NORMAL (restored devices with unresolved pending writes come back DEGRADED).

## 9. API (§14)

Standalone app: `layer1_safety.api.app.create_layer1_app()` (independent of `backend/app`;
existing generic `/health` is not duplicated).

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/layer1/health` | Overall Layer 1 health (status, config version/hash, devices) |
| GET | `/layer1/devices/{device_id}/health` | Device monitoring health + rule states |
| POST | `/layer1/readings` | Process one reading (200 / 409 / 422 / 503) |
| POST | `/layer1/readings/batch` | Process a batch (max 500), per-device timestamp order, per-item results with original positions |
| GET | `/layer1/alerts` | List alerts (filters: `device_id`, `rule_id`, `status`) |
| GET | `/layer1/alerts/{alert_id}` | One alert with full history |
| POST | `/layer1/alerts/{alert_id}/reset` | Explicit administrative reset (`closure_reason=administrative_reset`) |

Example:

```bash
curl -X POST http://localhost:8000/layer1/readings -H "Content-Type: application/json" -d \
  '{"device_id":"T1","timestamp":"2019-07-04T17:15:00","ATI":30,"OTI":36,"OTI_ATI_DIFF":6,"CURRENT_AGG":100,"VOLTAGE_AGG":240}'
```

Run locally:

```bash
python -c "import uvicorn; from layer1_safety.api.app import create_layer1_app; uvicorn.run(create_layer1_app(), port=8000)"
```

## 10. CSV replay (§16)

```bash
python -c "from layer1_safety.replay.csv_replay_adapter import replay_csv; from layer1_safety.engine.safety_engine import SafetyEngine; from layer1_safety.models.rule import RuleSet; import json; from pathlib import Path; e=SafetyEngine(RuleSet.load('layer1_safety/config')); print(json.dumps(replay_csv(e, r'ml/conditional_lstm_vae/layer2/gridguard_layer2/backend/data/processed/model_ready/training_ready.csv'), indent=2))"
```

The adapter maps the dataset columns to the reading schema, preserves source timestamps, applies
the configured timezone, sorts per device, and feeds readings through the **same engine as the
API** (verified: API and direct-engine replay produce identical alerts).

## 11. Test commands and results (§18)

```bash
python -m pytest layer1_safety/tests -q          # 134 passed
python layer1_safety/scripts/run_historical_replay.py
python layer1_safety/scripts/verify_layer1.py     # independence/determinism/API-equivalence
python -m pytest backend/tests -q                 # 55 passed (existing backend untouched)
```

Executed results: **134/134 Layer 1 tests pass** (rules, state machine, timestamps, missing data,
stale timeout, OTI escalation, multi-device, persistence failures, API, replay). Every test in
§18.1–§18.8 that applies to the implemented scope was executed; none were skipped or weakened.

## 12. Historical replay findings (§17, §20)

Full replay of `training_ready.csv` (17,164 readings, configuration
`layer1_settings_v1/layer1_rules_v1`, hash `5f6c7957…`):

| Metric | Observed | §17 comparison |
|---|---|---|
| Accepted readings | 17,164 (0 rejected, 0 duplicates) | — |
| Data gaps | 349 (max ≈806.8 h) | gap-aware handling active |
| L1_CURRENT_HIGH alerts | **54**, months 07:8 / 08:20 / 09:16 / 10:10 | 54 — **exact match**, concentrated July–October |
| L1_OTI_WARNING alerts | **43** | ~43 — match |
| OTI CRITICAL (direct/escalated) | 2 | ~7 — see investigation below |
| L1_VOLTAGE_LOW alerts | 17, **all started 2019-07…2019-10, none in Dec–Apr** | absent in Dec–Apr; Dec–Apr min 237.0 V — **match** |
| L1_VOLTAGE_HIGH alerts | 0 (dataset max 258.8 V) | absent — match |
| L1_DIFF_HIGH / L1_ATI_HIGH | 38 / 14 | no comparison values given |

Investigated differences (documented, not tuned away):

1. **OTI CRITICAL count (2 vs ~7):** the simplified replay counted alerts by *peak* value; this
   engine promotes to CRITICAL only after three **consecutive** readings ≥50 °C. 21 alerts peaked
   at ≥50 °C without three consecutive readings and therefore remain WARNING by specification.
2. **Gap-affected alerts:** the gap-aware engine resets counters and marks interrupted alerts
   STALE (47 alerts had a stale episode), so per-alert gap effects differ from the simplified
   count of 15 for current alerts.

## 13. Limitations and threshold classification (§20)

* No physical transformer or IoT hardware was connected; inputs are historical/simulated.
* All thresholds are demonstration settings, not certified engineering protection limits.
* The 220/223 V threshold is data-derived; its alert frequency is **not** independent evidence of
  voltage-fault detection.
* Current alerts concentrate in July–October in the supplied data; a lack of alerts in
  November–April does not prove every abnormal condition is detected.
* The 260/257 V rule is a simulation test rule (historical readings never activate it).
* A historical replay does not establish real-world protection performance.
* A persistence failure can temporarily make monitoring unavailable; the system exposes that state
  (DEGRADED / MONITORING_FAILED, HTTP 503) instead of claiming normal operation. An in-memory
  failure status cannot survive a complete process crash if the database is unavailable; uncertain
  state after restart is never reported as NORMAL.
* Layer 1 contains no anomaly scores and no machine learning; it operates independently of
  Layer 2 and Layer 3 by construction and by verified import scan.
