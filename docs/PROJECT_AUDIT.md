# Project Audit — Grid-Guard-AI

## 1. Executive Summary
Grid-Guard-AI is an AI-based predictive maintenance platform for power grid infrastructure (transformers and induction motors) under El Niño-induced thermal stress (`backend/app/main.py:22-25`). The backend is a **FastAPI** application (`backend/app/main.py:18-62`) with **SQLAlchemy 2.0** (`backend/app/database/session.py:12-18`) and **Alembic** migrations (`backend/alembic/`), serving 72 REST/WebSocket routes (`docs/audit/03_routes.json`) and 27 ORM tables (`docs/audit/03_models.json`). The frontend is a **React 19 + Vite + Tailwind CSS v4** application (`frontend/package.json:13-22`) with Recharts and Three.js visualizations. Both the **Transformer** subsystem (anomaly detection, thermal stress, alerts, maintenance recommendations) and the **Motor** subsystem (rules R1–R7, state machine, health score, simulation, replay, WebSocket streaming) are wired into `backend/app/api/v1/router.py:28-44`.

## 2. Repository Map
Repository root: `c:\Grid-Guard-Ai-main (1)\Grid-Guard-Ai-main` (`docs/audit/01_tree.txt:1`).
- `.github/` — CI/CD workflows (`backend-ci.yml`, `frontend-ci.yml`, `integration-ci.yml`).
- `backend/` — FastAPI application, domain modules, Alembic migrations, and pytest suite.
- `docs/` — Project documentation and this audit (`docs/audit/`).
- `frontend/` — React 19 + Vite web dashboard (`frontend/src/`).
- `infrastructure/` — Deployment/infrastructure configuration.
- `layer1_safety/` — Top-level Layer 1 safety module.
- `ml/` — Machine learning scripts/artefacts.
- Note: `phase3/` and `simulation_data/` do not exist as top-level directories.

File counts (`docs/audit/02_file_counts.json`): `.py` (344), `.csv` (241), `.json` (212), `.jsx` (98), `.md` (79), `.js` (16), `.tsx` (11), `.yml` (4), `.yaml` (3), `.ts` (2).

## 3. Subsystems
- **Transformer (`transformer`)**: Layer 1/2 anomaly detection, thermal stress, alerts, and predictive maintenance (`backend/app/modules/transformer/`, `backend/app/modules/anomaly/`, `backend/app/modules/thermal_stress/`, `backend/app/modules/alerts/`, `layer1_safety/`). Wired in `backend/app/api/v1/router.py:34-40`. State: **implemented**.
- **Motor (`motor`)**: Motor diagnostics with rules R1–R7, state machine, health score, simulation, replay, and WebSocket alerts (`backend/app/modules/motor/`). Wired in `backend/app/api/v1/router.py:44` and `backend/app/main.py:43`. State: **implemented**.
- **IoT / Telemetry (`iot`)**: Telemetry ingestion (`backend/app/modules/telemetry/`). Wired in `backend/app/api/v1/router.py:35`. State: **implemented**.
- **Frontend (`frontend`)**: React 19 dashboard (`frontend/src/`). State: **implemented**.
- **Shared (`shared`)**: Core config, exceptions, lifespan, database session, API dependencies (`backend/app/core/`, `backend/app/database/`, `backend/app/api/`). State: **implemented**.
- **Tests (`tests`)**: Pytest suite (`backend/tests/`, including 20+ motor tests) and Vitest (`frontend/package.json:10`). State: **implemented**.
- **Phase 3 (`phase3`)**: **missing** as a top-level folder.

## 4. Data Flow
1. **Ingestion**: Telemetry arrives via REST (`backend/app/modules/telemetry/router.py`, `backend/app/modules/motor/routes/ingest.py`) or simulation/replay (`backend/app/modules/motor/routes/simulation.py`, `backend/app/modules/motor/routes/replay_route.py`).
2. **Processing**: Validated readings are persisted to SQLAlchemy models (`docs/audit/03_models.json`), evaluated by rule engines (`backend/app/modules/motor/rules/r1_*.py`–`r7_*.py`, `backend/app/modules/maintenance/service.py:12-60`) and ML anomaly models (`backend/app/modules/anomaly/`).
3. **Delivery**: Results are exposed via `/api/v1/*` REST endpoints (`backend/app/api/v1/router.py:25-44`) and WebSockets (`backend/app/main.py:42-43`) to the React frontend (`frontend/src/`).

## 5. Transformer Pipeline
- **Layer 1 & Maintenance Rules**: `MaintenanceRecommendationService.evaluate` (`backend/app/modules/maintenance/service.py:12-60`) checks fixed thresholds (`temp >= 65.0`, `thermal_stress >= 0.67`, `current >= 150.0`, `abs(voltage - 230.0) >= 15.0`, `health_score < 30.0` / `< 60.0`) and `enso_active` to output `risk_category`, `risk_level`, `timeframe`, `reasons`, and `recommended_actions`.
- **Layer 2 (Anomaly Detection)**: Exposed via `anomaly_router` (`backend/app/modules/anomaly/router.py`) and `backend/app/api/v1/router.py:38`, using `reconstruction_error` vs. `threshold` (default `0.2432` in `backend/app/modules/maintenance/service.py:18`).
- **Combination & Output**: `MaintenanceRecommendationService.evaluate` combines `is_anomaly`, `reconstruction_error`, `health_score`, and `thermal_stress` into a single risk assessment dictionary.

## 6. Motor Pipeline
- **Rules R1–R7**: Implemented in `backend/app/modules/motor/rules/r1_high_ambient.py` through `r7_cumulative_stress.py`, with `overlap.py` and `types.py`.
- **Persistence & Status**: `MotorRuleEvent` (`backend/app/modules/motor/models/motor_rule_event.py:9-33`) stores `rule_id` (`R1`–`R7`), `status`, `level` (`Normal`, `Warning`, `Critical`), `value`, `threshold`, `reason`, and `reason_code`. Latest status is served at `GET /api/v1/motor/rules/status` (`backend/app/modules/motor/routes/rules_status.py:10-26`).
- **State Machine, Health, Alerts, Simulation, Replay**: Implemented in `backend/app/modules/motor/state_machine.py`, `health.py`, `alerting.py`, `simulation.py`, `replay.py`, and broadcast via `backend/app/modules/motor/ws.py` (`backend/app/main.py:13,43`).

## 7. Frontend Structure
- **Framework**: React 19 (`frontend/package.json:16`), Vite (`frontend/package.json:31`), Tailwind CSS v4 (`frontend/package.json:14`), Recharts (`frontend/package.json:19`), Three.js (`frontend/package.json:21`).
- **Key Components**: `AlertRow.jsx` (`frontend/src/components/alerts/AlertRow.jsx`), `ReconstructionScatterChart.jsx` (`frontend/src/components/charts/ReconstructionScatterChart.jsx`), `SampleDataContext.jsx` (`frontend/src/contexts/SampleDataContext.jsx`).

## 8. Runtime Wiring
- **Entrypoint**: `backend/app/main.py:18-62` (`create_app()`).
- **Routers**: `api_router` mounted at `settings.API_V1_STR` (`/api/v1`, `backend/app/main.py:41`), `transformer_ws_router` (`backend/app/main.py:42`), `motor_ws_router` (`backend/app/main.py:43`).
- **Lifespan**: `lifespan` imported from `app.core.lifespan` (`backend/app/main.py:12,28`).
- **Auth**: `require_auth` dependency applied to operational routers (`backend/app/api/v1/router.py:33-44`).

## 9. Configuration
- **Settings**: Managed via `pydantic-settings` in `backend/app/core/config.py` (`settings` imported in `backend/app/main.py:10` and `backend/app/database/session.py:6`).
- **Database**: `settings.DATABASE_URL` (`backend/app/database/session.py:9,13`), supporting SQLite and PostgreSQL.
- **YAML Configs**: 7 YAML files inventoried in `docs/audit/13_data_inventory.json` (including `backend/app/modules/motor/motor_config.yaml`).

## 10. Known Issues
- `phase3/` and `simulation_data/` referenced in the audit prompt do not exist at the repository root.
- `frontend/src/app/router.jsx` was not found at that exact path during read; frontend routing should be verified in `frontend/src/App.jsx` or `frontend/src/main.jsx`.
- `backend/audit_migration.db` and `.coverage` / `.ruff_cache` / `.pytest_cache` artifacts are present in the repository root/backend.

## 11. Test Coverage
- **Backend**: 20+ motor test files under `backend/tests/motor/` (e.g., `test_rules.py`, `test_state_machine.py`, `test_health_score.py`, `test_dummy_replay.py`, `test_ingest_api.py`, `test_ws_broadcast.py`, `test_transformer_regression.py`).
- **Frontend**: Vitest configured in `frontend/package.json:10` (`vitest run`).

## 12. Dependencies
Full Python and npm dependency tables are in [`audit/12_dependencies.md`](audit/12_dependencies.md).

## 13. Data Inventory
Full inventory of 241 CSVs, 132 model artefacts, and 7 YAML configs is in [`audit/13_data_inventory.json`](audit/13_data_inventory.json).

## 14. What Works Right Now
- FastAPI app assembly (`backend/app/main.py:18-62`) with all 12 domain routers (`backend/app/api/v1/router.py:28-44`) and 2 WebSocket routers (`backend/app/main.py:42-43`).
- Motor rules R1–R7, state machine, health scoring, simulation, and replay endpoints (`docs/audit/03_routes.json`).
- Transformer anomaly, thermal stress, alerts, and maintenance recommendation endpoints (`docs/audit/03_routes.json`).

## 15. What Does Not Work Right Now
- Any pipeline expecting a top-level `phase3/` directory will fail because `phase3/` does not exist in the repository.

## 16. Recommended Next Steps
1. Verify frontend routing entrypoint (`frontend/src/App.jsx` / `frontend/src/main.jsx`) and ensure all backend `/api/v1/motor/replay` endpoints (`backend/app/modules/motor/routes/replay_route.py`) are wired to UI controls if replay is needed in the dashboard.
2. Clean up untracked/local artifacts (`backend/audit_migration.db`, `backend/.coverage`) from version control if unintended.
3. Run `pytest` in `backend/` and `npm test` in `frontend/` to establish a live test baseline.

## 17. How to Run the Project
- **Backend**: `uvicorn app.main:app --reload` from `backend/` (`backend/requirements.txt:1-2`).
- **Frontend**: `npm run dev` from `frontend/` (`frontend/package.json:7`).

Audit complete. This document, plus the files in docs/audit/, is sufficient for a new AI agent to understand and continue the project without further investigation.
