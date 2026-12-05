# Known Issues

No implementation issues have been observed yet.

## KIssue-001

- Status: Open
- Affected module: Motor implementation
- Issue: No motor test suite exists.
- Root cause: Motor module not yet implemented.
- Debugging attempts: Repository search confirmed no test configuration or motor test files.
- Resolution: Add motor pytest foundation in Phase 1.
- Regression testing: Pending.

## KIssue-002

- Status: Fixed
- Date/session: 2026-12-01 / Session 001
- Affected module: Phase 1 test environment
- Error or unexpected behavior: `python -m pytest` reported that pytest was not installed.
- Root cause: The active Python 3.11 environment did not have motor test dependencies despite the repository manifest.
- Debugging attempts: Installed declared `pytest`, `pytest-cov`, and `pyyaml` packages.
- Final solution: Dependencies are declared in `backend/requirements.txt`; active environment was restored for validation.
- Regression testing: Phase 1 foundation tests pass.

## KIssue-003

- Status: Fixed
- Date/session: 2026-12-01 / Session 001
- Affected module: Phase 1 migration validation
- Error or unexpected behavior: `python -m alembic` is not a supported module entry point in this environment.
- Root cause: Alembic must be invoked through its installed console executable.
- Debugging attempts: Used the Python 3.11 Alembic executable directly and an isolated SQLite database.
- Final solution: Upgrade/downgrade/upgrade round trip passed with the motor revision.
- Regression testing: Motor and existing transformer tables were both present after re-upgrade.

## KIssue-004

- Status: Fixed
- Date/session: 2026-12-01 / Session 003
- Affected module: Phase 2 state-machine test
- Error or unexpected behavior: Test expected SENSOR_ERROR at 500 mA while implementation correctly moved to RUNNING.
- Root cause: 500 mA exceeds the 400 mA running threshold.
- Debugging attempts: Changed the test current to 200 mA.
- Final solution: Test now represents the between-thresholds case.
- Regression testing: Phase 2 suite passed.

## KIssue-005

- Status: Fixed
- Date/session: 2026-12-01 / Session 004
- Affected module: Phase 3 health score
- Error or unexpected behavior: All seven Critical rules produced 5.0 instead of 0.0.
- Root cause: R2-overlap suppression removed R1 weight even in the all-critical acceptance case.
- Debugging attempts: Added an explicit all-seven-Critical override.
- Final solution: All-critical health is 0.0/Critical while normal R2/R1 overlap suppression remains.
- Regression testing: 28 motor tests pass across Phases 1-3.

## KIssue-006

- Status: Fixed
- Date/session: 2026-12-01 / Session 006
- Affected module: Phase 5 API smoke test
- Error or unexpected behavior: TestClient queried the app database instead of the temporary test database.
- Root cause: The test did not override `get_db`.
- Debugging attempts: Yielded the temporary SQLAlchemy session through `app.dependency_overrides`.
- Final solution: API and WebSocket smoke tests pass.
- Regression testing: 35 motor tests pass.

## KIssue-007

- Status: Open
- Date/session: 2026-12-01 / Session 007
- Affected module: Frontend dependencies
- Error or unexpected behavior: `npm ci` reported 2 high-severity dependency vulnerabilities.
- Root cause: Package-lock dependency versions require audit/fix analysis.
- Debugging attempts: Phase 6 build and lint completed; vulnerabilities were not silently auto-fixed.
- Final solution: Pending; defer upgrades until compatibility and transformer behavior are assessed.
- Regression testing: Frontend build passed.

## KIssue-008

- Status: Open
- Date/session: 2026-12-01 / Session 008
- Affected module: Docker Compose startup
- Error or unexpected behavior: Docker Compose requires `DB_PASSWORD` and `JWT_SECRET` to be supplied.
- Root cause: Secret values were removed from hardcoded Compose defaults.
- Debugging attempts: Verified Compose with environment-variable validation.
- Final solution: Set secrets in the shell or a local `.env` file before starting Compose.
- Regression testing: Pending with real Docker environment variables.

## KIssue-009

- Status: Fixed
- Date/session: 2026-12-01 / Session 008
- Affected module: Phase 7 threshold-source scan
- Error or unexpected behavior: Threshold AST scan initially misclassified unit conversions and API pagination defaults.
- Root cause: Literal regex/AST test was too broad.
- Debugging attempts: Narrowed forbidden values to clear threshold literals and moved dummy baseline to YAML.
- Final solution: 40 motor tests pass.
- Regression testing: Phase 7 complete suite passed.

## KIssue-010

- Status: Fixed
- Date/session: 2026-12-01 / Session 010
- Affected module: Phase 8 coverage and Ruff gates
- Error or unexpected behavior: Initial motor coverage was 80.87%; Ruff reported import/style findings.
- Root cause: Route/alert branches lacked acceptance tests and motor lint configuration was incomplete.
- Debugging attempts: Added Phase 8 route/alert acceptance tests and motor Ruff configuration.
- Final solution: 46 motor tests pass; motor coverage is 86.70%; Ruff passes.
- Regression testing: Phase 8 motor suite and lint gate passed.

## KIssue-011

- Status: Fixed
- Date/session: 2026-12-06 / Refactor
- Affected module: Backend package move
- Error or unexpected behavior: Imports referenced the removed `app.models`,
  `app.services`, `app.schemas`, `app.api.routes` and `app.motor` packages.
- Root cause: Domain files moved to `app/modules/<domain>/`.
- Debugging attempts: Rewrote imports across the backend and tests; verified
  `import app.main`.
- Final solution: All imports resolve; Ruff clean; 55 tests pass.
- Regression testing: Full backend suite and Alembic history.

## KIssue-012

- Status: Fixed
- Date/session: 2026-12-06 / Refactor
- Affected module: Alembic metadata
- Error or unexpected behavior: `alembic/env.py` imported old model packages.
- Root cause: Models were relocated into domain modules.
- Final solution: `load_models()` imports every ORM model once onto the single
  declarative `Base`.
- Regression testing: `alembic heads` reports `b7c1d2e3f4a5`; history intact.

## KIssue-013

- Status: Fixed
- Date/session: 2026-12-06 / Refactor
- Affected module: Frontend test resolution
- Error or unexpected behavior: Vitest could not resolve `../src/app/App`.
- Root cause: The smoke test lives in `tests/app/`, one level deeper.
- Final solution: Corrected imports to `../../src/...`; 3 tests pass.
- Regression testing: `npm test`.

## KIssue-014

- Status: Open
- Date/session: 2026-12-06 / Refactor
- Affected module: Frontend bundle size
- Error or unexpected behavior: Vite reports a single ~793 kB chunk.
- Root cause: Large chart/3D dependencies in one entry chunk.
- Final solution: Deferred; route-level code splitting is a future improvement.
- Regression testing: Build succeeds.

## KIssue-015

- Status: Open
- Date/session: 2026-12-06 / Refactor
- Affected module: Historical training code
- Error or unexpected behavior: The Colab script trains a 7-feature Dense
  ETTm1 model, while production serves a 3-feature LSTM.
- Root cause: The deployed artifacts came from a different experiment than the
  preserved notebook.
- Final solution: Documented in `ml/README.md` and
  `docs/architecture/ml-architecture.md`; artifacts are not replaced.
- Regression testing: Not applicable; inference contract unchanged.
