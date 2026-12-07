# Historical Motor Summary (Superseded)

> This earlier summary is retained for history only. Its `VERIFIED` label and live-smoke statements are not current acceptance evidence. The current tested scope and limitations are in [part2-final-summary.md](./part2-final-summary.md) and [final-system-acceptance.md](./final-system-acceptance.md).

## Historical status

The earlier report stated `VERIFIED`; that conclusion is superseded and is not current acceptance evidence.

## Actual Motor architecture

- Sensor ingest: `/api/v1/motor/ingest`
- Validation: `validity.py`
- Feature engineering: `features.py`
- Physics: `physics.py`
- Rules: `R1` through `R7`
- Protective latching: `protective.py`
- State machine: `MotorState` OFF/STARTING/RUNNING/COOLING/SENSOR_ERROR
- Health and data quality: `health.py` and `data_quality.py`
- Persistence: Motor reading, feature, health, rule-event, alert, run, replay, and state models
- Replay: Motor run-to-run replay in `routes/replay_route.py`
- No Motor Transformer LSTM model substitution is used.

## Rule inventory

- R1: high ambient or motor temperature relative to baseline.
- R2: high load plus high ambient.
- R3: abnormal rise rate.
- R4: excess temperature at normal load.
- R5: slow cooling.
- R6: abnormal cycles.
- R7: cumulative thermal stress.

Thresholds and persistence values are defined in `backend/app/modules/motor/motor_config.yaml`.

## Defects found and fixes

No new Motor code defect was identified in the targeted verification.

The actual Motor implementation already contains:

- Five-sensor validity and history handling.
- Out-of-order timestamp rejection.
- Protective current/casing trip latching.
- R1–R7 independent evaluation.
- Motor health score and band calculation.
- State transitions and watchdog recovery.
- Motor replay from persisted source runs.
- Motor database persistence and source isolation.

## Actual-data evidence

A real POST to `/api/v1/motor/ingest` returned:

- `accepted=true`
- `state=STARTING`
- health score `100.0`
- health band `Healthy`
- data-quality score `100.0`
- valid sensors `5`
- no alarm

The persisted latest-reading API returned the submitted timestamp and all five sensor values. The latest-health API returned a persisted Healthy provisional record.

## Tests

Motor suite:

- Command: `python -m pytest -q tests/motor`
- Exit: `0`
- Passed: `61`
- Failed: `0`
- Skipped: `0`

Additional focused groups also passed:

- Motor core: `24 passed`.
- Motor data/simulation: `20 passed`.

The suite covers ingest, validity, feature engineering, protective trips, state machine, R1–R7 rules, health, replay, simulation, source isolation, and API surfaces.

## Frontend verification

- `frontend`: Motor build and lint verification passed with existing lint warnings.
- `frontend_12`: Motor pages and API clients compiled; FE12 build passed and Motor replay/API components were included.
- `frontend_12` tests: `6 passed`.
- Live Motor API smoke reached real backend endpoints and persisted actual ingest data.

## Remaining blockers

- No separate trained Motor ML artifact or Motor LSTM inference was found; Motor decisioning is rule/physics/baseline based.
- This status does not claim Motor replay pause/step controls exist if the existing Motor architecture does not implement them.
- Industrial hardware validation was not performed.
