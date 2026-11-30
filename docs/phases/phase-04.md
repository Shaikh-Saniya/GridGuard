# Phase 04 — Ingest, Dummy Feed, Replay, and Scenario Control

## Objective

Implement the one motor ingest service path plus Dummy Feed, replay payload isolation, and scenario controls.

## Status

COMPLETE

## Files created

- `backend/app/motor/service.py`
- `backend/app/motor/dummy_feed.py`
- `backend/app/motor/replay.py`
- `backend/app/motor/routes/ingest.py`
- `backend/app/motor/routes/scenario.py`
- `backend/app/motor/routes/replay_route.py`
- `backend/tests/motor/test_ingest_api.py`
- `backend/tests/motor/test_dummy_replay.py`

## Implementation

- Motor ingest writes readings, features, rule events, health history, runtime state, state events,
  and run metadata in the service transaction.
- Out-of-order timestamp uses the latest reading for the same motor/run pair.
- Dummy Feed uses fixed per-run IDs and all planned scenarios.
- Replay creates a new run ID and changes source to REPLAY without mutating the original payload.
- Scenario start/stop/active routes are mounted.

## Tests

- Command: motor suite through Phase 4.
- Actual result: 32 passed.
- OpenAPI mounted ingest, replay, and scenario paths.

## Remaining

- Replay runtime snapshot restoration is not yet fully persisted.
- Alerting, WebSocket, read APIs, and frontend remain for later phases.
