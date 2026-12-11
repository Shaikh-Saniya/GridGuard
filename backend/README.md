# GridGuard AI — Backend

FastAPI modular monolith for transformer and motor predictive maintenance.

## Quick start

```bash
python -m venv venv
# Windows: .\venv\Scripts\activate
# Linux/macOS: source venv/bin/activate

pip install -r requirements-dev.txt

alembic upgrade head
python -m scripts.seed        # optional demo data
uvicorn app.main:app --host 0.0.0.0 --reload --port 8000
```

- API: `http://localhost:8000`
- Swagger: `http://localhost:8000/docs`
- Health: `http://localhost:8000/health`

For an ESP32 on the same LAN, configure its API base URL with this computer's
LAN IPv4 address, not `localhost`; motor readings must POST to
`/api/v1/motor/ingest` with `motor_id="motor-A"` and `source="LIVE"`.

Full instructions: [`../docs/development/local-setup.md`](../docs/development/local-setup.md).

## Layout

```
app/
├── api/v1/          # router composition + transformer WebSocket
├── core/            # config, logging, exceptions, lifespan
├── database/        # Base, session, get_db
├── integrations/    # weather / NOAA ONI
├── ml/              # artifact registry, loader, preprocessing, inference
└── modules/         # auth, transformer, telemetry, dashboard, anomaly,
                     # maintenance, alerts, reports, environment,
                     # thermal_stress, simulation, motor
alembic/             # migration history (head: b7c1d2e3f4a5)
scripts/             # seed and operational scripts
tests/               # pytest suites
```

Architecture: [`../docs/architecture/backend-architecture.md`](../docs/architecture/backend-architecture.md).
API reference: [`../docs/api/api-overview.md`](../docs/api/api-overview.md).

## Configuration

Environment variables are read by `app/core/config.py`. See
[`../docs/deployment/environment-configuration.md`](../docs/deployment/environment-configuration.md).

Key values:

```dotenv
DATABASE_URL=sqlite:///./gridguard.db
JWT_SECRET=local-development-secret
AUTH_REQUIRED=false
ML_MODE=auto
ML_ARTIFACT_DIR=../ml/artifacts/transformer/lstm_vae
SEED_DEMO_DATA=false
```

## Quality gates

```bash
ruff check app tests scripts
ML_MODE=mock ENV=test pytest tests -q
```

Current baseline: Ruff clean, 55 tests passing.

## Migrations

```bash
alembic heads          # b7c1d2e3f4a5
alembic upgrade head
alembic downgrade faea4dc1dd55
alembic upgrade head
```

The application never creates tables at startup; Alembic owns the schema. The
Docker entrypoint applies migrations before Uvicorn starts.
