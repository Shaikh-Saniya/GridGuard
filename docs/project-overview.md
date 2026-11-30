# GridGuard AI Motor Module Project Overview

## Project

GridGuard AI is a FastAPI and React platform for transformer and motor operational monitoring.
The existing transformer module remains the protected, working implementation.

## Existing protected scope

- FastAPI transformer routes under `/api/v1/transformers/*`.
- SQLAlchemy `SensorReading` and transformer prediction pipeline.
- Transformer dashboard, anomaly, maintenance, telemetry, and alert behavior.
- Saved transformer LSTM/scaler artifacts and the existing mock/production transformer configuration.
- Existing transformer frontend pages and routes.

## Motor module scope

The motor module is an isolated predictive-maintenance implementation. It uses:

- Separate `motor_*` database tables.
- A separate `backend/app/motor/` Python package.
- A separate motor frontend route at `/monitor`.
- A motor-specific ingest contract at `/api/v1/motor/ingest`.
- Dummy, live, recorded, and replay source isolation.
- A final 96? No: motor sensing uses the motor-specific 1-second timebase and 7-rule plan.

## Technology

- Backend: FastAPI, SQLAlchemy, Alembic, Pydantic 2, PyJWT.
- Frontend: React 19, React Router 7, Vite, Tailwind CSS, Recharts.
- Database: SQLite in local development and PostgreSQL/TimescaleDB in Docker.

## Implementation constraints

The motor module must not import transformer sensor models or call transformer prediction services.
Every motor threshold is owned by `backend/app/motor/motor_config.yaml`.
The implementation must be resumable from the documentation and session handoffs.
