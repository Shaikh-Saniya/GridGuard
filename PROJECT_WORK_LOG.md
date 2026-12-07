# GridGuard AI — Master Project Work Log

**Project:** GridGuard AI — Transformer & Motor Predictive Maintenance  
**Project status:** In progress  
**Current phase:** Part 1 — Transformer  
**Last updated:** 7 December 2026

## 1. Purpose

This is the central project record for implementation, bugs, files, tests, and acceptance. Entries are chronological; historical results remain identified as historical, not silently promoted to current acceptance.

## 2. Current project status

| Part | Scope | Status |
|---|---|---|
| Part 1 | Transformer implementation, replay, sensor sources, and verification | **In progress.** All 25 replay sources are registered and all 25 run through the production replay API. Some original state-only Layer 3 expectations are not yet proven equivalent through sensor replay. |
| Part 2 | Motor implementation and verification | Previously accepted within its stated software scope; not re-audited in this entry. |
| Part 3 | Whole-system integration and final validation | Pending acceptance of Part 1. |

Do not modify frozen Transformer model artifacts, scaler, threshold, feature order, window size, rule thresholds, or safety behavior to make tests pass. Do not start Part 3 before Part 1 acceptance.

## 3. Part 1 — Transformer

### Frozen implementation decisions

- Layer 1 has six configured safety rules.
- Layer 2 uses the frozen five-feature LSTM-VAE, model `phase2_selected/C`, and a 96-reading window.
- Approved event settings are `9 / 0.80 / 3`.
- Replay uses the production Transformer pipeline with isolated per-run device state.

### Source inventory and current evidence

| Cases | Source classification | Source/readings | Current evidence |
|---|---|---|---|
| CASE-01–05 | AUTHENTIC | Approved Baseline A segment, 413 readings per case; one unique CSV is reused and these are not five independent datasets. | Production replay completed; expected normal Layer 1/Layer 2 behavior asserted. |
| CASE-06–10 | SYNTHETIC | Deterministic threshold-oriented sensor CSVs, 105 readings each. | Production replay completed; configured Layer 1 activations asserted. CASE-08 deliberately exercises interacting rules. |
| CASE-11 | AUTHENTIC | Validation segment B, 362 readings. | Production replay generated a real confirmed Layer 2 event and persisted Layer 3 output. |
| CASE-12 | AUTHENTIC | Calibration segment C, 360 readings. | Production replay generated a real confirmed Layer 2 event and persisted Layer 3 output; the prior JSON serialization defect is fixed. |
| CASE-13–24 | SYNTHETIC | Deterministic sensor CSVs with documented scenario-shaped inputs; each has at least 96 readings. | All production replays completed. Selected actual rule, duplicate, inference, and invalid-input behaviors are asserted; not every original abstract Layer 3 expectation is asserted through the CSV. |
| CASE-25 | SYNTHETIC | 95 valid readings. | Production replay completed and remained `WARMING_UP`; no inference ran before 96 readings. |

The inventory contains seven authentic case mappings (three unique CSV files, because CASE-01–05 reuse one segment) and 18 generated synthetic CSVs. The synthetic CSVs are in `baseline_precheck/synthetic_sensor_sources/`; the `manifest.json` identifies source type, columns, timezone, units, sampling cadence, and provenance note. Regenerate them with `python ml/conditional_lstm_vae/scripts/generate_transformer_replay_sources.py`. Synthetic sources are deterministic test fixtures, not independent historical evidence or hardware validation.

### Acceptance state

- **Source registration and replay execution:** PASS. The replay inventory reports 25/25 replayable sources, and the production replay API processed and persisted every registered source through a disposable SQLite database.
- **Selected actual Layer 1/Layer 2/Layer 3 outcomes:** PASS for the cases and assertions recorded in Entry 002.
- **All original Layer 3 scenario semantics reproduced by sensor replay:** NOT VERIFIED. The original 25-case scenario runner remains separate. Some original cases represent state-only management inputs that do not naturally correspond to sensor readings. In particular, CASE-15's original `UNRELIABLE` state is not equivalent to a missing sensor feature, which replay handles as unavailable input. Do not mark the overall Part 1 complete on replay completion alone.
- **Frozen-model/scaler compatibility:** inference passes; scaler artifact metadata says scikit-learn 1.6.1 while the current runtime is 1.9.1. Compatibility risk remains open.
- **Full new-event agreement across database, REST, WebSocket broadcast, and rendered UI:** NOT VERIFIED.

The detailed logical inventory and expected-versus-actual tables remain in [transformer-logical-verification-report.md](./transformer-logical-verification-report.md). The concise Part 1 status remains in [part1-final-summary.md](./part1-final-summary.md).

## 4. Part 2 — Motor

Previously reported architecture: independent Motor rule/physics/baseline processing, five-sensor validation/history, rules R1–R7, protective trip latching, state machine, health/data-quality calculations, persistence, and replay infrastructure.

Previously reported verification: 61 Motor tests passed; ingestion API smoke test and latest-reading/latest-health persistence checks passed. There is no separate trained Motor ML artifact or Motor LSTM inference, and no industrial hardware validation. These are historical results from their stated scope, not results of Entry 002.

## 5. Part 3 — Whole-system integration

Pending Part 1 acceptance. Planned scope includes route registration/conflicts, migrations, Transformer/Motor service isolation, REST/WebSocket contracts, persistence/replay coexistence, both frontends, end-to-end workflows, deployment configuration, and final regression.

## 6. Bug tracker

| Bug ID | Component | Description | Fix / regression evidence | Status |
|---|---|---|---|---|
| TR-001 | Replay source inventory | CASE-06–10 and CASE-13–25 lacked registered sensor CSVs. | Added deterministic synthetic sources, explicit AUTHENTIC/SYNTHETIC provenance, inventory validation, and production replay coverage for all 25 cases. | **FIXED for source/replay coverage** |
| TR-002 | Layer 3 / replay JSON persistence | CASE-12 failed at row 276/360 because nested pandas `Timestamp` objects reached SQLAlchemy JSON persistence. | Recursively normalize Layer 3 payloads and use FastAPI's JSON encoder for replay event payloads; CASE-12 and the 25-case replay suite pass. | **FIXED** |
| TR-003 | Synthetic CASE-19 | The supposed duplicate timestamp row had different sensor values, so it was a conflicting duplicate rather than an identical duplicate. | Generator now emits the same timestamp and exact same payload; production replay detects the duplicate. | **FIXED** |
| TR-004 | Test isolation | Running the replay lifecycle test alone created only replay tables, while the worker also needs Layer 1/Layer 3 models. | Test loads all ORM models and creates the complete disposable schema. Isolated replay lifecycle test passes. | **FIXED** |
| TR-005 | Replay-vs-scenario acceptance | CSV replay does not yet prove every original state-only Layer 3 case's intended state transition; CASE-15 demonstrates the unavailable/unreliable distinction. | Requires case-by-case expected-state definition or a valid sensor-driven path without fabricating frozen model outputs. | **OPEN** |
| TR-006 | Layer 2 artifact compatibility | Scaler metadata and installed scikit-learn versions differ. | No artifact changes made; compatibility investigation remains. | **OPEN** |
| TR-007 | End-to-end broadcast | No newly persisted event was followed through REST, WebSocket broadcast, and rendered UI in one run. | Previous browser/API checks were read-only and handshake-only. | **OPEN** |

## 7. Implementation history

### Entry 001 — 7 December 2026 — Planning and review

The project was organized into three parts. The distinction between scenario tests and genuine CSV-backed sensor replay was identified. The requirement for all 25 cases to have registered sources, with deterministic synthetic sources when authentic sources were unsuitable or unavailable, was established. Frozen Layer 1 and Layer 2 components were explicitly protected.

**Repository implementation at the time of Entry 001:** not independently modified or verified in that planning/review entry.

### Entry 002 — 7 December 2026 — Register and execute all 25 Transformer replay sources

1. **Objective:** Register a validated sensor CSV source for every case and execute each through the official replay API while preserving authentic/synthetic provenance.
2. **Inspected:** `backend/app/modules/replay/cases.py`, `worker.py`, and `router.py`; the Phase 6 case inventory and normal-case mappings; model-ready validation/calibration/training CSV schema; Layer 1 rules/settings; Layer 2 runtime/event policy; Layer 3 adapters and persistence.
3. **Implemented:** Added a deterministic source generator and 18 synthetic CSV fixtures. Reused authentic sources for CASE-01–05 and CASE-11/12. Replay inventory now exposes source type and provenance notes for all 25 cases. Added a parametrized test that starts each case through `/api/v1/replay/start`, waits for completion, checks row/event counts and isolated device IDs, verifies actual inference where applicable, and checks selected expected Layer 1/Layer 2/Layer 3 decisions and persistence.
4. **Bugs found and fixed:** CASE-12 replay stopped at 276/360 because a pandas `Timestamp` nested in the Layer 2 result was not JSON serializable. The Layer 3 adapter was hardened and the replay event producer now normalizes nested payloads. CASE-19's generated duplicate had a repeated timestamp but different sensor values; the generator now repeats the exact payload. An isolated lifecycle test also exposed incomplete test schema setup; it now loads all ORM models before table creation.
5. **Files created or modified:**
   - `backend/app/modules/replay/cases.py`
   - `backend/app/modules/replay/worker.py`
   - `backend/app/modules/incidents/adapters.py`
   - `backend/tests/test_transformer_integration.py`
   - `backend/tests/test_layer3_and_replay.py`
   - `backend/tests/transformer/test_case_source_replay_acceptance.py`
   - `ml/conditional_lstm_vae/scripts/generate_transformer_replay_sources.py`
   - `baseline_precheck/synthetic_sensor_sources/manifest.json` and 18 case CSVs
   - `transformer-logical-verification-report.md`, `part1-final-summary.md`, and this work log
6. **Tests and actual results:**
   - `pytest backend/tests/transformer/test_case_source_replay_acceptance.py -q` — **26 passed, 9 warnings**, exit code 0, 335.44 seconds. One test validates all 25 sources; 25 parametrized tests run and persist each case through the production replay API using a disposable database.
   - Synthetic case subset — **17 passed, 9 warnings**, exit code 0.
   - Registry plus CASE-11/12/19 targeted cases — **4 passed, 9 warnings**, exit code 0.
   - CASE-06/11/12/18 Layer 3 persistence and transition cases — **4 passed, 9 warnings**, exit code 0.
   - Layer 3 lifecycle and JSON serialization regressions — **12 passed, 9 warnings**, exit code 0.
   - Isolated replay lifecycle test — **1 passed, 9 warnings**, exit code 0.
   - `git diff --check` passed. The warnings are existing Starlette/httpx and Pydantic deprecations.
   - Two earlier full-replay attempts failed before the fixes: first at CASE-12 due to timestamp JSON serialization; second exposed the replay-event payload serialization path and CASE-19's mismatched duplicate. Both defects were fixed and the final full replay run passed.
7. **Database/model scope:** No schema migration or frozen model/rule artifact change in this entry. Test databases were disposable and removed.
8. **Acceptance decision:** **PASS** for all 25 sources being registered, validated, replayed, and persisted. **NOT ACCEPTED** for the complete Transformer part: several original state-only Layer 3 expected transitions still need explicit sensor-replay equivalence evidence, and full REST/WebSocket/UI event agreement remains open.
9. **Next task:** Resolve TR-005 by documenting and verifying expected replay behavior for each of CASE-13–25 without fabricating Layer 2 outputs; then address TR-006 and complete a safe end-to-end broadcast/UI validation before Part 1 acceptance.

## 8. Maintenance rules

- Append a dated entry after each significant implementation, verification, bug fix, or decision.
- Preserve prior entries and resolved bug history.
- Distinguish planned, implemented, tested, and accepted work.
- Record synthetic sources separately from authentic data.
- Record failures and their fixes; never claim PASS merely because a command exits without an exception.
