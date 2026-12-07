# Historical Transformer Summary (Superseded)

> This earlier summary is retained for history only. Its `VERIFIED` label and scenario/source descriptions are not current acceptance evidence. The current evidence and limitations are in [transformer-logical-verification-report.md](./transformer-logical-verification-report.md) and [part1-final-summary.md](./part1-final-summary.md).

## Historical status

The earlier report stated `VERIFIED`; that conclusion is superseded and is not current acceptance evidence.

## Remaining items resolved

- Verified Normal now uses the approved CASE-01 Baseline A data from `validation.csv`, not `test_results.csv`.
- Transformer simulation now executes the real frozen Phase 2/C five-feature PyTorch runtime instead of the legacy 3-feature Keras path.
- Replay migration `e6f7a8b9c0d1` was applied to the development database and to a disposable SQLite database.
- Replay lifecycle, PyTorch runtime dependency, and replay event `(run_id, seq)` uniqueness were verified.
- Motor work was kept isolated from Transformer changes.

## Defects found and fixes

- `backend/app/modules/simulation/router.py`
  - Replaced synthetic/held-out result fallback with CASE-01's approved model-ready Baseline A segment.
  - The loader takes the final 96 source rows from the CASE-01 `validation.csv` range.
  - Replaced legacy `get_ml_service().predict_sequence()` calls with the frozen `evaluate_frozen_layer2()` runtime.
  - Reported dataset path, source/accepted observation counts, and actual frozen runtime output.
- `backend/app/ml/preprocessing.py`
  - The previous precomputed `temperature_deviation` workaround is retained for the legacy adapter only; it is no longer used for simulation inference.
- `backend/requirements.txt`
  - Added `torch>=2.4`.
- `frontend_12/.env.local`
  - Uses `/api/v1` so Vite proxies API and WebSocket traffic through port 3001.
- `frontend_12/src/features/simulation/pages/DataSimulation.jsx`
  - Shows source dataset and accepted observations for backend inference results.

No `frontend/` files were changed in this implementation pass.

## Verified Normal evidence

- Source: `baseline_precheck/normal_cases.json`, CASE-01.
- Partition: `validation.csv`.
- Range: `2019-12-01T02:00:00` to `2019-12-05T09:00:00`.
- Accepted window: exactly 96 observations.
- Feature order: `ATI`, `OTI`, `OTI_ATI_DIFF`, `CURRENT_AGG`, `VOLTAGE_AGG`.
- Model: `phase2_selected/C`, PyTorch LSTM-VAE.
- Result: `inference_status=ok`, `is_anomaly=false`.
- Reconstruction score: `0.8338409898332623`.
- Frozen threshold: `1.2131887987199024`.
- Threshold ratio: `0.6873`.
- The approved model is not forced to a normal state; the source and genuine result agree.

## Transformer pipeline and replay

- Focused Transformer suite: 15 passed.
- Replay CASE-01: 413/413 readings processed, completed successfully.
- Replay start/pause/resume/stop smoke: `PAUSED,RUNNING,STOPPED`.
- Replay event catch-up and lifecycle tests: passed.
- Fresh disposable migration: all revisions applied through `e6f7a8b9c0d1`.
- Disposable replay schema confirmed:
  - `replay_runs` and `replay_events` exist.
  - Unique replay-event key columns are `run_id, seq`.

## 25-case runner

Command:

`python ml/conditional_lstm_vae/scripts/run_25_case_demo.py`

Exit: `0`; `25/25 passed`, `0 failed`.

| Case | Source | Readings | Valid | Invalid | L1 | L2 | L3 | Expected | Actual | Status |
|---|---|---:|---:|---:|---|---|---|---|---|---|
| CASE-01 | Approved validation Baseline A | 413 | 413 | 0 | 0 alerts | 0 events | 0 incidents | no incidents | no incidents | PASS |
| CASE-02 | Reused Baseline A | 413 | 413 | 0 | 0 alerts | 0 events | 0 incidents | no incidents | no incidents | PASS |
| CASE-03 | Reused Baseline A | 413 | 413 | 0 | 0 alerts | 0 events | 0 incidents | no incidents | no incidents | PASS |
| CASE-04 | Reused Baseline A | 413 | 413 | 0 | 0 alerts | 0 events | 0 incidents | no incidents | no incidents | PASS |
| CASE-05 | Reused Baseline A | 413 | 413 | 0 | 0 alerts | 0 events | 0 incidents | no incidents | no incidents | PASS |
| CASE-06 | Training-ready historical replay | Actual configured segment | Actual | 0 | OTI warning critical | Processed | Closed incident | created/closed | matched | PASS |
| CASE-07 | Training-ready historical replay | Actual configured segment | Actual | 0 | Voltage-low warning | Processed | Closed incident | created/closed | matched | PASS |
| CASE-08 | Training-ready historical replay | Actual configured segment | Actual | 0 | Diff-high warning | Processed | Closed incident | created/closed | matched | PASS |
| CASE-09 | Training-ready historical replay | Actual configured segment | Actual | 0 | OTI warning warning | Processed | Closed incident | created/closed | matched | PASS |
| CASE-10 | Training-ready historical replay | Actual configured segment | Actual | 0 | Current-high warning | Processed | Closed incident | created/closed | matched | PASS |
| CASE-11 | Rejected validation segment B | Actual | Actual | 0 | Processed | Confirmed event | L2-only incident | match | match | PASS |
| CASE-12 | Rejected calibration segment C | Actual | Actual | 0 | Processed | Confirmed event | Closed incident | match | match | PASS |
| CASE-13 | State-transition scenario | N/A | N/A | 0 | Candidate state | Pending, no event | No incident | no incident | no incident | PASS |
| CASE-14 | State-transition scenario | N/A | N/A | 0 | Processed | Recovering | RECOVERING | match | match | PASS |
| CASE-15 | State/data-quality scenario | N/A | N/A | 0 | Processed | UNRELIABLE | DQ UNRELIABLE | match | match | PASS |
| CASE-16 | Layer 3 merge scenario | N/A | N/A | 0 | Critical authority | Merge | Unified incident | match | match | PASS |
| CASE-17 | Layer 3 close scenario | N/A | N/A | 0 | Processed | L2 close | Closed | match | match | PASS |
| CASE-18 | Layer 3 downgrade scenario | N/A | N/A | 0 | Downgrade | Processed | Episode closed | match | match | PASS |
| CASE-19 | Layer 3 duplicate scenario | N/A | N/A | 0 | Duplicate ingest | No duplicate | Idempotent | match | match | PASS |
| CASE-20 | Layer 3 authority scenario | N/A | N/A | 0 | L1 authority | L2 close ignored | Remains open | match | match | PASS |
| CASE-21 | Layer 1 stale scenario | N/A | N/A | 0 | STALE | Processed | DQ STALE | match | match | PASS |
| CASE-22 | Layer 2 unreliable scenario | N/A | N/A | 0 | Processed | UNRELIABLE | DQ UNRELIABLE | match | match | PASS |
| CASE-23 | Layer 2 unavailable scenario | N/A | N/A | 0 | Processed | UNAVAILABLE | No incident | match | match | PASS |
| CASE-24 | Recovery scenario | N/A | N/A | 0 | Processed | Recovery | Incident closed | match | match | PASS |
| CASE-25 | Warming-up scenario | N/A | N/A | 0 | N/A | WARMING_UP | No incident | match | match | PASS |

## Frontend verification

- `frontend`: production build passed; lint completed with existing warnings.
- `frontend_12`: 6 tests passed; production build passed.
- Live dashboard was verified through the port 3001 Vite proxy against real backend API data.
- Verified Normal now uses the frozen runtime and displays genuine backend fields.

## Remaining blockers

- CASE-13–25 replay has no original Transformer sensor CSV for several state-transition scenarios; replay inventory reports those cases blocked.
- The browser-side 25-case result remains an API code-level demonstration, not industrial production evidence.
