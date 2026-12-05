# Refactor Report

> Completed 2026-12-06. This report records the repository restructuring from the
> original flat backend/frontend layout to the monorepo architecture.

## Result

- Backend: FastAPI modular monolith under `backend/app/modules/<domain>/`.
- Frontend: feature-based React application under `frontend/src/features/`.
- ML: runtime inference in `backend/app/ml/`; artifacts and training separated
  under `ml/`.
- Infrastructure: Docker entrypoint/migrations, healthchecks, artifact mounts,
  `.dockerignore` files.
- CI: backend, frontend and integration workflows.
- Documentation: reorganized into architecture, API, deployment, development,
  project, hardware and archive sections.

A machine-readable list of every path changed is available with:

```bash
git show --name-status de9a55a
```

## Repository tree (abridged)

```
.github/workflows/{backend-ci,frontend-ci,integration-ci}.yml
backend/
  app/{api,core,database,integrations,ml,modules}/
  alembic/versions/ (faea4dc1dd55 -> 4c2a1f7e9b10 -> b7c1d2e3f4a5)
  scripts/{__init__,seed}.py
  tests/motor/ (20 test modules)
  Dockerfile, docker-entrypoint.sh, pyproject.toml
  requirements.txt, requirements-dev.txt, README.md
frontend/
  src/{app,components,contexts,features,services}/
  tests/{app,setup.js}
  Dockerfile, nginx.conf, vite.config.js, vitest.config.js
  package.json, README.md
ml/
  artifacts/transformer/{lstm_vae,legacy_autoencoder}/
  artifacts/motor/
  training/{notebooks,scripts,src/gridguard_ml,data,configs,tests,reports}
  README.md
docs/
  README.md
  architecture/{system,backend,frontend,ml}-architecture.md, decisions.md
  api/api-overview.md
  deployment/{docker-deployment,environment-configuration}.md
  development/{local-setup,testing,simulation-mode}.md
  hardware/{README.md,esp32-diagram.html}
  project/{overview,implementation-status,known-issues,changelog,
           implementation-plan,project-documentation,refactor-report}.md
  phases/, session-handoffs/, screenshots/, archive/
infrastructure/{docker,scripts}/README.md
docker-compose.yml, README.md, LICENSE
```

## Moved

The refactor moved 120 tracked paths. Grouped summary:

### Backend (93 moves)

- `backend/app/api/routes/*.py` -> `backend/app/modules/<domain>/router.py`
- `backend/app/models/*.py` -> `backend/app/modules/<domain>/models.py`
- `backend/app/schemas/*.py` -> `backend/app/modules/<domain>/schemas.py`
- `backend/app/services/*.py` -> `backend/app/modules/<domain>/service.py`
- `backend/app/motor/**` -> `backend/app/modules/motor/**` (wholesale, tests
  and YAML config included)
- `backend/seed.py` -> `backend/scripts/seed.py`
- `backend/app/core/database.py` -> split into `backend/app/database/{base,
  session,dependencies}.py`
- `backend/models/final_*` and legacy artifacts ->
  `ml/artifacts/transformer/{lstm_vae,legacy_autoencoder}/`

### Frontend (17 moves)

- `frontend/src/App.jsx` -> `frontend/src/app/App.jsx`
- `frontend/src/context/*` -> `frontend/src/contexts/*`
- `frontend/src/pages/*` -> `frontend/src/features/<feature>/pages/*`
- `frontend/src/pages/motor/*` -> `frontend/src/features/motor/pages/*`
- `frontend/src/services/api.js` -> `frontend/src/services/apiClient.js`
- `frontend/src/services/websocket.js` ->
  `frontend/src/services/websocketClient.js`
- `frontend/src/services/motor_*.js` ->
  `frontend/src/features/motor/services/motor{Api,WebSocket}.js`

### ML and docs (10 moves)

- `ml_training/gridguard_colab_training.py` ->
  `ml/training/scripts/gridguard_colab_training.py`
- `ml_training/gridguard_autoencoder_training.ipynb` ->
  `ml/training/notebooks/gridguard_autoencoder_training.ipynb`
- `backend/app/models/transformer_3feature_cleaned.csv` ->
  `ml/training/data/processed/transformer_3feature_cleaned.csv`
- `high_risk_transformer_96_readings.csv` ->
  `ml/training/data/raw/high_risk_transformer_96_readings.csv`
- `docs/architecture.md` -> `docs/architecture/system-architecture.md`
- `docs/architecture-decisions.md` -> `docs/architecture/decisions.md`
- `docs/project-overview.md` -> `docs/project/overview.md`
- `docs/implementation-*.md`, `known-issues.md`, `changelog.md` ->
  `docs/project/`
- `docs/PROJECT_DOCUMENTATION.md` -> `docs/project/project-documentation.md`
- `docs/simulation-mode.md` -> `docs/development/simulation-mode.md`
- `docs/esp32_diagram.html` -> `docs/hardware/esp32-diagram.html`
- `PROJECT_STATUS.md` -> `docs/archive/project-status.md`

## Created

### Backend

- `app/api/v1/router.py` — single versioned router composition point.
- `app/core/{logging,exceptions,lifespan}.py`.
- `app/database/{base,session,dependencies,__init__}.py`.
- `app/modules/*/repository.py` — auth, transformer, telemetry, dashboard,
  anomaly, maintenance, alerts, reports, environment.
- `app/modules/*/service.py` — auth and telemetry services.
- `app/ml/{artifact_registry,model_loader,preprocessing}.py` — split from the
  previous monolithic inference module.
- `scripts/__init__.py`.
- `tests` updates for new module paths.

### Frontend

- `src/app/{App.jsx,router.jsx,providers.jsx}`.
- `src/features/...` folders for every route.
- Ported unique functionality: `features/devices/pages/DevicesSensors.jsx`,
  `features/settings/pages/Settings.jsx`,
  `components/layout/TopBar.jsx`,
  `components/visualization/Motor3DView.jsx`,
  `contexts/SampleDataContext.jsx`.
- `vitest.config.js`, `tests/setup.js`, `tests/app/smoke.test.jsx`.
- `src/services/apiClient.js`, `src/services/websocketClient.js`.

### ML / infrastructure / docs / CI

- `ml/README.md`, `ml/artifacts/README.md`, `ml/training/README.md`,
  `ml/training/pyproject.toml`.
- `ml/training/src/gridguard_ml/` helper package (features, preprocessing,
  models, calibration, evaluation).
- `backend/docker-entrypoint.sh`, `backend/.dockerignore`,
  `frontend/.dockerignore`.
- `docs/README.md`, architecture/API/deployment/development/hardware docs.
- `infrastructure/{README.md,docker/README.md,scripts/README.md}`.
- `.github/workflows/{backend-ci,frontend-ci,integration-ci}.yml`.
- `backend/requirements-dev.txt`, pytest/coverage config in
  `backend/pyproject.toml`.
- Root `.editorconfig`, updated `.env.example`, `.gitignore`.
- `LICENSE` (MIT, matching the existing README declaration).
- `backend/README.md`, `frontend/README.md` (replaced the Vite template).

## Merged / ported

The documentation copy of the frontend (`docs/frontend/frontend`, untracked,
~173 MB) contained five unique pieces of functionality. These were ported into
the canonical app before the duplicate tree was removed:

1. `TopBar` layout component.
2. `Motor3DView` visualization.
3. `SampleDataContext` demo-data provider.
4. `DevicesSensors` page.
5. `Settings` page.

Their `gg-*` surface styles were added to `frontend/src/index.css`; `three` was
added to `frontend/package.json`. The canonical UI was retained rather than
replacing it with the documentation copy's visual redesign.

## Removed

- `backend/app/models/` — replaced by per-domain models.
- `backend/app/schemas/` — replaced by per-domain schemas.
- `backend/app/services/` — replaced by per-domain services.
- `backend/app/api/routes/` — replaced by per-domain routers.
- `backend/app/motor/` — moved to `backend/app/modules/motor/`.
- `backend/models/` — moved to `ml/artifacts/`.
- `ml_training/` — moved to `ml/training/`.
- `backend/seed.py` — moved to `backend/scripts/seed.py`.
- `backend/app/core/database.py` — replaced by `app/database/`.
- `docs/frontend/` — duplicate nested frontend, removed after porting unique
  functionality.
- `docs/GridGuard_AI_Project_Documentation.doc/.docx` — duplicate of archived
  copies (identical SHA-256); root copies also removed.
- `PROJECT_STATUS.md` — moved to `docs/archive/project-status.md`.
- `backend/generated_reports/*.pdf` — generated runtime output; new reports go
  to `REPORTS_OUTPUT_DIR`.
- `.github/workflows/motor-ci.yml` — replaced by the three split workflows.

## Verification

| Check | Result |
|---|---|
| `python -c "import app.main"` | OK |
| `alembic heads` | `b7c1d2e3f4a5 (head)` |
| `alembic history` | 3-revision chain intact |
| `pytest tests -q` (ML_MODE=mock) | **55 passed** |
| `ruff check app tests scripts` | All checks passed |
| `npm test` | **3 passed** |
| `npm run lint` | exit 0 (pre-existing warnings) |
| `npm run build` | success, ~793 kB single chunk warning |
| `docker compose config --quiet` | valid with required secrets |
| Markdown link check | 0 missing local links |
| `git diff --check` | clean |

Docker images were not built in this environment because the Docker daemon was
not running. The Compose model and Dockerfiles were validated statically.

## Remaining issues

1. No browser end-to-end or visual regression suite.
2. Frontend production bundle is not code-split (~793 kB chunk warning).
3. Historical Colab script trains a different model (7-feature Dense ETTm1)
   than the deployed 3-feature LSTM; documented, artifacts preserved.
4. Transformer route behaviour lacks a dedicated regression suite.
5. `npm audit` reports 4 high-severity dependency findings (pre-existing).
6. Pydantic v2 deprecation warnings for class-based `Config` remain.

## Run instructions

```bash
# Backend
cd backend
pip install -r requirements-dev.txt
alembic upgrade head
python -m scripts.seed        # optional
ML_MODE=mock uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend
npm ci
npm run dev                   # http://localhost:3000

# Docker
cp .env.example .env          # set DB_PASSWORD, JWT_SECRET
docker compose up --build -d  # frontend :3002, backend :8003
```

See [`../development/local-setup.md`](../development/local-setup.md) for the full
guide.
