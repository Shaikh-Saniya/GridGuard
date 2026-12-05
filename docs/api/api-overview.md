# API Overview

Base URL: `/api/v1`. Interactive documentation is served by FastAPI at
`/docs` (Swagger UI) and `/redoc`.

Authentication: bearer JWT from `POST /api/v1/auth/login`. Protected routers
are always declared with `Depends(require_auth)`; enforcement is enabled by
`AUTH_REQUIRED=true` (recommended for every non-development deployment).

## System

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Application name, version, status and docs link |
| `GET` | `/health` | Liveness/readiness probe used by Docker and CI |

## Authentication

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/auth/register` | Register a user |
| `POST` | `/api/v1/auth/login` | Obtain a bearer token |
| `GET` | `/api/v1/auth/me` | Current user profile |
| `POST` | `/api/v1/auth/dev-token` | Motor development token helper |

## Transformers and telemetry

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/transformers` | List transformers |
| `GET` | `/api/v1/transformers/{id}` | Transformer by id or code |
| `POST` | `/api/v1/transformers` | Create a transformer |
| `PUT` | `/api/v1/transformers/{id}` | Update a transformer |
| `POST` | `/api/v1/telemetry` | Ingest ESP32/simulator telemetry |
| `GET` | `/api/v1/transformers/{id}/telemetry` | Historical readings (`limit`, `offset`, date filters) |

## Analytics

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/dashboard/summary` | Health score, telemetry snapshot and trend |
| `GET` | `/api/v1/anomaly` | Current anomaly result and reconstruction history |
| `GET` | `/api/v1/maintenance` | Risk level, reasons and recommended actions |
| `GET` | `/api/v1/thermal-stress` | Thermal stress index, ambient temperature and rise |
| `GET` | `/api/v1/environment/summary` | ENSO status, SST and weather context |
| `GET` | `/api/v1/environment/current` | Current environmental reading |
| `GET` | `/api/v1/environment/enso` | ENSO phase/intensity |
| `GET` | `/api/v1/environment/oni` | Latest ONI value |
| `GET` | `/api/v1/environment/oni/history` | ONI history |
| `GET` | `/api/v1/environment/history` | Environmental reading history |

## Alerts and reports

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/alerts` | List alerts (`transformer_id`, `acknowledged`, `limit`) |
| `PATCH` | `/api/v1/alerts/{id}/acknowledge` | Acknowledge an alert |
| `GET` | `/api/v1/reports` | List stored reports (no file generation) |
| `POST` | `/api/v1/reports` | Generate a custom PDF report |
| `GET` | `/api/v1/reports/daily/download` | Download daily PDF |
| `GET` | `/api/v1/reports/weekly/download` | Download weekly PDF |
| `GET` | `/api/v1/reports/monthly/download` | Download monthly PDF |
| `GET` | `/api/v1/reports/{id}/download` | Download a specific report |

## Simulation

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/simulation/inject` | Inject one telemetry observation |
| `POST` | `/api/v1/simulation/sequence` | Build/replay a 96-observation scenario |
| `POST` | `/api/v1/simulation/csv-upload` | Replay a CSV sequence |
| `POST` | `/api/v1/dev/simulate` | Trigger one background simulator tick |

## Motor predictive maintenance

Motor endpoints are isolated from transformer telemetry.

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/motor/config` | Effective motor thresholds and weights |
| `POST` | `/api/v1/motor/ingest` | Ingest a motor observation |
| `GET` | `/api/v1/motor/readings` | Motor readings |
| `GET` | `/api/v1/motor/readings/latest` | Latest motor reading |
| `GET` | `/api/v1/motor/health` | Motor health score |
| `GET` | `/api/v1/motor/state` | Motor state machine |
| `POST` | `/api/v1/motor/state/reset` | Reset motor state |
| `GET` | `/api/v1/motor/rules/status` | Rule evaluation status |
| `GET` | `/api/v1/motor/dq` | Data-quality evaluation |
| `GET` | `/api/v1/motor/events` | Motor event log |
| `GET` | `/api/v1/motor/alerts` | Motor alerts |
| `GET` | `/api/v1/motor/alerts/{id}` | Motor alert detail |
| `POST` | `/api/v1/motor/alerts/{id}/ack` | Acknowledge a motor alert |
| `GET` | `/api/v1/motor/runs` | Recorded motor runs |
| `POST` | `/api/v1/motor/runs/import` | Import a recorded run |
| `GET` | `/api/v1/motor/runs/{id}` | Run metadata |
| `GET` | `/api/v1/motor/runs/{id}/readings` | Run readings |
| `GET` | `/api/v1/motor/runs/{id}/export.csv` | Export a run as CSV |
| `POST` | `/api/v1/motor/runs/{id}/replay` | Replay a recorded run |
| `POST` | `/api/v1/motor/scenario/start` | Start a scenario |
| `POST` | `/api/v1/motor/scenario/stop` | Stop a scenario |
| `GET` | `/api/v1/motor/scenario/active` | Active scenario |
| `POST` | `/api/v1/motor/simulation/start` | Start the motor simulator |
| `POST` | `/api/v1/motor/simulation/stop` | Stop the motor simulator |
| `GET` | `/api/v1/motor/simulation/active` | Simulator status |
| `GET` | `/api/v1/motor/simulation/scenarios` | Available scenarios |

## WebSockets

| Path | Description |
|---|---|
| `/ws/transformers/{transformer_id}` | Transformer telemetry stream |
| `/ws/motor?motor_id={id}&source={source}` | Motor telemetry stream |
| `/ws/motor/{motor_id}/state` | Motor state-machine stream |

## Sample telemetry payload

```json
{
  "transformer_id": "TX-101",
  "timestamp": "2026-09-26T20:30:00Z",
  "temperature": 68.4,
  "ambient_temperature": 32.7,
  "humidity": 54.0,
  "vibration": 2.35,
  "current": 156.8,
  "voltage": 230.0,
  "power_factor": 0.95
}
```

## Error handling

Domain errors return standard FastAPI `HTTPException` payloads. Notable cases:

- `404` when no transformer or telemetry exists for a read endpoint.
- `400` for duplicate transformer codes or registered emails.
- `401` for invalid credentials or a missing token when auth is required.
- `InferenceError` surfaces as a server error in `ML_MODE=production` when the
  configured artifacts cannot be loaded; this is intentional and should page an
  operator rather than silently degrade.
