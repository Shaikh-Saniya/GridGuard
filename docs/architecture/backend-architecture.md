# Backend Architecture

The backend is a FastAPI modular monolith. It is a single deployable unit, but
code is organised by business domain rather than by technical layer, so a
domain can evolve (or later be extracted) without cross-cutting edits.

## Package map

```
backend/app/
├── api/
│   ├── deps.py              # require_user / require_auth dependencies
│   └── v1/
│       ├── router.py        # composes every domain router under /api/v1
│       └── ws.py            # transformer telemetry WebSocket
├── core/
│   ├── config.py            # pydantic-settings configuration
│   ├── exceptions.py        # shared exception handlers
│   ├── lifespan.py          # startup/shutdown: simulator, optional seeding
│   └── logging.py
├── database/
│   ├── base.py              # declarative Base + load_models()
│   ├── session.py           # engine + SessionLocal
│   └── dependencies.py      # get_db()
├── integrations/
│   └── weather/             # OpenWeatherMap + NOAA ONI client/cache
├── ml/
│   ├── artifact_registry.py # single configured artifact directory
│   ├── model_loader.py      # Keras/scaler/metadata validation
│   ├── preprocessing.py     # frozen feature order and windowing
│   └── inference.py         # cached mock/production/auto service
└── modules/
    ├── auth/                # users, JWT, /auth/*
    ├── transformer/         # transformer CRUD
    ├── telemetry/           # POST /telemetry + history
    ├── dashboard/           # summary + health trend
    ├── anomaly/             # anomaly status/history
    ├── maintenance/         # recommendation engine
    ├── alerts/              # alert listing and acknowledgement
    ├── reports/             # PDF/CSV generation and downloads
    ├── environment/         # El Niño / ENSO endpoints
    ├── thermal_stress/      # thermal stress calculation
    ├── simulation/          # inject, sequence, CSV replay, dev simulator
    └── motor/               # isolated motor predictive maintenance
```

## Layering rules

1. **Routers** depend on repositories and services; they contain no SQL.
2. **Services** contain business rules and are independent of HTTP. They may
   accept a `Session` when a transaction spans several repositories.
3. **Repositories** are the only place that queries ORM models directly.
4. **Schemas** define the public contract. Response models are never ORM
   classes leaking internal columns.
5. **Modules** may import shared `core`, `database`, `integrations` and `ml`
   packages. Cross-domain imports are limited to models/services that are part
   of a documented workflow (for example telemetry calling anomaly,
   maintenance and alert services).

## Motor isolation

`app/modules/motor/` is intentionally independent:

- It has its own `motor_*` tables and `motor_config.yaml` threshold source.
- It must not import transformer telemetry models or ML services.
- It exposes `/api/v1/motor/*` and `/ws/motor` routes.
- `tests/motor/test_isolation_from_transformer.py` and the AST checks in
  `test_phase1_foundation.py` enforce the boundary in CI.

## Configuration

All configuration is environment driven and validated at startup by
`app/core/config.py`. Production mode rejects the default JWT secret. See
[environment configuration](../deployment/environment-configuration.md).

## Migrations and seeding

- Alembic owns the schema. `alembic upgrade head` runs before the API starts
  in Docker and in CI.
- `alembic/env.py` imports `Base` and `load_models()` so autogeneration sees
  both transformer and motor tables.
- `scripts/seed.py` inserts idempotent demo records only when
  `SEED_DEMO_DATA=true`; it never calls `create_all()`.

## Testing

Tests live in `backend/tests/`. The motor suite is the current coverage gate.
Run:

```bash
cd backend
pytest tests -q
ruff check app tests scripts
```

See [testing](../development/testing.md) for the full matrix.
