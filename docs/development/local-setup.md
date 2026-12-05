# Local Setup

Two supported paths: Docker Compose (fastest) or a local Python + Node
environment (best for development).

## Option A — Docker Compose

```bash
cp .env.example .env
# edit .env: set DB_PASSWORD and JWT_SECRET
docker compose up --build -d
```

- Frontend: `http://localhost:3002`
- API: `http://localhost:8003`
- Swagger: `http://localhost:8003/docs`

See [Docker deployment](../deployment/docker-deployment.md) for details.

## Option B — Local development

### Prerequisites

| Tool | Version |
|---|---|
| Python | 3.11 (3.10 is not supported by the pinned TensorFlow 2.16–2.18 range) |
| Node.js | 20 LTS (18+ should work) |
| npm | 9+ |
| PostgreSQL/TimescaleDB | Optional; SQLite is the default |

### 1. Backend

```bash
cd backend

python -m venv venv
# Windows
.\venv\Scripts\activate
# Linux/macOS
source venv/bin/activate

pip install -r requirements-dev.txt
```

Create a root `.env` (or copy `.env.example`) and set at least:

```dotenv
ENV=development
DATABASE_URL=sqlite:///./gridguard.db
JWT_SECRET=local-development-secret
AUTH_REQUIRED=false
ML_MODE=mock
SEED_DEMO_DATA=true
```

Apply the schema and optionally seed demo data:

```bash
alembic upgrade head
python -m scripts.seed        # optional; requires SEED_DEMO_DATA or explicit run
```

Start the API:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- API: `http://localhost:8000`
- Swagger: `http://localhost:8000/docs`
- Health: `http://localhost:8000/health`

> The application never creates tables at startup. If you skip
> `alembic upgrade head`, requests will fail with missing-table errors.

### 2. Frontend

```bash
cd frontend
npm ci
npm run dev
```

Vite serves `http://localhost:3000` and proxies `/api` and `/ws` to
`http://localhost:8000` (see `frontend/vite.config.js`). Start the backend
before opening the app.

### 3. Optional: real LSTM inference

The default local mode is `ML_MODE=mock`. To exercise the deployed model:

```dotenv
ML_MODE=production
ML_ARTIFACT_DIR=../ml/artifacts/transformer/lstm_vae
```

Requirements:

- `tensorflow-cpu`, `joblib`, `scikit-learn` installed (included in
  `requirements.txt`).
- The artifact directory contains `model.keras`, `scaler.joblib` and
  `metadata.json`.
- Your machine has enough memory for TensorFlow (several hundred MB).

For development convenience, `ML_MODE=auto` uses the real artifacts when they
load and otherwise returns a clearly labelled heuristic result.

## Demo credentials

When `SEED_DEMO_DATA=true`:

| Role | Email | Password |
|---|---|---|
| Operator | `operator@gridguard.ai` | `gridguard123` |
| Admin | `admin@gridguard.ai` | `admin123` |

Change or disable these accounts outside local development.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `no such table` | Run `alembic upgrade head` from `backend/` |
| `required variable DB_PASSWORD is missing` | Set `DB_PASSWORD` in `.env` before `docker compose` |
| `422` on telemetry | Check the payload against [API overview](../api/api-overview.md) |
| Dashboard shows heuristic values | `ML_MODE=mock`, or artifacts failed to load; check backend logs |
| WebSocket does not connect | Backend must run on port 8000 behind the Vite proxy |
| TensorFlow install is slow | Expected; `tensorflow-cpu` is large. Mock mode does not need it at runtime, but it is in `requirements.txt` for production parity. |
