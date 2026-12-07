# Transformer logical verification report

## Acceptance status

**PARTIALLY VERIFIED — acceptance criteria are not all met.** All 25 registered sensor-source cases now complete through the production replay API and persist their replay rows. This verifies replay coverage and the case-specific assertions listed below; it does not prove that every original state-only Layer 3 demo case has equivalent sensor-driven behavior, every inference failure mode, or browser WebSocket agreement.

The frozen model, scaler, threshold, feature order, window size, and safety-rule thresholds were not changed.

## Logic inventory

### Layer 1: configured safety rules

Source of truth: [rules.json](layer1_safety/config/rules.json), [settings.json](layer1_safety/config/settings.json), and [safety_engine.py](layer1_safety/engine/safety_engine.py).

Comparisons are inclusive. Ordinary rules need three consecutive activation readings and two consecutive recovery readings. The hysteresis region between the activation and recovery limits keeps an active alert active.

| Rule | Input and activation | Recovery | Expected-versus-actual | Evidence |
|---|---|---|---|---|
| `L1_ATI_HIGH` | `ATI >= 42 degC` | `ATI <= 39 degC` | Below, exact, and above activation; exact/past recovery; 3-in activation and 2-in recovery behave as configured. **PASS** | Parameterized boundary/lifecycle cases in `layer1_safety/tests/test_rules.py` |
| `L1_OTI_WARNING` | `OTI >= 45 degC` warning; `OTI >= 50 degC` critical | Warning closes at `<= 42 degC` for 2 readings; critical downgrades at `<= 47 degC` for 2, or closes at `<= 42 degC` for 2. Close is checked before downgrade. | Warning and critical persistence, escalation, downgrade, close, and duplicate alert cases behave as configured. **PASS** | `layer1_safety/tests/test_critical_escalation.py`, `test_severity_history.py`, `test_rules.py` |
| `L1_DIFF_HIGH` | `OTI_ATI_DIFF >= 8 degC`; supplied difference is checked against `OTI - ATI` within `0.01` | `OTI_ATI_DIFF <= 6 degC` | Inclusive activation/recovery boundaries and invalid derived-difference handling are tested. **PASS** | `layer1_safety/tests/test_rules.py`, `test_missing_data.py` |
| `L1_CURRENT_HIGH` | `CURRENT_AGG >= 150 A` | `CURRENT_AGG <= 135 A` | Below, exact, above, hysteresis, activation, and recovery cases behave as configured. **PASS** | Parameterized cases in `layer1_safety/tests/test_rules.py` |
| `L1_VOLTAGE_LOW` | `VOLTAGE_AGG <= 220 V` | `VOLTAGE_AGG >= 223 V` | Inclusive lower-bound activation and recovery cases behave as configured. **PASS** | Parameterized cases in `layer1_safety/tests/test_rules.py` |
| `L1_VOLTAGE_HIGH` | `VOLTAGE_AGG >= 260 V` | `VOLTAGE_AGG <= 257 V` | Inclusive upper-bound activation and recovery cases behave as configured. **PASS** | Parameterized cases in `layer1_safety/tests/test_rules.py` |

Additional configured behavior: expected sample interval is 900 seconds, accepted range is 840–960 seconds, stale timeout is 21,600 seconds, four missing readings can mark a parameter stale, source timezone is `Asia/Kolkata`, and alert latching is disabled. Missing, invalid, stale, duplicate, timestamp, persistence-retry, critical-escalation, and multi-device paths are represented in the Layer 1 suite. A combined reading activates several rules independently, and recovering one rule does not clear an unrelated active rule.

The earlier consolidated Transformer verification command reported **182 passed, 1 warning**; the directly focused rule suite reported **57 passed**. After the Layer 2 rolling-buffer fix, `pytest backend/tests/test_transformer_integration.py -q` reported **13 passed**. The expanded Layer 3 lifecycle/combination module reported **10 passed, 1 warning**. An explicit acknowledgement API lifecycle was not independently verified as part of this acceptance pass.

### Layer 2: frozen LSTM-VAE

Sources: [layer2_runtime.py](ml/conditional_lstm_vae/gridguard_lstm_vae/layer2_runtime.py), [scoring.py](ml/conditional_lstm_vae/gridguard_lstm_vae/scoring.py), [events.py](ml/conditional_lstm_vae/gridguard_lstm_vae/events.py), and the approved checkpoint/scaler/threshold artifacts.

The runtime uses model `phase2_selected/C`, feature order `ATI, OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG`, and a 96-reading rolling window. The approved entry threshold is `1.2131887987199024` (provisional; selected from the calibration data). It scales the five named features with the approved scaler and runs deterministic inference using the model's latent mean. For each endpoint:

`overall_score = mean((reconstruction - scaled_input) ** 2)` over all 96 time steps and five features.

Feature-level errors are the corresponding mean squared reconstruction errors per feature. The event entry comparison is strict: `score > threshold`; equality is not an entry exceedance. The configured temporal policy is 9 consecutive entry exceedances, exit threshold `0.80 * entry_threshold`, and 3 consecutive endpoints strictly below the exit threshold. Equality at the exit threshold remains within hysteresis.

| Required behavior | Expected-versus-actual | Evidence / status |
|---|---|---|
| Approved feature mapping/order | Named inputs map to the approved five features in order. **PASS** | `test_frozen_layer2_maps_named_features_in_approved_order` |
| 96-reading window and slide | Fewer than 96 returns warm-up; exactly 96 produces actual inference. The 97th reading drops the oldest row, keeps the buffer at 96, and scores the same retained window within `1e-12` on an isolated device. **PASS** | Strengthened `test_frozen_layer2_96_window_real_inference` |
| Threshold below/equal/above | Entry uses `>`; equality is normal for entry. Exit uses `< 0.80*T`; equality remains active. **PASS** for the event tracker boundary tests. | `test_entry_threshold_is_strict_and_uses_approved_persistence_policy`, Phase 3 logic suite |
| Invalid and out-of-order input | Invalid/model-unavailable results are reported as unavailable/invalid, not healthy. Non-increasing timestamps are rejected without discarding the valid buffer. **PASS** | `test_frozen_layer2_load_failure_is_reported_as_unavailable`, `test_frozen_layer2_rejects_out_of_order_timestamp_without_resetting_window` |
| Approved anomalous examples | CASE-11 and CASE-12 use the configured validation/calibration segments and produced the expected Layer 2 incident outcomes in the 25-case runner. **PASS** for those references only. | 25-case runner below |
| Scaler/runtime compatibility | Inference ran, but emitted an `InconsistentVersionWarning`: scaler artifact metadata says scikit-learn 1.6.1 while runtime is 1.9.1. **RISK — NOT RESOLVED** | Real inference test output |

### Layer 3: correlation, lifecycle, persistence

Sources: [engine.py](backend/app/modules/incidents/engine.py), [repository.py](backend/app/modules/incidents/repository.py), [adapters.py](backend/app/modules/incidents/adapters.py), and [constants.py](backend/app/modules/incidents/constants.py).

- Source timestamps are normalized to UTC; the original timestamp text/timezone are retained when supplied.
- Layer 1 severity remains authoritative. Open Layer 1 events determine unified severity; a Layer 2-only event gets the Layer 3 default severity `WARNING`.
- State-only Layer 2 snapshots (warming-up, normal, candidate, unreliable, unavailable) do not create incidents. Data quality remains distinct (`NORMAL`, `STALE`, `UNRELIABLE`, `UNAVAILABLE`).
- Correlation requires an explicit association rule plus the same device, same demo run, and overlapping open-event intervals. Interval overlap alone is not enough.
- Unified status is `ACTIVE` for an active Layer 1 source, `STALE` for a stale Layer 1 source, `ACTIVE` for confirmed/active Layer 2 sources, `RECOVERING` for recovering Layer 2 sources, and otherwise `CLOSED`.

A verification gap was found and corrected: a source event with no `event_start_at_utc` previously fell back to a fingerprint containing the changing snapshot time, and event identity resolution copied prior mutable state fields. This could create a second incident or suppress a severity update. Event fingerprints now retain a stable event identity within the run when the start time is absent; a later-known start is bound to the same event. Identity resolution now preserves identity metadata only and accepts the current status/severity/snapshot timestamp. The regression also corrected its fixture to use the actual Layer 1 `current_severity` contract.

The following contract-level cases pass the Layer 3 adapter/decision/persistence path. The six normal/warning/critical combinations use canonical Layer 1 alerts and Layer 2 output payloads; the anomaly payloads here verify Layer 3 decision behavior, not a new model inference. Actual frozen inference is covered separately above and by CASE-11/12.

| Input scenario | Layer 1 output | Layer 2 output | Expected decision | Actual / database-persisted result | Result and evidence |
|---|---|---|---|---|---|
| 1. Normal + normal | No safety event | `NORMAL` state | No incident | No unified incident; the Layer 2 normal state snapshot is persisted. | **PASS**, `test_layer3_layer1_layer2_combinations_persist_expected_decision[None-False-0-None]` |
| 2. Warning + normal | Active `WARNING` | `NORMAL` state | Active warning | One persisted `ACTIVE/WARNING` incident with Layer 1 authority. | **PASS**, parameterized Layer 3 combination test |
| 3. Critical + normal | Active `CRITICAL` | `NORMAL` state | Active critical | One persisted `ACTIVE/CRITICAL` incident with Layer 1 authority. | **PASS**, parameterized Layer 3 combination test |
| 4. Normal + anomaly | No safety event | Confirmed Layer 2 anomaly | L2-only warning | One persisted `ACTIVE/WARNING` incident with Layer 3 default severity. | **PASS**, parameterized test; CASE-11/12 actual inference references |
| 5. Warning + anomaly | Active `WARNING` | Confirmed anomaly, overlapping interval | Merge only with explicit association; retain L1 authority | One persisted `ACTIVE/WARNING` incident; repeated L2 ingest retains one L2 source row. | **PASS**, parameterized Layer 3 combination test |
| 6. Critical + anomaly | Active `CRITICAL` | Confirmed anomaly, overlapping interval | Merge only with explicit association; retain L1 authority | One persisted `ACTIVE/CRITICAL` incident. | **PASS**, parameterized test; CASE-16 |
| 7. Simultaneous L1 rules | Two active warning rules | No L2 event | Evaluate independently absent association | Two distinct persisted active incidents. | **PASS**, `test_simultaneous_layer1_rules_create_independent_incidents` |
| 8. Repeated L2 anomaly | No safety event | Same confirmed event ingested twice | No duplicate event/incident | One active incident and one L2 source row. | **PASS**, parameterized Layer 3 combination test |
| 9. Anomaly recovery | No safety event | `CONFIRMED -> RECOVERING -> CLOSED` | Recover, then close | Same incident transitions `ACTIVE -> RECOVERING -> CLOSED`; one source row persists. | **PASS**, `test_layer2_anomaly_recovery_closes_persisted_incident` |
| 10. Safety-event recovery | Active warning then closed | No L2 event | Close after Layer 1 recovery | Persisted incident closes against the same source identity. | **PASS**, `test_layer1_recovery_closes_incident_and_new_event_reactivates_separately` |
| 11. Stale/unavailable input | Stale or no L1 event | `STALE` / `UNAVAILABLE` | Preserve distinct quality state | CASE-21/23 preserve the corresponding status/reason. | **PASS**, 25-case runner |
| 12. Unreliable input | No L1 event | `UNRELIABLE` / confirmation suspended | Do not normalize to healthy | CASE-15/22 preserve `UNRELIABLE`. | **PASS**, 25-case runner |
| 13. Duplicate source event | Same L1 event updates warning to critical | No L2 event | One source identity; update severity | One source row and incident; persisted critical history is retained. | **PASS**, lifecycle test; CASE-19 |
| 14. Related events | Active L1 event | Confirmed overlapping L2 event | Merge under explicit rule only | Same incident; L1 severity remains authoritative. | **PASS**, parameterized test; CASE-16 |
| 15. Unrelated events | Two non-overlapping active L1 events | No L2 event | Keep unrelated events separate | Two active incidents persist on the same device/run, even with an explicit rule. | **PASS**, `test_unrelated_nonoverlapping_sources_on_same_device_do_not_merge` |
| 16. Severity escalation | Same L1 event: warning then critical | No L2 event | Escalate and record history | Same incident is `CRITICAL`, history is `WARNING -> CRITICAL`, critical episode count is 1. | **PASS**, `test_layer3_lifecycle_creation_escalation_recovery_and_isolation` |
| 17. Severity downgrade | Same L1 event: critical then warning | No L2 event | Downgrade without erasing critical history | Severity becomes warning; critical episode remains counted and has an exit timestamp. | **PASS**, CASE-18; critical-episode lifecycle test |
| 18. Closure/reactivation | First L1 event closes; new event ID starts later | No L2 event | Close first incident and create a distinct reactivation incident | Two persisted incidents: one `CLOSED`, one `ACTIVE`, with distinct IDs. | **PASS**, `test_layer1_recovery_closes_incident_and_new_event_reactivates_separately` |

The original 25-case Layer 3 scenario runner remains separate and previously reported **25/25 passed**; it is state/scenario evidence, not sensor replay evidence. Sensor replay now has 25 registered sources: CASE-01–05 reuse the same authentic Baseline A segment (413 rows each); CASE-06–10 use deterministic synthetic rule-boundary streams; CASE-11/12 use authentic validation/calibration segments (362/360 rows); CASE-13–25 use deterministic synthetic sensor streams. Synthetic source files use the six-column model-ready schema, Asia/Kolkata naive timestamps, 15-minute sampling, and documented engineering units. CASE-25 has 95 rows intentionally to test warm-up.

`pytest backend/tests/transformer/test_case_source_replay_acceptance.py -q` completed **26 passed, 9 warnings** on a disposable SQLite database: one source-registry/schema test plus one production `/api/v1/replay` execution for each case. Each execution completed, processed and persisted the registered row count, preserved run/device isolation, ran six Layer 1 evaluations for valid readings, and persisted actual Layer 2 inference where a 96-reading window was available. Targeted assertions also verified the expected normal baseline behavior (CASE-01–05), actual Layer 1 activations (CASE-06–10, 16, 18, 20), actual Layer 2 confirmed events and Layer 3 persistence (CASE-11/12), OTI downgrade (CASE-18), duplicate reading handling (CASE-19), malformed/missing input handling (CASE-22/23), and the 95-reading warm-up limit (CASE-25).

This replay evidence does **not** make the original non-sensor Layer 3 scenarios equivalent to CSV-driven behavior. In particular, the original CASE-15 expects an `UNRELIABLE` state, while a missing sensor feature in replay is treated as unavailable input; candidate/recovering event state, stale/unreliable quality, cross-layer association, L2-close/L1-open, and recovery semantics for CASE-13–17 and CASE-20–24 are not all asserted against their original scenario expectations through the replay CSVs. Those requirements remain open rather than being inferred from successful replay completion.

## End-to-end evidence and remaining acceptance gaps

Verified backend path: live sensor payload -> Layer 1 validation/rules -> frozen Layer 2 inference -> Layer 3 persistence -> Layer 2 history API. The 25 replay sources were run through the production replay start/status/events endpoints with a disposable DB. Replay controls, event sequence catch-up, 0.5x/1x/2x/5x/fast cadence, and worker-loss recovery from the persisted index are covered by targeted tests. Recovery rebuilds the isolated Layer 2 buffer by replaying the committed event prefix and does not reprocess the last committed source row. The FE12 browser session displayed actual Transformer telemetry, including all returned sensor fields, and Motor readings/features/rule results. Direct Transformer WebSocket ping/pong and Motor WebSocket handshake checks passed. No telemetry write was sent to the already-running local backend, so equality for a newly persisted event across database, REST, pushed WebSocket frame, and rendered UI remains **NOT VERIFIED**.

The browser check observed React StrictMode cancel the first development socket before establishment; a subsequent Transformer socket remained connected and received the direct ping/pong. Motor's WebSocket handshake succeeded. These checks do not prove a live telemetry broadcast was rendered.

Fresh disposable SQLite migration check: `alembic upgrade head` completed through `e6f7a8b9c0d1`; required replay, Layer 1 state, and Layer 3 tables were present. The Layer 3 identity correction changes fingerprints in application logic only and requires no schema migration. Threshold calibration is limited to 378 windows / 94.5 endpoint-hours from five contributing segments with overlapping stride-1 windows; this threshold is not a guaranteed false-alarm rate.

## Fixes made in this verification pass

- Stable Layer 3 source-event identity for missing/late start timestamps; preserve mutable incoming status, severity, and snapshot time.
- Stronger Layer 3 severity/persistence regression using the real `current_severity` field and exact expected result.
- Bound the frozen Layer 2 per-device buffer to 96 readings; the 97-row test checks slide retention and repeat inference.
- Replay worker-loss recovery that rebuilds frozen Layer 2 state and resumes from the committed position.
- Registered the 25-case replay inventory with seven authentic source mappings and 18 deterministic synthetic CSV sources; source type and provenance notes are returned by the replay inventory API.
- Added a reproducible generator and actual replay API acceptance tests for every case.
- Normalized nested pandas/numpy values in replay and Layer 3 JSON payloads; a CASE-12 source previously failed at row 276/360 when a pandas `Timestamp` reached the SQLite JSON column.
- Corrected CASE-19's generated duplicate row so both its timestamp and payload exactly match the prior reading.
- FE12 WebSocket clients no longer reconnect after intentional disconnect/unmount.
- FE12 Motor headers now check Motor API availability and no longer expose Transformer-only selector/simulation controls.
- FE12 Transformer dashboard now uses one overview response for all sensor values and asset status; landing-page model copy matches the implemented pipelines.

## Final status

Layer 1 boundaries and lifecycle: **VERIFIED by the listed tests**. Frozen Layer 2 inference: **PARTIALLY VERIFIED** (window size, sliding retention, deterministic repeated score, and 25-case replay inference pass; missing-feature semantics and scaler/runtime compatibility remain open). Layer 3 decision scenarios: **VERIFIED at the adapter/decision/persistence contract level for all 18 listed cases**; the sensor-replay test verifies selected actual decisions but not equivalence for all original state-only scenarios. Full Sensor -> actual inference -> persisted event -> API/WebSocket frame -> rendered frontend agreement: **PARTIALLY VERIFIED**, not complete. Overall Transformer acceptance: **NOT ACCEPTED as fully verified**.
