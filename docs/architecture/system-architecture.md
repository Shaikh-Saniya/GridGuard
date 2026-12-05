# GridGuard AI — System Architecture

> Last updated: 2026-12-06. This document describes the repository after the
> monorepo refactor. Behaviour, API paths and model artifacts are unchanged.

## 1. Goals and constraints

GridGuard AI is an operational decision-support platform for transformer and
motor predictive maintenance. The architecture favours a **modular monolith**:
one deployable FastAPI process with explicit domain boundaries, one React
single-page application, and offline ML training kept separate from runtime
inference.

Hard constraints of the refactor:

- Existing REST paths, response models, WebSocket events and Alembic revision
  ids are preserved.
- Motor rules, thresholds and isolation tests are preserved.
- The deployed transformer model is **not retrained**; feature order,
  preprocessing, splits, threshold and evaluation are frozen.
- No UI redesign; pages and routes keep their behaviour.

## 2. Repository layout

```
gridguard-ai/
├── backend/                 # FastAPI modular monolith
│   ├── app/
│   │   ├── api/v1/          # versioned router composition + WebSocket routes
│   │   ├── core/            # config, logging, exceptions, lifespan
│   │   ├── database/        # declarative Base, session factory, dependencies
│   │   ├── integrations/    # external services (weather / NOAA ONI)
│   │   ├── ml/              # artifact registry, loader, preprocessing, inference
│   │   └── modules/         # one package per business domain
│   ├── alembic/             # schema history (unchanged revision chain)
│   ├── scripts/             # seeding and operational scripts
│   ├── tests/               # pytest suites
│   └── Dockerfile
├── frontend/                # React 19 + Vite SPA
│   └── src/
│       ├── app/             # App shell, router, providers
│       ├── components/      # shared presentational components
│       ├── contexts/        # cross-feature React context
│       ├── features/        # feature folders (pages + feature services)
│       └── services/        # shared API and WebSocket clients
├── ml/
│   ├── artifacts/           # versioned inference artifacts
│   └── training/            # offline notebooks, scripts and extracted helpers
├── docs/                    # architecture, API, deployment, development, project
├── infrastructure/          # shared deployment assets and scripts
├── .github/workflows/       # backend, frontend and integration CI
└── docker-compose.yml
```

## 3. Runtime topology

```
+---------------------------+        HTTP REST / WebSocket        +----------------------------+
| React SPA (Vite build,     | <--------------------------------> | FastAPI application        |
| served by Nginx)          |                                    | (modular monolith)         |
+---------------------------+                                    +-------------+--------------+
                                                                               |
                     +---------------------+-------------------+---------------+
                     |                     |                   |
          +----------v---------+ +---------v--------+ +--------v-----------+
          | PostgreSQL /       | | ML inference     | | External services  |
          | TimescaleDB        | | (artifacts or    | | (OpenWeatherMap,   |
          | (SQLAlchemy +      | | labelled mock)   | | NOAA ONI dataset)  |
          | Alembic)           | +------------------+ +--------------------+
          +--------------------+
                                                                               ^
                                                                               |
                                                                ESP32 / IoT telemetry
                                                                POST /api/v1/telemetry
```

The simulator, scenario generator and CSV replay paths feed the same ingestion
services as physical hardware, so downstream scoring, alerting and WebSocket
broadcasts are identical.

## 4. Backend: modular monolith

### 4.1 Composition

- `app/main.py` builds the FastAPI app, registers CORS, exception handlers,
  the lifespan hook and both HTTP and WebSocket routers.
- `app/api/v1/router.py` is the single composition point for versioned HTTP
  routers. Domain modules never import each other's routers.
- `app/core/lifespan.py` starts the development simulator and optional demo
  seeding. **Schema creation belongs to Alembic**, never to application
  startup.

### 4.2 Domain modules

Each module under `app/modules/<domain>/` contains the layers it needs:

| File | Responsibility |
|---|---|
| `router.py` | HTTP endpoints and request validation |
| `schemas.py` | Pydantic request/response models |
| `models.py` | SQLAlchemy ORM models |
| `repository.py` | Database access for that domain |
| `service.py` | Business rules independent of HTTP |

Current domains:

`auth`, `transformer`, `telemetry`, `dashboard`, `anomaly`, `maintenance`,
`alerts`, `reports`, `environment`, `thermal_stress`, `simulation`, `motor`.

Motor is deliberately self-contained: it owns `app/modules/motor/`, its
`motor_*` tables, its YAML configuration and its WebSocket routes. Isolation
tests fail the build if motor code imports transformer telemetry models or
services.

### 4.3 Request pipeline

```
POST /api/v1/telemetry
  -> TelemetryService.process_telemetry
     -> resolve/create transformer
     -> persist SensorReading
     -> ThermalStressService.calculate_stress_index
     -> get_ml_service().predict(...)
     -> persist AnomalyResult + HealthScore
     -> MaintenanceRecommendationService.evaluate
     -> persist MaintenanceRecommendation
     -> AlertService.process_telemetry_alerts (dedup + cooldown)
     -> broadcast_telemetry (WebSocket fan-out)
```

Every step uses the same domain services as the read endpoints, so a reading
shown on the dashboard is the same reading that drove alerts and maintenance
recommendations.

### 4.4 Authentication

`AUTH_REQUIRED` defaults to `false` for local development. Protected domain
routers are always wired with `Depends(require_auth)`, which becomes a no-op
when the flag is false and enforces a bearer JWT when it is true. Production
deployments **must** set `AUTH_REQUIRED=true` and provide a strong
`JWT_SECRET`.

### 4.5 Database and migrations

- One declarative `Base` in `app/database/base.py`; `load_models()` imports
  every ORM model exactly once for Alembic autogeneration.
- The migration chain is unchanged:
  `faea4dc1dd55 -> 4c2a1f7e9b10 -> b7c1d2e3f4a5` (`b7c1d2e3f4a5` is head).
- Local SQLite and PostgreSQL both use the same models and migrations.
- Seeding is opt-in through `SEED_DEMO_DATA`; `scripts/seed.py` never creates
  tables and never overwrites existing rows.

## 5. ML: training and inference are separate

See [ml-architecture.md](ml-architecture.md) for the full contract and model
provenance. Summary:

- Runtime inference lives in `backend/app/ml/` and is cached per process.
- Artifacts live in `ml/artifacts/transformer/lstm_vae/` and are selected by a
  single `ML_ARTIFACT_DIR` setting.
- `ML_MODE` is explicit: `mock`, `production` or `auto`.
- Training code and notebooks live in `ml/training/` and are never imported by
  the API.

## 6. Frontend architecture

See [frontend-architecture.md](frontend-architecture.md). Summary:

- `src/app/` owns composition: `App`, `router`, `providers`.
- `src/features/<feature>/pages` owns route-level screens.
- `src/components/` holds shared charts, cards, gauges and layout.
- `src/services/` holds the shared HTTP and WebSocket clients.
- Routes are unchanged, with `/devices-sensors` and `/settings` added from the
  documentation copy of the UI.

## 7. Deployment

Docker Compose runs PostgreSQL/TimescaleDB, the backend image and the Nginx
frontend image. The backend entrypoint applies `alembic upgrade head` before
starting Uvicorn, and the transformer artifacts are mounted read-only. Details:
[Docker deployment](../deployment/docker-deployment.md) and
[environment configuration](../deployment/environment-configuration.md).

## 8. Observability and failure behaviour

- `GET /health` reports service status, environment and version; Compose and
  CI use it as the readiness probe.
- Structured logging is configured in `app/core/logging.py`.
- Domain errors are translated by `app/core/exceptions.py`.
- Production ML mode fails loudly (`InferenceError`) rather than silently
  serving heuristic scores. `auto` mode falls back to a **labelled** mock so
  development never claims an LSTM result it did not produce.
