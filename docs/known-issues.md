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
