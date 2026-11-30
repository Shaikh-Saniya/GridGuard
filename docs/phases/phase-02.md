# Phase 02 — Validity, State Machine, and Features

## Objective

Add isolated motor validity checks, state transitions/watchdog behavior, and basic feature calculations.

## Status

COMPLETE

## Files created

- `backend/app/motor/validity.py`
- `backend/app/motor/state_machine.py`
- `backend/app/motor/features.py`
- `backend/tests/motor/test_validity.py`
- `backend/tests/motor/test_state_machine.py`
- `backend/tests/motor/test_features.py`

## Implementation

- Implemented NAN, OUT_OF_RANGE, FLATLINE, SPIKE, and TIMEOUT helpers.
- DS18B20 forbidden markers reject `-127.0` and `85.0`.
- Added locked in-process sensor histories.
- Added OFF, STARTING, RUNNING, COOLING, and SENSOR_ERROR state evaluation.
- Added STARTING watchdog transition to SENSOR_ERROR with timeout reason.
- Added both SENSOR_ERROR recovery paths.
- Added median, EMA, moving means, derived power, delta temperature, and OLS slope helpers.

## Tests

- Command: `python -m pytest tests/motor/test_phase1_foundation.py tests/motor/test_validity.py tests/motor/test_state_machine.py tests/motor/test_features.py -q`
- Actual result: 15 passed.
- Warnings are existing Pydantic/FastAPI deprecations and pytest plugin compatibility warnings.

## Bugs encountered

- Test assumed 500 mA was below the RUNNING threshold; corrected test to 200 mA.
- Test compared raw 62°C to EMA result; corrected to assert computed `t_motor - t_amb`.

## Transformer impact

No existing transformer file or prediction artifact was changed.

## Remaining

- Cooling tau fit and abnormal-cycle logic are not fully implemented.
- Runtime state persistence and ingest orchestration belong to later phases.
- PostgreSQL validation remains pending.
