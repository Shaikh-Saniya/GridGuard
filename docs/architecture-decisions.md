# Architecture Decisions

## ADR-001: Keep motor and transformer data separate

The motor implementation uses a dedicated `backend/app/motor/` package and `motor_*` database tables.
It will not import or write existing transformer sensor/ML models.

## ADR-002: Motor thresholds have one source of truth

All motor thresholds and weights are loaded from `backend/app/motor/motor_config.yaml` through the typed
`config.py` loader.

## ADR-003: Existing transformer behavior is protected

Motor implementation may add narrowly scoped shared application wiring only. It must not alter existing
transformer routes or prediction behavior.
