# Changelog

## Unreleased

- 2026-12-01: Added the detailed motor implementation plan.
- 2026-12-01: Began motor implementation documentation and repository baseline.
- 2026-12-01: Completed Phase 1 motor foundation: configuration, schemas, SQLAlchemy models, migration, config route, and isolation tests.
- 2026-12-01: Completed Phase 2: sensor validity, state machine/watchdog, feature calculations, and focused tests.
- 2026-12-01: Completed Phase 3: physics, baselines, health/DQ, R1-R7, overlap, and protective logic.
- 2026-12-01: Completed Phase 4: motor ingest, Dummy Feed, replay, and scenario routes.
- 2026-12-01: Completed Phase 5: motor WebSockets, read APIs, dev token, alert lifecycle and hit-history models.
- 2026-12-01: Completed Phase 6: motor Monitor and Rules pages, API/WS clients, navigation, and source-isolated UI.
- 2026-12-01: Completed Phase 7: CSV import/export, motor isolation tests, threshold scan, cleanup, CORS environment support, and environment secret references.
- 2026-12-01: Completed Phase 8: CI workflow, Ruff lint, 85% motor coverage gate, migration round trip, and frontend acceptance build/lint.
- 2026-12-01: Added SIMULATION source, six physics-driven motor scenarios, simulation routes, UI banner/control work, and isolated baseline namespace.

## 2026-12-06 — Monorepo refactor

- Moved backend domain code to `backend/app/modules/<domain>/` with
  router/schemas/models/repository/service layers. API paths unchanged.
- Added `app/api/v1/router.py`, `app/database/`, and shared `app/core/` modules.
- Split ML inference into `artifact_registry.py`, `model_loader.py`,
  `preprocessing.py` and `inference.py`; added explicit mock/production/auto
  modes and a cached singleton.
- Moved transformer artifacts to `ml/artifacts/transformer/lstm_vae/` and the
  legacy autoencoder to `ml/artifacts/transformer/legacy_autoencoder/`.
- Moved training notebook/script to `ml/training/` and added the
  `gridguard_ml` helper package without changing model logic.
- Moved the frontend to feature folders (`src/features`), centralized app
  composition in `src/app`, and ported the unique Devices & Sensors, Settings,
  TopBar, Motor3D and SampleData functionality. Removed the duplicate nested
  docs frontend.
- Added Docker migration entrypoint, healthchecks, artifact/report volumes and
  `.dockerignore` files.
- Added backend/frontend/integration CI workflows; removed `motor-ci.yml`.
- Added Vitest smoke tests and backend pytest/coverage configuration.
- Reorganised documentation into `docs/architecture`, `api`, `deployment`,
  `development`, `project`, `hardware` and `archive`.
- Verification: 55 backend tests passed, Ruff clean, Oxlint exit 0, 3 Vitest
  tests passed, production build succeeded, Compose config valid, Alembic
  chain intact.
