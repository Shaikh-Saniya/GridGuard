# Testing and Quality Gates

## Backend

```bash
cd backend
pip install -r requirements-dev.txt

# Static analysis
ruff check app tests scripts

# Full test suite
ENV=test ML_MODE=mock DATABASE_URL=sqlite:///./test_suite.db pytest tests -q

# Motor-only suite with coverage gate (used by CI)
pytest tests/motor -q --cov=app/modules/motor --cov-fail-under=85
```

On Windows PowerShell:

```powershell
$env:ENV='test'; $env:ML_MODE='mock'; $env:DATABASE_URL='sqlite:///./test_suite.db'
python -m pytest tests -q
```

Current baseline (2026-12-06): **55 passed** in the motor suite, Ruff clean.
Tests use `ML_MODE=mock`, so TensorFlow is not required to run the suite.

### Migration round trip

```bash
cd backend
alembic heads
alembic upgrade head
alembic downgrade faea4dc1dd55
alembic upgrade head
```

The chain is `faea4dc1dd55 -> 4c2a1f7e9b10 -> b7c1d2e3f4a5`.

## Frontend

```bash
cd frontend
npm ci

npm run lint     # oxlint; exits 0 with warnings
npm test         # vitest smoke tests
npm run build    # production build in dist/
```

Baseline: lint exits `0` with pre-existing warnings; Vitest smoke suite passes;
the build succeeds and warns that the main chunk exceeds 500 kB.

## Docker / integration

```bash
# Validate the Compose model (requires DB_PASSWORD and JWT_SECRET)
DB_PASSWORD=test JWT_SECRET=test docker compose config --quiet

# Full stack smoke test
docker compose up --build -d
curl -fsS http://localhost:8003/health
curl -fsS http://localhost:3002/ > /dev/null
docker compose exec -T backend alembic current
docker compose down -v
```

## CI workflows

| Workflow | Scope |
|---|---|
| `.github/workflows/backend-ci.yml` | Ruff, migration round trip, motor coverage gate, full pytest |
| `.github/workflows/frontend-ci.yml` | `npm ci`, Oxlint, Vitest, production build |
| `.github/workflows/integration-ci.yml` | Compose build/up, backend health, migrations, frontend reachability |

The previous single-purpose `motor-ci.yml` was superseded by the three
workflows above.

## What is not covered

- No browser end-to-end suite (Playwright/Cypress) yet.
- No visual regression testing.
- Frontend tests are smoke-level; they assert that the app assembly and the
  shared API/WebSocket clients keep their contracts.
- Motor rules are tested in isolation; transformer route behaviour has no
  dedicated regression suite beyond import/Alembic checks.
