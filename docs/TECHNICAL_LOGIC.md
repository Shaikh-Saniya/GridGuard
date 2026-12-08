# GridGuard AI — Technical Logic

## 1. Stack

| Component | Technology | Version constraint | Source |
| --- | --- | --- | --- |
| HTTP framework | FastAPI | `>=0.110.0` | `backend/requirements.txt:1` |
| ASGI server | uvicorn | `>=0.28.0` | `backend/requirements.txt:2` |
| ORM | SQLAlchemy | `>=2.0.28` | `backend/requirements.txt:3` |
| Migrations | Alembic | `>=1.13.1` | `backend/requirements.txt:4` |
| Validation | Pydantic | `>=2.6.4` | `backend/requirements.txt:5` |
| Local database | SQLite, default `sqlite:///./gridguard.db` | driver built into Python | `backend/app/core/config.py:21` |
| Deployed database | TimescaleDB on PostgreSQL 15 (`timescale/timescaledb:latest-pg15`), host port 5435 | image tag `latest-pg15` | `docker-compose.yml:2-12` |
| Postgres driver | `psycopg[binary]` | unpinned | `backend/requirements.txt:13` |
| Frozen Layer 2 runtime | PyTorch (CPU) | `>=2.4` | `backend/requirements.txt:20` |
| Backend anomaly path | TensorFlow CPU | `>=2.16,<2.19` | `backend/requirements.txt:19` |
| Frontend framework | React | `^19.2.8` | `frontend/package.json:15` |
| Frontend build | Vite | `^8.3.0` | `frontend/package.json:27` |
| Styling | Tailwind CSS + Vite plugin | `^4.3.3` | `frontend/package.json:13`, `frontend/package.json:19` |
| Charts | Recharts | `^3.10.1` | `frontend/package.json:18` |
| 3D view | Three.js | `^0.187.0` | `frontend/package.json:20` |
| IoT firmware | **firmware not found in repo** | not determined from source | searched `iot/`, `*.ino`, `*.cpp`, `*.h` outside `.venv`; only `docs/hardware/README.md` and `frontend/src/pages/DevicesSensors.jsx:60-90` name the node and sensors |

## 2. Three Detection Layers

**Layer 1 — Rules.** Deterministic threshold evaluation on raw readings, with no learned parameters. For transformers the standalone engine is `layer1_safety/` (own FastAPI app at `layer1_safety/api/app.py:90-100`), bridged into the backend by `evaluate_layer1` (`backend/app/modules/transformer/layer1_adapter.py:39`); for motors the rules are `backend/app/modules/motor/rules/r1_high_ambient.py:5` through `r7_cumulative_stress.py:5`. Each rule evaluates one reading against configured activation and recovery bounds, e.g. `L1_ATI_HIGH` at 42 °C / 39 °C (`layer1_safety/config/rules.json:11-12`), and emits a per-rule evaluation with `status`, `level`, `value`, `threshold`, and `reason` (`backend/app/modules/motor/rules/types.py:4-14`). Confirmation requires 3 consecutive activation readings and closure 2 consecutive recovery readings (`layer1_safety/config/settings.json:7-8`); an alert whose data gap reaches 21,600 s closes as `stale_timeout`, and 4 missing readings mark it `STALE` (`settings.json:11-12`; `layer1_safety/engine/stale_manager.py:39-57`). The OTI rule is the only tiered rule: `WARNING` activates at 45 °C, `CRITICAL` at 50 °C, downgrade at 47 °C, and close at 42 °C (`layer1_safety/config/rules.json:26-39`). Severity transitions are append-only and each entry into `CRITICAL` increments a critical-episode count (`layer1_safety/models/alert.py:67-86`).

**Layer 2 — LSTM-VAE.** Reconstruction-error detection on 96-step windows of five scaled features in `ml/conditional_lstm_vae/`. The frozen runtime `Layer2Runtime` loads the checkpoint, scaler, threshold and event policy (`ml/conditional_lstm_vae/gridguard_lstm_vae/layer2_runtime.py:135-255`), buffers 96 consecutive readings per device, and emits one output per window with `overall_score`, `feature_errors`, `threshold`, `anomaly_status`, and `inference_status` (`layer2_runtime.py:70-132`). Before 96 valid readings accumulate it returns `WARMING_UP` with no score (`layer2_runtime.py:383-391`). It never calls Layer 1 or Layer 3 (`layer2_runtime.py:9-12`).

**Layer 3 — Incident Engine.** `backend/app/modules/incidents/engine.py:87` combines Layer 1 alerts and Layer 2 events into unified incidents. It deduplicates source snapshots by fingerprint, links each source to an incident, derives unified status and severity, and appends status and severity transitions to history tables (`engine.py:96-180`, `engine.py:537-594`). State-only snapshots are persisted but do not open incidents (`engine.py:114-132`). Data quality (`NORMAL/STALE/UNRELIABLE/UNAVAILABLE`) is tracked separately from the incident lifecycle (`backend/app/modules/incidents/constants.py:43-57`), and association requires same device, same demo run, overlapping intervals, and an explicit rule (`constants.py:74-84`). The module has no router; it is called from telemetry and replay services (`backend/app/api/v1/router.py:27-48`).

## 3. Motor Rules (R1–R7)

| Rule | Condition | Warning | Critical | Source |
| --- | --- | --- | --- | --- |
| R1 high ambient | `t_amb` vs absolute bound or delta over baseline mean | `t_amb >= 40 °C` or `delta >= 8 °C` | `t_amb >= 45 °C` or `delta >= 12 °C` | `backend/app/modules/motor/rules/r1_high_ambient.py:14-24`; `backend/app/modules/motor/motor_config.yaml:89-93` |
| R2 high load + high ambient | `t_amb` and `current/rated` both required | `t_amb >= 38 °C` and `I >= 0.90 × rated` | `t_amb >= 42 °C` and `I >= 1.00 × rated` | `r2_high_load_high_ambient.py:10-18`; `motor_config.yaml:94-98` |
| R3 rise rate | OLS slope of casing temperature | `>= 2.0 °C/min` | `>= 5.0 °C/min` | `r3_rise_rate.py:10-15`; `motor_config.yaml:99-101` |
| R4 excess temp, normal load | `abs(residual_K)` under normal load and ambient | `>= 5 K` | `>= 8 K` | `r4_excess_temp_normal_load.py:10-16`; `motor_config.yaml:102-106` |
| R5 slow cooling | cooling `tau / baseline_tau`, only in `COOLING` | `>= 1.5` | `>= 2.0` | `r5_slow_cooling.py:8-18`; `motor_config.yaml:107-109` |
| R6 abnormal cycles | completed abnormal thermal cycles | `>= 100` | `>= 200` | `r6_abnormal_cycles.py:10-15`; `motor_config.yaml:110-112` |
| R7 cumulative stress | degree-minutes above 55 °C in 3600 s | `>= 1000` | `>= 2000` | `r7_cumulative_stress.py:10-15`; `motor_config.yaml:113-115` |

Rules are re-evaluated on every reading with no per-rule hysteresis or counter; dwell is enforced by the motor state machine (`backend/app/modules/motor/state_machine.py:59-91`) and protective trips count consecutive samples (casing 3 × 85 °C, current 2 × 1.5 × rated, latched until 30 s below both) (`backend/app/modules/motor/protective.py:28-39`; `motor_config.yaml:142-152`). Health deductions use weights `R1=5, R2=18, R3=17, R4=20, R5=12, R6=10, R7=18` (sum 100) times severity factors `Normal=0.0, Warning=0.35, Critical=1.0`, clamped to `[0,100]` (`motor_config.yaml:121-132`; `backend/app/modules/motor/health.py:24-53`), and a Warning/Critical R2 sets R1's effective weight to zero (`backend/app/modules/motor/rules/overlap.py:1-4`). The keys `rules.persistence_warn_n`, `rules.persistence_crit_n`, and `rules.clear_n` (`motor_config.yaml:86-88`) are defined but read by no code — verified by searching all backend Python files for those names.

## 4. IoT Sensor to Motor Ingestion

Sensor-to-signal mapping is DHT22 for ambient temperature and humidity, DS18B20 for motor casing temperature, INA219 for current/voltage/power, and SW-420 for vibration (`frontend/src/pages/DevicesSensors.jsx:60-90`; `docs/project/project-documentation.md:34`, `:114-118`). The firmware path `iot/esp32_motor_monitor/src/main.cpp` and header `iot/esp32_motor_monitor/include/config.example.h` are **firmware not found in repo**: the search covered the `iot/` directory (absent), all `*.ino`, `*.cpp`, and `*.h` files outside `.venv`, and the firmware references under `docs/hardware/` and `frontend/src/`. The ESP32 posting interval is therefore **not determined from source**; the backend's expected sampling periods are DHT22 2 s, DS18B20 2 s, INA219 1 s, SW-420 1 s (`backend/app/modules/motor/motor_config.yaml:8-12`). `POST /api/v1/motor/ingest` (`backend/app/modules/motor/routes/ingest.py:12-17`) resolves to `MotorService.process_ingest` (`backend/app/modules/motor/service.py:50`), which validates each sensor with `check_reading` (`backend/app/modules/motor/validity.py:22-72`), runs state, features, R1–R7, protective logic and health, commits readings/features/rule events/health history, then calls alerting (`service.py:154-165`, `:335-411`, `:425-512`, `:514-527`), and the route broadcasts the response on WebSocket channel `motor:{motor_id}:source:{source}` (`ingest.py:14-16`; `backend/app/modules/motor/ws.py:18-29`). Readings outside configured ranges, NaN/infinite, flatline, excessive per-second delta, or timeout are marked invalid and excluded from rule features (`validity.py:46-72`, `:89-109`; `service.py:119-120`, `:179-193`).

`ESP32 → HTTP → ingest route → validity → MotorService → rules → DB → WS → UI`

## 5. Layer 2 Details

Features, in order: `ATI, OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG` (`ml/conditional_lstm_vae/gridguard_lstm_vae/config.py:93-99`). Window length 96 at 15-minute intervals (24 h); training stride 4, inference stride 1 (`config.py:102-114`); 95 or fewer valid readings return `WARMING_UP` (`layer2_runtime.py:383-391`). A timestamp gap other than exactly 15 minutes clears the buffer and resets the event tracker (`layer2_runtime.py:370-376`). Score = `mean((window_scaled - reconstructed) ** 2)` over all 96 × 5 scaled cells (`layer2_runtime.py:398-408`); the declared formula is "mean squared reconstruction error over 96 time steps and 5 features (scaled units squared)" (`ml/conditional_lstm_vae/artifacts/evaluation/selected_threshold.json:37`). Per-feature errors are the column means of the same squared-error matrix (`layer2_runtime.py:405-408`); division by validation per-feature MSE is **not** applied in the frozen score version A (`layer2_runtime.py:51-55`), while opt-in normalized versions B/C require explicitly supplied feature scales (`layer2_runtime.py:416-435`). Threshold `1.2131887987199024`, method `percentile_97_5`, status `provisional` (`selected_threshold.json:2-5`); exit threshold `0.970551038975922` = `0.8 × T` (`:18-19`). Event logic: `N_ENTER = 9` consecutive `score > T` confirm an event, and `N_EXIT = 3` consecutive `score < T_exit` close it; gaps and invalid scores reset counters (`ml/conditional_lstm_vae/gridguard_lstm_vae/events.py:119-196`; `config.py:158-160`). Standardization is `(x - mean) / scale` with per-feature mean and scale fitted on the 10,298 training rows only (`ml/conditional_lstm_vae/artifacts/models/model_metadata.json:69-92`); training uses β = 0.001 on the KL term and `L = MSE + β·KL` (`model_metadata.json:15`; `ml/conditional_lstm_vae/gridguard_lstm_vae/model.py:79-93`). Selected configuration C uses hidden size 96, latent dimension 16, best epoch 41, seed 42 (`model_metadata.json:8-24`); checkpoint SHA-256 `fdc80189...` is checked at load (`layer2_runtime.py:180-191`). Inference calls `model(..., sample=False)`, using latent mean `mu`, not sampled `z` (`layer2_runtime.py:398-400`; `ml/conditional_lstm_vae/gridguard_lstm_vae/model.py:71-76`).

## 6. Layer 3 Combination

Layer 3 severity precedence in code is Layer 1 authority over Layer 2: when open Layer 1 sources exist, severity is the maximum Layer 1 severity (`WARNING < CRITICAL`) and origin is `LAYER1_AUTHORITY`; a Layer-2-only incident receives `WARNING` with `LAYER3_DEFAULT` (`backend/app/modules/incidents/engine.py:42`, `:454-469`). A protective trip is enforced outside Layer 3: `calculate_health(..., protective_trip=True)` returns score 0, band `Critical`, status `PROTECTIVE_TRIP` (`backend/app/modules/motor/health.py:14-22`). The literal four-level ladder `TRIP > ALARM > WARNING > NORMAL` is **not implemented as a single comparator**; inspected `engine.py:42-44`, `:454-484`, `health.py:13-22`, and `backend/app/modules/motor/alerting.py:16-55`, which yield `ACTIVE/STALE/RECOVERING/CLOSED`, `WARNING/CRITICAL`, and motor alert kinds `RULE_WARNING/RULE_CRITICAL`. Scores are never summed; each source snapshot is stored with its own fingerprint and linked to the incident (`engine.py:96-135`; `backend/app/modules/incidents/constants.py:71-84`).

| Source event type | Incident effect | Source |
| --- | --- | --- |
| L1 alert `ACTIVE` | open or update incident, status `ACTIVE`, severity from L1 | `engine.py:446-471` |
| L1 alert `STALE` | update incident to `STALE`, data quality `STALE` | `engine.py:447-473`, `:486-490` |
| L1 alert `CLOSED` | close incident when no open sources remain | `engine.py:470-484` |
| L2 `CONFIRMED`/`ACTIVE` | open or update incident, status `ACTIVE`, severity `WARNING` if no L1 | `engine.py:439-444`, `:461-482` |
| L2 `RECOVERING` | update incident to `RECOVERING` | `engine.py:474-482` |
| State-only snapshot (no source event id) | no incident; data quality set to `STALE`, `UNRELIABLE`, or `UNAVAILABLE` | `engine.py:114-132`, `:371-404` |

## 7. Replay System

**7.1 What replay does.** The engine in `backend/app/modules/replay/` reads an authorized CSV segment for a case, then feeds each row in order through `evaluate_layer1`, `evaluate_frozen_layer2`, and `Layer3DecisionEngine` (`backend/app/modules/replay/worker.py:222-312`). Case inventory is `baseline_precheck/phase6_25_case_demo.json` (25 entries; `backend/app/modules/replay/cases.py:11-12`, `:55-63`): `CASE-01` … `CASE-25`, grouped as normal `01-05`, safety `06-10`, ai `11-15`, management `16-20`, data_quality `21-25`. Each row produces a `REPLAY_TICK` event carrying the three layers' payloads (`worker.py:115-163`, `:310-324`).

**7.2 Speed and state.** `_playback_delay` returns `(source_interval / 900) × 1.0 / multiplier`, with multipliers `0.5x:0.5`, `1x:1`, `2x:2`, `5x:5`, and `fast:0` (no sleep); the interval defaults to 900 s and is replaced by the source timestamp delta when positive (`worker.py:22-29`, `:75-102`). Runs persist in `replay_runs` with `run_id`, `current_index`, `status`, `speed`, `last_seq`, and `attempt` (`backend/app/modules/replay/models.py:13-44`); events persist in `replay_events` with a per-run unique `seq` (`models.py:46-63`). A separate 5-second heartbeat thread updates `last_heartbeat_at` without waiting on reading delay (`worker.py:401-415`); a missing worker or heartbeat older than 180 s sets `FAILED(worker_lost)` (`backend/app/modules/replay/router.py:34`, `:60-87`). The event read endpoint is `GET /api/v1/replay/{run_id}/events?after_seq=N` (`router.py:30`, `:365-378`; `/api/v1` prefix at `backend/app/main.py:41`) — note the path places `run_id` before `/events`.

## 8. What is different from common approaches

- Layers are independent and are combined only at the incident stage; no scores are fused and each source keeps its own fingerprint and link (`backend/app/modules/incidents/engine.py:96-135`).
- Threshold selection constrains both exceedance rate (closest to the neutral 2.5 % target) and activity (at least one confirmed event and one segment); no literal "duty-cycle cap" constant was found in the inspected `thresholds.py:169-226` and `selected_threshold.json:8-11`.
- Inference uses latent mean `mu` rather than sampled `z`, so scores are deterministic (`ml/conditional_lstm_vae/gridguard_lstm_vae/model.py:71-76`).
- Replay drives the same `evaluate_layer1`, `evaluate_frozen_layer2`, and `Layer3DecisionEngine` calls as live telemetry (`backend/app/modules/replay/worker.py:222-312`; `backend/app/modules/telemetry/service.py:70-78`, `:127-134`, `:190-210`).

## 9. Data Flow

```
                         ESP32
                           |
                           v
               POST /api/v1/motor/ingest
                           |
                           v
                      validity.py
                           |
                           v
            MotorService.process_ingest
               |                     |
               v                     v
         R1-R7 + health        state/features
               |                     |
               +----------+----------+
                          v
                       alerts
                          |
                          v
                          DB ---> /ws/motor ---> UI
                          ^
                          |
     CSV replay ---> worker ---> L1 + L2 + L3
                          |
     CSV/telemetry ---> L1 + L2 ---> L3 ---> DB ---> API ---> UI
```

## 10. Configuration

`backend/app/core/config.py:14-58` holds runtime settings (environment, database URL, JWT, `AUTH_REQUIRED`, `ML_MODE`, artifact/report directories, CORS); `.env.example:1-50` documents the deployable values; `docker-compose.yml:1-60` defines TimescaleDB, backend and frontend services; `backend/alembic/versions/` contains the nine schema revisions (from `faea4dc1dd55` to `e6f7a8b9c0d1`). `layer1_safety/config/rules.json:1-102` holds six rule definitions and `layer1_safety/config/settings.json:1-37` holds timing, timezone, retry, and stale settings. `backend/app/modules/motor/motor_config.yaml:1-184` holds sensor ranges, state dwell times, R1–R7 thresholds, health weights, protective trips and alerting; it is validated at load by `backend/app/modules/motor/config.py:49-93`. `ml/conditional_lstm_vae/gridguard_lstm_vae/config.py:93-170` holds feature order, window, strides, beta, seeds, and event-policy defaults; `ml/conditional_lstm_vae/artifacts/models/model_metadata.json:1-24` records the selected configuration; `ml/conditional_lstm_vae/artifacts/evaluation/selected_threshold.json:1-50` records the frozen threshold and event policy; `configs/phase3_thresholds.yaml:1-9` duplicates those values. `frontend/package.json:1-29` holds frontend dependency versions. Keys defined but never read: `motor_config.yaml:86-88` (`persistence_warn_n`, `persistence_crit_n`, `clear_n`); the search covered all backend Python modules and YAML files.
