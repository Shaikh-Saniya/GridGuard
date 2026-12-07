# GridGuard AI Project Audit

**Audit date:** 2026-12-07  
**Scope:** Current working tree: React/Vite frontend, FastAPI backend, transformer and motor data paths, ML/runtime configuration, API wiring, tests, and documented formulas.  
**Verdict:** **The focused Transformer/Motor demo paths pass code-level tests, but this is not production- or safety-validated.** Real hardware, deployment, and field validation were not performed; unrelated live-data and integration gaps remain.

## Executive summary

### Completed in this change

- Applied a black-and-purple visual system to transformer pages and a darker black surface with stronger purple accents to motor pages.
- Reworked the sidebar into Transformer and Motor workspaces, preserving the mobile slide-in behavior and linking only to routes present in the active app.
- Replaced the broken dashboard import with a persisted-data dashboard. It now polls transformer overview/assets every five seconds and shows sensor values, asset metadata, incident counts/details, source, and timestamp.
- Extended the transformer overview response with persisted `load` and `power_factor` fields.
- Corrected motor scenario/replay controls to call the actual simulation/replay endpoints and display data from the resulting `SIMULATION`/`REPLAY` sources.
- Added expandable complete motor reading/feature JSON so every field returned by those endpoints is inspectable.
- Connected the active Motor Monitor to the interactive Three.js twin and added calculated backend features to the displayed values.
- Bound the Transformer twin's thermal rendering and readouts to its API-backed live values instead of fixed placeholder defaults.
- Persisted Motor protective-trip counters/latch/trip records and enforced a 30-second safe-reading reset interval.
- Connected configured R4 residual, R6 thermal-cycle, and R7 degree-minute calculations to Motor ingest; implemented configured state dwell transitions.
- Made simulation timestamps follow virtual elapsed time and varied synthetic constant-load sensor readings to prevent simulated flatline rejection.
- Corrected Motor health history to return the latest 100 readings in chronological order.
- Replaced the Transformer demo endpoint's 501 response with the actual isolated 25-case runner; it reports case-level results without changing live telemetry.
- Normalized API base URLs with a trailing slash.
- Added a focused transformer overview contract test.

### Overall status by area

| Area | Status | Summary |
|---|---|---|
| Frontend build and routes | Implemented, partial | Vite build succeeds. Transformer and motor workspaces are navigable; many pages still depend on sample data or fall back to it. |
| Transformer dashboard | Connected | Reads persisted `/transformer/overview` and `/transformer/assets`; includes all fields exposed by the overview endpoint. |
| Motor dashboard/monitor | Partially connected | Reads health, state, quality, rules, runs, alerts, latest reading and feature endpoints; scenario/replay wiring is corrected. Motor ID and source selection remain limited. |
| API composition | Implemented | FastAPI OpenAPI inventory confirms transformer, motor, telemetry, simulation, environment, alert, report and auth routes are mounted under `/api/v1`. |
| Transformer anomaly inference | Implemented with caveats | `/anomaly` and dashboard summary call the ML service. Docker Compose defaults `ML_MODE` to `mock`, so this is not necessarily trained-model inference. |
| Transformer rule/incident pipeline | Partial/disconnected | The transformer monitoring contract still reports some rule/model/runtime statuses as `NOT_CONNECTED`; the isolated demo runner does not integrate with live telemetry. |
| Motor rules/calculations | Partial | R4 residual, R6 thermal cycles, and R7 degree-minute inputs are calculated. R1 baseline-delta evaluation and cooling-fit minimum-R² validation remain incomplete. |
| Motor protective trips | Implemented; not safety-certified | Consecutive counters, persistent latch, trip history, and safe-dwell reset are wired and regression-tested. No hardware-in-the-loop validation; not suitable as a safety-rated protection system. |
| Authentication/deployment | Configurable, unsafe defaults for deployment | Auth enforcement defaults to false (including Compose fallback); production must explicitly enable it and provide deployment secrets. |
| Automated validation | Passing with warnings | Transformer/Motor backend suites: 91 tests pass. `frontend_12` build and 5 tests pass; lint completes with existing warnings. |

## Implemented architecture and data flow

- FastAPI is assembled as a modular monolith; `backend/app/api/v1/router.py` mounts domain routers under `/api/v1`, and the application also mounts transformer and motor WebSockets.
- SQLAlchemy persistence is organized by transformer and motor domains; Alembic owns schema changes. The motor package uses its own tables/config and tests enforce transformer isolation.
- Transformer telemetry is accepted by `/telemetry`, persisted, and consumed by dashboard/anomaly/maintenance/thermal endpoints.
- Motor observations flow through `/motor/ingest` or the simulation/replay paths, into validation, feature/rule processing, health history, alerts, and WebSocket broadcasts.
- Vite development proxy targets `localhost:8000`; the Docker frontend Nginx proxy targets the backend service. The API clients default to relative `/api/v1`.
- The transformer UI’s current dashboard now reads persisted backend data directly. The motor monitor polls its selected data source and subscribes to `/ws/motor`.

## Logic and formulas found in the repository

### Transformer

- Thermal rise: `ΔT = transformer_temperature - ambient_temperature`.
- Thermal stress index: `clamp(0.65 * max(0, ΔT) / 45 + 0.35 * max(0, ambient_temperature) / 40, 0, 1)`. Bands are Low below `0.34`, Moderate below `0.67`, otherwise High.
- The mock anomaly path derives stress from temperature, vibration, and current; the single-reading heuristic weights them `0.5 / 0.3 / 0.2`, clamps its score to `[0.12, 0.98]`, and compares against threshold `0.243166`. The production architecture documents an LSTM autoencoder with 96 observations and three ordered features. Verify `ml_mode` in responses before presenting an anomaly score as model output.
- Maintenance is rule based. It creates a risk score as `100 - health_score`, applies risk/action cutoffs to health, thermal stress, anomaly status, and sensor values, and returns recommendations as decision support rather than proof of hardware failure.
- The transformer R1–R7 presentation deductions are explicitly isolated from physical detection, anomaly scoring, and incident severity in `backend/app/modules/transformer/rule_deductions.py`.

### Motor

- Electrical power: `P(W) = voltage(V) * current(mA) / 1000`; a device-reported power value is preferred only when it is within 5% of the derived value.
- Temperature rise: `ΔT = motor_temperature - ambient_temperature`.
- Temperature smoothing uses EMA (`alpha = 0.3`); configured ambient/humidity medians use five samples and current/voltage means use three samples. The ingest service currently supplies only the current observation to these windows, so the median/mean windows do not yet use prior readings.
- Rise rate is an OLS slope over a configured 300-second window, converted to °C/min, with at least 30 samples.
- Cooling time constant fits a line to `log(Tmotor - Tambient)` and returns `tau = -1/slope`; it requires at least eight points and a temperature excess above `0.5°C`.
- Motor data-quality score is `valid physical sensors / 5 * 100`.
- Motor residual uses the configured transient model `Texpected = Tambient + Rth * Rw * I² * (1 - exp(-elapsed/tau))`; ingest stores expected temperature, residual, EWMA, residual sigma, and positive/negative CUSUM.
- Degree-minutes integrate positive temperature excess above the configured reference with trapezoidal integration, divide degree-seconds by 60, and expose rolling-window and lifetime accumulations.
- Abnormal thermal cycles count a temperature swing meeting the configured minimum amplitude and minimum inter-cycle gap.
- Health score is `100 - Σ(weight(rule) * severity_factor(rule))`, clamped to `[0,100]`. Warning factor is `0.35`; Critical is `1.0`. R2 suppresses the R1 penalty. Bands are Healthy `>=85`, Good `>=70`, Degraded `>=50`, Poor `>=25`, otherwise Critical.
- Configured motor protective thresholds include casing temperature `85°C` for three consecutive samples and current at `1.5x` rated current for two consecutive samples.
- R1 absolute thresholds are 40°C warning / 45°C critical and baseline deltas are +8°C / +12°C. R2–R7 thresholds are loaded from `backend/app/modules/motor/motor_config.yaml`.

## Findings and recommended actions

### P0 — Motor protective trip remains unvalidated for real equipment

The ingest path now persists independent casing/current consecutive counters, latches trips in `MotorRuntimeState`, records `MotorProtectiveTrip` history, and rejects reset until safe readings have continued for the configured 30 seconds. Regression tests cover consecutive current trips, persisted latch/history, early-reset rejection, and reset after the safe interval.

**Remaining impact:** code-level behavior is verified, but timing, sensor failure modes, and electrical/thermal thresholds have not been validated against real equipment.  
**Action:** perform hardware-in-the-loop and qualified safety review before relying on these demo features for protection.

### P1 — Remaining Motor model/calibration limitations

- R1 is called with `baseline=None`, so its configured baseline-delta thresholds (+8°C / +12°C) are never evaluated.
- The configured cooling-fit minimum R² (`tau_fit_min_r2`) is still not calculated/checked.
- The current feature medians/means are computed from only the current observation, not the configured multi-sample windows.

**Action:** connect source-specific baseline snapshots, enforce cooling-fit quality, and validate feature behavior across restart, stale sensors, and long data gaps.

R4/R6/R7 now have working ingest inputs, but the thermal model and thresholds remain configuration-dependent and have not been calibrated against real motors.

### P1 — State-machine dwell behavior is implemented; validate against hardware

The Motor state machine now applies the configured sensor-error hold/clear times, minimum STARTING duration, stop dwell, and COOLING-to-OFF dwell. Regression tests cover these transitions, and simulations use virtual timestamps so accelerated demos still exercise them.

**Remaining action:** verify state thresholds and dwell intervals with real sensor timing and intermittent-data cases.

### P1 — Connect transformer rule/model runtime or label it accurately

The transformer monitoring endpoints deliberately return `NOT_CONNECTED` for parts of Layer 1/Layer 2/Layer 3 runtime status. The demo endpoint now runs the isolated 25-case replay runner; that does not connect the archived cases to live telemetry. `/anomaly` does call the backend ML service, so this is a partial pipeline rather than a total absence of inference.

**Action:** connect the intended rule/model event producers to persisted telemetry, or keep these features explicitly marked unavailable; do not equate “no active incident” with “all detection engines evaluated successfully.”

### P1 — Do not present mock inference as production model inference

Docker Compose defaults to `ML_MODE=mock`; the mock is a deterministic heuristic, not the trained LSTM. The real model path is documented separately and `auto` may use a labelled fallback when artifacts cannot load.

**Action:** expose/display `ml_mode` and model type in the UI, configure production mode/artifact checks for deployment, and alert when fallback inference is active.

### P1 — Prevent sample/fallback data from masquerading as live values

`SampleDataProvider` initializes `sampleMode` to true. Several pages use static values/trends and use sample data when a live request fails or returns no data. Examples include thermal trend/ONI, device calibration/node status, simulation CSV/report content, and portions of live monitoring. The Thermal & Climate page also displays fixed ONI text (`+1.4°C`, “El Niño Active”) independent of the fetched ONI value.

**Action:** default to an explicit Live or Sample mode with a persistent source badge on every page; show missing/error states instead of silently substituting sample values in Live mode; label synthetic charts as simulated.

### P1 — Fix authenticated report downloads and surfaced failures

The report UI opens protected PDF URLs with `window.open`; that request does not attach the bearer token used by `api.js`. With `AUTH_REQUIRED=true`, downloads can fail with 401. Alert acknowledgement catches errors and updates local state anyway, and CSV upload paths also suppress some errors.

**Action:** implement authenticated blob downloads, keep the UI state unchanged on failed acknowledgements, and display API errors consistently.

### P2 — Motor health history ordering (resolved)

`/motor/health` now selects the newest 100 records and reverses the result for chronological charting. A regression test verifies the 100-record boundary and ordering.

### P2 — Return a critical status for the all-critical health case

`calculate_health` returns score `0` and band `Critical` when every rule is Critical, but its special-case response still sets `status` to `"OK"`. The monitor displays score, band, and highest severity, but consumers that key off `status` alone can misclassify the result.

**Action:** use a status consistent with the returned score/band and add a focused regression assertion.

### P2 — Correct motor overview device count and response consistency

`/motor/overview` calculates `devices_count` from distinct motor IDs in `MotorRun`, not from the device registry. `/motor/devices` has different response keys depending on whether registered devices exist (fallback objects omit `active`).

**Action:** count registered `MotorDevice` rows and normalize the device response schema.

### P2 — Make the remaining frontend use live contracts consistently

- The motor page is fixed to `motor-A`; the UI does not offer a motor/device selector or general source selector.
- The shared `DevicesSensors` page still contains sample hardware/node/calibration state and is not a full device-registry view.
- The live-monitoring tick updates local sample state rather than consistently ingesting telemetry.
- `getTelemetryHistory` accepts a `range` argument but does not use it to create backend time filters.
- The alerts page does not load the reports collection and its live CSV export is assembled from sample context rather than backend report data.
- Several pages catch errors and continue with fallback UI, so a successful-looking page can contain stale or synthetic values.

**Action:** map each screen to an endpoint contract, render request/error/empty states, and add frontend API/page tests.

### P2 — Tighten deployment defaults and maintenance quality

- `AUTH_REQUIRED` defaults to false in application settings and the Compose fallback; enable it for every non-development deployment.
- The backend README’s stated test baseline is stale relative to the current Transformer/Motor suite results.
- Frontend production build emits a JavaScript chunk over 1.3 MB (minified); the bundler warns above 500 kB.
- Backend tests emit Pydantic v2 class-config deprecation warnings and a Starlette/httpx test-client deprecation warning.

**Action:** update test/documentation baselines, add focused frontend tests, code-split the 3D/chart dependencies where appropriate, and plan dependency deprecation updates.

## API contract verification

The backend OpenAPI route inventory was generated from the running FastAPI application object. The active API clients now use the registered `/api/v1/transformer/overview`, `/api/v1/transformer/assets`, and motor simulation/replay paths. Motor simulation start sends a supported uppercase scenario and displays the `SIMULATION` source; stop sends the backend’s `sim_run_id` contract.

Route presence does not prove a live deployment is reachable. Deployment host/port, valid auth token, database migrations, external integrations, and data ingestion still need environment-specific smoke tests.

## Validation performed

- Backend: `python -m pytest tests/transformer tests/motor -q` — **91 passed**, 10 deprecation warnings.
- Frontend (`frontend_12`): `npm run build` — **passed**, with the large-chunk warning noted above.
- Frontend (`frontend_12`): `npm test` — **5 passed**.
- Frontend (`frontend_12`): `npm run lint` — **completed with warnings**; no lint errors. Warnings include unused imports, hook dependencies, and effect state updates in existing pages.
- Backend route inventory: OpenAPI enumeration confirmed the expected transformer, motor, report, simulation, telemetry, auth, dashboard, environment and anomaly route paths.
- No browser/visual smoke test, live API server test, real sensor test, or production deployment test was performed.
