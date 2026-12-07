# Part 1 — Transformer final summary

## Status

**PARTIALLY VERIFIED.** The detailed evidence matrix is in [transformer-logical-verification-report.md](./transformer-logical-verification-report.md). The frozen components were preserved.

## Defects corrected

- Replay inventory now registers all 25 cases with source provenance: seven authentic sources (CASE-01–05 reuse Baseline A; CASE-11/12 use validation/calibration segments) and 18 deterministic synthetic sensor CSVs for the remaining cases.
- Replay pacing now follows source timestamp intervals and scales them for 0.5x, 1x, 2x, 5x, and `fast`.
- Layer 2 rejects duplicate/out-of-order timestamps without clearing the current valid window.
- Frozen Layer 2 now bounds each device's raw-reading buffer to 96 entries; a 97-row test verifies sliding retention and scores matching within `1e-12` for identical retained windows.
- A worker-lost replay can resume from its committed index after rebuilding isolated Layer 2 buffer/event state from committed replay events.
- Layer 3 event identity remains stable when the source start time is absent or arrives later. Event updates preserve current status/severity/snapshot time instead of copying stale mutable values.
- A Layer 3 regression that previously accepted either WARNING or CRITICAL now checks the actual Layer 1 `current_severity` contract, persisted incident severity, source-row deduplication, and critical episode count.

## Logic and data-flow verified

- All six Layer 1 threshold rules have below/exact/above activation and recovery boundary cases, with three-reading activation, two-reading recovery, hysteresis, missing/invalid/stale handling, independent simultaneous rules, and critical escalation coverage.
- Frozen Layer 2 uses Phase 2/C, the approved five-feature order, 96 readings, threshold `1.2131887987199024`, and strict `score > threshold` entry logic. Actual 96-reading inference and persistence/history API were exercised.
- Selected Layer 3 scenarios cover creation, escalation, downgrade, closure, deduplication, related-event merge, unrelated non-overlapping events, data-quality states, and Layer 1 authority.
- The 25-case runner was re-run on a disposable DB/output path: **25 passed, 0 failed**.
- The production replay API acceptance test ran all 25 source cases on a disposable database: **26 passed, 9 warnings** (one registry test plus 25 replay tests). It verified completed runs, all row/event counts, isolation, real inference where a 96-reading window was applicable, selected Layer 1 outcomes, authentic CASE-11/12 Layer 2 events, Layer 3 persistence, duplicate handling, and warm-up.
- Fixed replay JSON persistence exposed by CASE-12: nested pandas `Timestamp` values are normalized before Layer 3 and replay-event JSON persistence. Corrected the synthetic CASE-19 duplicate so both timestamp and payload match.
- The earlier consolidated Transformer test run reported **182 passed, 1 warning**; after the buffer fix, `backend/tests/test_transformer_integration.py` reported **13 passed**. The focused rule suite reported 57 passed.
- Fresh disposable SQLite `alembic upgrade head` succeeded through `e6f7a8b9c0d1`.

## Remaining gaps

- The required 18 Layer 3 decisions now pass isolated adapter/decision/persistence tests, including all six normal/warning/critical combinations. These tests use canonical Layer 2 output contracts; they do not prove actual model inference for every combination.
- Exact equivalence between CSV-driven replay and all original abstract Layer 3 cases (especially unreliable/candidate/recovery/stale semantics in CASE-13–25) remains unverified. Part 1 stays in progress; the replay-source gate is not a substitute for those scenario expectations.
- A newly persisted telemetry event's equality across database, REST, pushed WebSocket frame, and rendered FE12 values remains unverified.
- Scaler artifact/runtime scikit-learn versions differ (artifact metadata 1.6.1, runtime 1.9.1); inference passed, but compatibility risk remains.
- The approved threshold is provisional and based on limited, overlapping calibration windows; it does not imply a guaranteed false-alarm rate.

## Database and frontend scope

No schema change was needed for the Layer 3 identity fix. Existing replay/Layer 1 migrations were verified on a fresh disposable SQLite database. Frontend changes for this continuation are limited to `frontend_12`; the original `frontend/` directory was not edited in this continuation.
