# Environment Configuration

Copy `.env.example` to `.env` and edit values. Never commit `.env`.

## Runtime

| Variable | Default | Description |
|---|---|---|
| `ENV` | `development` | `development`, `test` or `production`. Production requires a strong `JWT_SECRET`. |
| `VERSION` | `1.0.0` | Reported by `/health` and OpenAPI |
| `API_V1_STR` | `/api/v1` | API prefix |

## Database

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./gridguard.db` | SQLAlchemy URL. Compose overrides it with PostgreSQL. |
| `DB_PASSWORD` | none (required by Compose) | Postgres password used by `docker-compose.yml` |

Local PostgreSQL example:

```dotenv
DATABASE_URL=postgresql://postgres:change-me@localhost:5435/gridguard
```

## Security

| Variable | Default | Description |
|---|---|---|
| `JWT_SECRET` | development placeholder | HMAC signing key. **Must** be changed in production. Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `10080` (7 days) | Token lifetime |
| `AUTH_REQUIRED` | `false` | When `true`, protected routers require a bearer token. Set `true` in production. |

## ML

| Variable | Default | Description |
|---|---|---|
| `ML_MODE` | `auto` | `mock`, `production` or `auto` |
| `ML_ARTIFACT_DIR` | `ml/artifacts/transformer/lstm_vae` | Single directory containing `model.keras`, `scaler.joblib`, `metadata.json` and optional baseline |
| `WEATHER_API_KEY` | empty | OpenWeatherMap key; falls back to simulated weather when absent |

Mode summary:

- `mock` — deterministic, labelled heuristic; no TensorFlow execution.
- `auto` — real artifacts when valid, otherwise labelled heuristic.
- `production` — real artifacts required; raises on failure.

## Demo data and simulator

| Variable | Default | Description |
|---|---|---|
| `SEED_DEMO_DATA` | `false` | Insert idempotent demo users/transformers/telemetry/alerts/reports |
| `DEMO_OPERATOR_EMAIL` | `operator@gridguard.ai` | Demo operator account |
| `DEMO_OPERATOR_PASSWORD` | `gridguard123` | Demo operator password |
| `DEMO_ADMIN_EMAIL` | `admin@gridguard.ai` | Demo admin account |
| `DEMO_ADMIN_PASSWORD` | `admin123` | Demo admin password |
| `SIMULATOR_ENABLED` | `true` | Run the background development simulator |
| `MOTOR_ALERTS_ON_DUMMY` | `0` | Allow motor alerts during dummy/replay sources |

> Demo credentials are development-only. Never enable demo seeding with
> production data.

## Reports

| Variable | Default | Description |
|---|---|---|
| `REPORTS_OUTPUT_DIR` | `reports/generated` | Directory for generated PDF/CSV reports |

## CORS and frontend

| Variable | Default | Description |
|---|---|---|
| `CORS_ORIGINS` | `http://localhost:3000,http://localhost:5173,http://localhost:3002` | Comma-separated allowed origins |
| `VITE_API_BASE_URL` | `/api/v1` | Frontend API base; Vite proxies `/api` and `/ws` to `localhost:8000` in development |

## Compose overrides

`docker-compose.yml` sets the following inside the backend container:

```dotenv
ENV=development
DATABASE_URL=postgresql://postgres:${DB_PASSWORD}@postgres:5432/gridguard
JWT_SECRET=${JWT_SECRET}
AUTH_REQUIRED=false
SEED_DEMO_DATA=true
SIMULATOR_ENABLED=true
ML_MODE=mock
ML_ARTIFACT_DIR=/app/ml/artifacts/transformer/lstm_vae
REPORTS_OUTPUT_DIR=/app/reports/generated
CORS_ORIGINS=http://localhost:3000,http://localhost:3002,http://localhost:5173
```

Override them in `.env` or with an `environment:` block in a Compose override
file under `infrastructure/docker/`.
