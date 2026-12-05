# Motor Simulation Mode

## Sources

Simulation rows use `source="SIMULATION"` and do not read or write transformer `SensorReading` rows.
LIVE, DUMMY, RECORDED, REPLAY, and SIMULATION each use source-specific runtime and baseline namespaces.

## Scenarios

- NORMAL
- HIGH_TEMPERATURE
- VERY_HIGH_TEMPERATURE
- HIGH_LOAD
- ABNORMAL_HEATING
- COOLING_PROBLEM

All curves are time-dependent and use physics values or existing motor configuration. Rules and thresholds
are unchanged.

## Backend routes

- `POST /api/v1/motor/simulation/start`
- `POST /api/v1/motor/simulation/stop`
- `GET /api/v1/motor/simulation/active`
- `GET /api/v1/motor/simulation/scenarios`

Every simulation run sends `IngestPayload` values to `MotorService.process_ingest` with `source="SIMULATION"`.
