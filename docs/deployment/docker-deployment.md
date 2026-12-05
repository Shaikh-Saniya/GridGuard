# Docker Deployment

The stack is defined in `docker-compose.yml` and runs three services:

| Service | Image/build | Host port | Purpose |
|---|---|---|---|
| `postgres` | `timescale/timescaledb:latest-pg15` | `5435` | PostgreSQL/TimescaleDB |
| `backend` | `backend/Dockerfile` | `8003` | FastAPI + migrations |
| `frontend` | `frontend/Dockerfile` | `3002` | Nginx serving the Vite build |

## Prerequisites

- Docker Engine with Compose v2.
- A `.env` file at the repository root (see
  [environment configuration](environment-configuration.md)). At minimum:

```dotenv
DB_PASSWORD=change-me
JWT_SECRET=change-me
```

Compose fails fast if `DB_PASSWORD` or `JWT_SECRET` is missing.

## Start

```bash
docker compose up --build -d
docker compose ps
```

Expected endpoints:

- Frontend: `http://localhost:3002`
- Backend API: `http://localhost:8003`
- Swagger UI: `http://localhost:8003/docs`
- Health probe: `http://localhost:8003/health`

## What happens on backend start

`backend/docker-entrypoint.sh` runs:

```sh
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
```

Migrations are applied before the API accepts traffic, and a migration failure
aborts the container instead of serving a partially migrated schema.

The backend container mounts:

| Host path | Container path | Mode |
|---|---|---|
| `./ml/artifacts` | `/app/ml/artifacts` | read-only |
| `./reports/generated` | `/app/reports/generated` | read-write |

The read-only artifact mount is intentional: containers must never modify
model artifacts.

## Healthchecks

- Postgres uses `pg_isready`.
- Backend calls `http://localhost:8000/health`.
- Frontend waits for the backend to be healthy before starting.

## ML mode in Docker

`docker-compose.yml` defaults to `ML_MODE=mock` for a small, deterministic demo
stack. To use the deployed LSTM:

```dotenv
ML_MODE=production
ML_ARTIFACT_DIR=/app/ml/artifacts/transformer/lstm_vae
```

The image installs `tensorflow-cpu`, so production mode can load the artifacts.
Keep the artifacts mounted read-only and verify `/health` plus a dashboard
request after deployment.

## Demo data

`SEED_DEMO_DATA=true` inserts idempotent demo users, transformers, telemetry,
alerts and reports. It never creates schema and never overwrites existing rows.
Set it to `false` for production.

## Useful commands

```bash
# Logs
docker compose logs -f backend

# Apply migrations manually
docker compose exec backend alembic upgrade head

# Check the current revision
docker compose exec backend alembic current

# Database backup
docker compose exec postgres pg_dump -U postgres gridguard > gridguard.sql

# Rebuild after dependency changes
docker compose build --no-cache backend

# Stop (keeps volumes)
docker compose down

# Stop and delete the database volume (destructive)
docker compose down -v
```

## Image notes

- `backend/.dockerignore` excludes tests, caches, local databases, virtual
  environments and generated reports.
- `frontend/.dockerignore` excludes `node_modules`, `dist`, coverage and env
  files.
- The frontend image is a two-stage build: Node builds `dist/`, then Nginx
  serves it with SPA fallback and proxies `/api/` and `/ws/` to the backend.
- Image size is dominated by TensorFlow. If inference is not required, a
  separate slim image without ML dependencies is a reasonable future split.
