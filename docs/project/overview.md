# GridGuard AI — Project Overview

GridGuard AI is a FastAPI and React platform for transformer and motor
operational monitoring and predictive maintenance. It combines IoT telemetry,
thermal-stress analysis, an LSTM autoencoder (with a labelled development
fallback), rule-based maintenance recommendations, alerts and PDF/CSV reports.

## Scope

### Transformer platform (protected)

- Telemetry ingestion at `POST /api/v1/telemetry` and history under
  `/api/v1/transformers/{id}/telemetry`.
- Dashboard summary and health trend.
- Anomaly status and reconstruction history.
- Predictive maintenance recommendations.
- Thermal stress and El Niño/ENSO environmental context.
- Deduplicated alerts with acknowledgement.
- Daily/weekly/monthly PDF generation.
- Historical WebSocket stream at `/ws/transformers/{id}`.
- The deployed 3-feature LSTM artifact contract is unchanged.

### Motor module (isolated)

- Separate `motor_*` tables and `app/modules/motor/` package.
- Motor routes under `/api/v1/motor/*` and `/ws/motor`.
- YAML-driven rules and thresholds in `motor_config.yaml`.
- Dummy, live, recorded, replay and simulation source isolation.
- Frontend at `/monitor` and `/monitor/rules`.
- Isolation tests prevent accidental coupling to transformer telemetry.

## Technology

| Layer | Stack |
|---|---|
| Backend | FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, PyJWT |
| Database | SQLite locally, PostgreSQL/TimescaleDB in Docker |
| ML | TensorFlow/Keras LSTM autoencoder, scikit-learn scaler, joblib |
| Frontend | React 19, React Router 7, Vite, Tailwind CSS 4, Recharts |
| Testing | pytest, Vitest, Ruff, Oxlint |
| Delivery | Docker Compose, GitHub Actions |

## Repository organisation

- `backend/` — modular monolith (`app/modules/<domain>`).
- `frontend/` — feature-based SPA (`src/features/<feature>`).
- `ml/` — `artifacts/` for inference, `training/` for offline experiments.
- `docs/` — architecture, API, deployment, development and project records.
- `infrastructure/` — shared deployment assets.
- `.github/workflows/` — backend, frontend and integration CI.

## Implementation constraints

- The motor module must not import transformer sensor models or call
  transformer prediction services.
- Every motor threshold is owned by
  `backend/app/modules/motor/motor_config.yaml`.
- Alembic owns the schema; startup never calls `create_all()`.
- The deployed model is not retrained or altered by refactors.
- The implementation history is preserved in `docs/phases/` and
  `docs/session-handoffs/`.
