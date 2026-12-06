# GridGuard AI — Layer 3 Future Integration Contract

**Status:** contracts prepared (v1.0.0). **Layer 3 itself is NOT implemented** per the binding
scope restriction: no event engine, correlation, notifications, APIs, dashboard or database for
Layer 3 exist anywhere in this repository.

This document explains how a future Layer 3 module can consume Layer 1 and Layer 2 outputs
**without changing either layer's internal implementation**.

## 1. Contract files (versioned JSON Schemas, draft-07 subset)

| File | `$id` | Purpose |
|---|---|---|
| `ml/conditional_lstm_vae/contracts/layer1_output.schema.json` | `gridguard/layer1_output/1.0.0` | One Layer 1 rule-based alert record |
| `ml/conditional_lstm_vae/contracts/layer2_output.schema.json` | `gridguard/layer2_output/1.0.0` | One Layer 2 inference/scoring record (per reading) |
| `ml/conditional_lstm_vae/contracts/common_metadata.schema.json` | `gridguard/common_metadata/1.0.0` | Shared metadata envelope for every record |

Validation helper: `gridguard_lstm_vae.contracts.validate_against_schema(instance, schema)`
(dependency-free draft-07 subset validator; raises `ContractValidationError`).
Mappers: `layer1_alert_to_contract`, `layer2_output_to_contract`, `build_common_metadata`.
Schema-validation tests: `ml/conditional_lstm_vae/scripts/test_contracts.py` (9 passed).

## 2. Layer 1 output (produced by `layer1_safety`, unchanged)

Required fields: `contract_version`, `alert_id`, `device_id`, `rule_id`, `rule_name`,
`parameter`, `status` (`ACTIVE|STALE|CLOSED`), `severity` (`warning|critical`), `started_at`,
`confirmed_at`, `source_timezone`. Optional (nullable): `closed_at`, `peak_value/peak_at`,
`trough_value/trough_at`, `stale_since`, `stale_reason`, `closure_reason`
(`recovered|stale_timeout|administrative_reset|null`), `initial_severity`, `data_quality`,
`layer1_health`. Activation/recovery counters and full alert history stay inside Layer 1's own
API/persistence; Layer 3 may read them but **may not change their meaning**.

Binding architecture rules a future Layer 3 must honour (already unit-tested on the Layer 2
side in `scripts/test_phase3_logic.py`):

1. Layer 1 is authoritative and runs independently; its alerts are never suppressed, delayed,
   or reinterpreted because a Layer 2 score is normal.
2. A Layer 2 anomaly event is an **additional** warning only.
3. The original source of every record is preserved (`source: "layer1"` / `"layer2"`).
4. Combined status is one of `layer1_only`, `layer2_only`, `both`, `neither`
   (`gridguard_lstm_vae.layer_integration.combined_status`).

## 3. Layer 2 output (produced by `gridguard_lstm_vae.layer2_runtime.Layer2Runtime`)

Required: `contract_version`, `device_id`, `timestamp`, `inference_status`
(`ok|warming_up|invalid_input|unavailable`), `model_version`, `threshold_version`.
Nullable by design until a full valid window exists: `window_start`, `window_end`,
`endpoint_timestamp`, `segment_id`, `overall_score`, `feature_errors`, `threshold`,
`event`. `anomaly_status`: `normal | exceedance_pending_confirmation | event_active |
unavailable`. `threshold_status` is always `provisional` for the current frozen configuration.

Guarantees (verified in `artifacts/reports/phase5/layer2_standalone_verification.json`):
a valid window requires **96 consecutive valid readings**; until then `overall_score` is `null`
and `inference_status` is `warming_up`; invalid input never enters the buffer; a timestamp gap
clears the buffer and resets the event tracker; identical inputs produce identical outputs.

## 4. Common metadata envelope

Every record may be shipped with the shared envelope (`build_common_metadata`):
`device_id`, `source_timestamp` (original text), `normalized_timestamp` (UTC ISO),
`timezone_convention` (project default `Asia/Kolkata`), `input_validity`
(`VALID|MISSING|INVALID|UNKNOWN`), `data_quality`, optional `replay_session_id`, and
`source_identity` (`layer`, `component`, `record_id`). Missing, stale, unknown or failed states
are **explicit values** — never represented as NORMAL.

## 5. How a future Layer 3 consumes these contracts

1. Subscribe to Layer 1 alert records (from the existing Layer 1 API/persistence) and validate
   each against `layer1_output.schema.json`.
2. Subscribe to Layer 2 records from `Layer2Runtime.feed_reading` outputs and validate against
   `layer2_output.schema.json`.
3. Attach `common_metadata` to every record and validate against `common_metadata.schema.json`.
4. Maintain its own event lifecycle (`NORMAL → CANDIDATE → ACTIVE → RECOVERING → CLOSED`) for
   Layer 2 anomalies, reusing the same rules as the calibration/runtime state machine
   (`gridguard_lstm_vae.events.EndpointEventTracker` / `run_event_logic` — equivalence is
   test-verified). Layer 3 must not invent new thresholds, minimum holds or merge gaps.
5. Correlate Layer 1 alerts with Layer 2 events only when device identity matches, the time
   relationship satisfies documented criteria, and event types are compatible; preserve the
   original source event IDs.
6. Never block Layer 1 delivery on Layer 3 availability: Layer 1 records its alerts
   independently (verified by the Layer 1 persistence/API tests).

## 6. Versioning and compatibility

- Contract version field: `contract_version: "1.0.0"` on every record; schemas carry matching `$id`s.
- Additive changes (new optional fields) bump the minor version; removing/renaming fields or
  narrowing enums bumps the major version and requires migration on the consumer side.
- Both producers keep their internal implementations unchanged by this contract; the mappers in
  `gridguard_lstm_vae.contracts` are the only coupling point.

## 7. Test evidence

- `python -m pytest ml/conditional_lstm_vae/scripts/test_contracts.py -q` → **9 passed**
  (real Layer 1 engine alert maps and validates; Layer 2 warming-up/scored/invalid/event states
  map and validate; invalid enum values are rejected; metadata envelope validates).
- Layer 2 standalone verification: `artifacts/reports/phase5/layer2_standalone_verification.json`.
- Layer 1 independence: `layer1_safety/reports/layer1_final_verification.json` (no Layer 2/3 imports).
