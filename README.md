# GridGuard AI

**Intelligent monitoring, anomaly detection, condition assessment, and predictive maintenance for power transformers and electric motors.**

GridGuard AI is an academic engineering demonstration of a three-layer detection and decision architecture for electrical asset condition monitoring. The system processes live sensor telemetry, simulated scenarios, and historical replay data through independent rule-based and AI-driven pipelines, producing health scores, risk classifications, and maintenance recommendations for both transformers and motors.

---

## Table of Contents

- [Features](#features)
- [System Architecture](#system-architecture)
- [Transformer Monitoring](#transformer-monitoring)
- [Motor Monitoring](#motor-monitoring)
- [Dashboard Screenshots](#dashboard-screenshots)
- [Technology Stack](#technology-stack)
- [Installation and Setup](#installation-and-setup)
- [Usage](#usage)
- [Project Structure](#project-structure)
- [Scope and Limitations](#scope-and-limitations)

---

## Features

### Transformer Condition Monitoring
- **Layer 1 – Rule-Based Detection**: Six configurable rules (ambient temperature, oil temperature with critical tier, oil-to-ambient difference, aggregated current, aggregated voltage low/high) with hysteresis and persistence logic.
- **Layer 2 – AI Anomaly Detection**: Frozen 5-feature LSTM-VAE autoencoder (96-step window, 15-minute intervals) processing temperature deviation, oil temperature, temperature difference, current, and voltage. Reconstruction error compared against a frozen threshold.
- **Layer 3 – Incident Intelligence**: Alert deduplication, lifecycle management (confirmed, escalated, downgraded, closed), and correlation with thermal stress indices.
- **Thermal Stress Analysis**: System Thermal Stress Index combining temperature rise and ambient temperature.
- **Environmental Context**: NOAA ONI / El Niño dataset integration for regional climate awareness.

### Motor Condition Monitoring
- **Seven Rules (R1–R7)**: Ambient temperature, high load + ambient, temperature rise rate, excess thermal residual, slow cooling, abnormal thermal cycles, cumulative thermal stress (degree-minutes).
- **State Machine**: OFF, STARTING, RUNNING, COOLING, SENSOR_ERROR with watchdog and recovery logic.
- **Layer 1 – Detection**: Rule evaluation with sensor validity checks, data quality scoring, and persistence requirements.
- **Layer 2 – Severity Assessment**: Health score (0–100) with rule weights and severity multipliers; critical-rule caps; R2-suppresses-R1 overlap logic.
- **Layer 3 – Decision & Protection**: Operating status (NORMAL, ANOMALY, CRITICAL, TRIPPED), protective trip latching (casing temperature ≥ 85°C, current ≥ 150% rated), and debounced status transitions.
- **Physics-Based Features**: Thermal model (expected transient temperature, residual, EWMA, CUSUM), cooling time-constant estimation, degree-minute integration, abnormal cycle counting.

### Common Capabilities
- **Live Sensor Telemetry**: ESP32 ingestion via REST (`/api/v1/motor/ingest`) and WebSocket (`/ws/motor`, `/ws/transformer`).
- **Simulation & Scenario Testing**: Single-point injection, 96-step sequence generation (verified normal, thermal stress, electrical anomaly, combined stress), CSV upload evaluation.
- **Replay Engine**: 25 predefined cases (normal, safety, AI anomaly, incident management, data quality) with variable speed, pause/step/stop, and live WebSocket broadcasting.
- **Dashboard Visualizations**: Real-time charts, 3D asset views, health trends, reconstruction error vs. threshold, alert timelines, maintenance recommendations.
- **Report Generation**: Automated daily, weekly, monthly PDF/CSV reports.
- **Data Quality**: Sensor validity, flatline detection, spike detection, jump confirmation (DS18B20).

---

## System Architecture

```mermaid
flowchart TB
    subgraph Sources
        ESP32[ESP32 Sensors\nLive Telemetry]
        SIM[Simulation Engine\nScenarios & CSV]
        REPLAY[Replay Engine\n25 Predefined Cases]
    end

    subgraph Backend["FastAPI Backend (Port 8000)"]
        API[REST API\n/api/v1]
        WS_T[Transformer WS\n/ws/transformer]
        WS_M[Motor WS\n/ws/motor]
        WS_R[Replay WS\n/ws/replay]

        subgraph TX_Pipeline["Transformer Pipeline"]
            TX_L1[Layer 1: Rule Engine\n6 Rules + Hysteresis]
            TX_L2[Layer 2: LSTM-VAE\n5 Features, 96-Step Window]
            TX_L3[Layer 3: Incident Intelligence\nAlerts, Correlation, Lifecycle]
        end

        subgraph MOT_Pipeline["Motor Pipeline"]
            MOT_SM[State Machine\nOFF/STARTING/RUNNING/COOLING]
            MOT_L1[Layer 1: Rule Evaluation\nR1–R7 + Validity]
            MOT_L2[Layer 2: Severity & Health\nWeights, Multipliers, Caps]
            MOT_L3[Layer 3: Status & Protection\nDebounce, Trip Latching]
        end
    end

    DB[(PostgreSQL /\nTimescaleDB)]

    subgraph Frontend["React + Vite (Port 3000)"]
        DASH[Dashboard\nHealth, Trends, Alerts]
        TX_PAGES[Transformer Pages\nLive, Thermal, AI, Predictive, Sim, Replay]
        MOT_PAGES[Motor Pages\nMonitor, Health, Alerts, Sim, Replay, Rules]
        VIZ[Visualizations\n3D, Charts, Gauges]
    end

    ESP32 --> API
    SIM --> API
    REPLAY --> API
    API --> TX_L1
    API --> MOT_SM
    TX_L1 --> TX_L2
    TX_L2 --> TX_L3
    MOT_SM --> MOT_L1
    MOT_L1 --> MOT_L2
    MOT_L2 --> MOT_L3
    TX_L3 --> DB
    MOT_L3 --> DB
    DB --> API
    TX_L3 --> WS_T
    MOT_L3 --> WS_M
    REPLAY --> WS_R
    WS_T --> DASH
    WS_M --> DASH
    WS_R --> DASH
    API --> DASH
    API --> TX_PAGES
    API --> MOT_PAGES
    API --> VIZ
```

**Data Flow Summary**

1. **Ingestion**: Sensors, simulator, or replay worker POST readings to `/api/v1/telemetry` (transformer) or `/api/v1/motor/ingest` (motor).
2. **Processing**: Each pipeline runs its three layers independently. Transformer uses the standalone `layer1_safety` engine; motor uses integrated rule evaluation with physics-based features.
3. **Persistence**: Readings, features, rule events, health history, alerts, and protective trips written to PostgreSQL/TimescaleDB.
4. **Broadcast**: WebSocket servers push live updates to frontend subscribers.
5. **Presentation**: React dashboard consumes REST for historical queries and WebSocket for real-time updates.

---

## Transformer Monitoring

### Monitoring Objectives
Detect abnormal thermal and electrical operating conditions in power transformers through a combination of engineering thresholds and learned normal-behavior modeling.

### Input Sensor Parameters
| Parameter | Source | Description |
|-----------|--------|-------------|
| ATI | Sensor / Derived | Ambient temperature (°C) |
| OTI | Sensor | Top-oil temperature (°C) |
| OTI_ATI_DIFF | Derived | OTI − ATI temperature difference (°C) |
| CURRENT_AGG | Sensor | Aggregated load current (A) |
| VOLTAGE_AGG | Sensor | Aggregated line voltage (V) |

Humidity and vibration are ingested and displayed but **excluded** from the Layer 2 model input vector.

### Layer 1: Rule-Based Detection (Standalone `layer1_safety` Engine)
Six rules with upper/lower thresholds, hysteresis bands, activation/recovery counts, and provisional demonstration thresholds:

| Rule ID | Parameter | Type | Activation | Recovery | Persistence |
|---------|-----------|------|------------|----------|-------------|
| L1_ATI_HIGH | ATI | Upper | ≥ 42.0 °C | ≤ 39.0 °C | 3 / 2 |
| L1_OTI_WARNING | OTI | Upper + Critical Tier | WARNING ≥ 45.0 °C, CRITICAL ≥ 50.0 °C | ≤ 42.0 °C (close), ≤ 47.0 °C (downgrade) | 3 / 2 |
| L1_DIFF_HIGH | OTI_ATI_DIFF | Upper | ≥ 8.0 °C | ≤ 6.0 °C | 3 / 2 |
| L1_CURRENT_HIGH | CURRENT_AGG | Upper | ≥ 150.0 A | ≤ 135.0 A | 3 / 2 |
| L1_VOLTAGE_LOW | VOLTAGE_AGG | Lower | ≤ 220.0 V | ≥ 223.0 V | 3 / 2 |
| L1_VOLTAGE_HIGH | VOLTAGE_AGG | Upper | ≥ 260.0 V | ≤ 257.0 V | 3 / 2 |

All thresholds are **provisional demonstration thresholds**, not certified protection limits.

### Layer 2: AI Anomaly Detection
- **Model**: Frozen 5-feature LSTM-VAE autoencoder (`phase2_selected` checkpoint).
- **Input Window**: 96 consecutive observations at 15-minute intervals (24 hours).
- **Features**: `[ATI, OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG]` — exactly as stored in the frozen artifact metadata.
- **Preprocessing**: Frozen scaler (mean/scale) applied identically at inference.
- **Output**: Per-feature and overall Mean Squared Error (MSE) reconstruction score.
- **Threshold**: Frozen at `0.243166` (overall MSE). Anomaly status transitions: `normal` → `exceedance_pending_confirmation` → `event_active` with confirmation logic.
- **Runtime**: Stateful `Layer2Runtime` buffers per device; cold-start bootstrap uses the approved normal baseline (CASE-01 last 95 readings) until 96 local readings accumulate.

### Layer 3: Decision and Alert Generation
- Combines Layer 1 rule alerts and Layer 2 anomaly status.
- Deduplicates alerts; manages lifecycle (confirmed, escalated, downgraded, closed).
- Computes health score from anomaly ratio: `health = 100 × (1 − min(1, score/threshold))`.
- Risk categories: `LOW` (ratio < 1.0), `MEDIUM` (1.0–1.5), `HIGH` (1.5–3.0), `CRITICAL` (≥ 3.0).
- Thermal Stress Index (see formula below) included in dashboard context.

### Thermal Stress Index Formula
```
Temperature Rise = OTI − ATI
Rise Component   = max(0, Temperature Rise) / 45.0
Ambient Component = max(0, ATI) / 40.0
Stress Index     = clamp(0.65 × Rise Component + 0.35 × Ambient Component, 0.0, 1.0)
```
Levels: **Low** (< 0.34), **Moderate** (0.34–0.66), **High** (≥ 0.67).

---

## Motor Monitoring

### Monitoring Objectives
Provide continuous condition assessment for low-voltage electric motors, combining thermal, electrical, and mechanical sensor inputs into a unified health score with protective trip capability.

### Sensor Inputs (ESP32)
| Channel | Sensor | Parameter | Unit |
|---------|--------|-----------|------|
| DHT22 | Temperature/Humidity | `t_amb`, `humidity` | °C, % |
| DS18B20 | Motor Surface | `t_motor` | °C |
| INA219 | Current/Voltage/Power | `current_mA`, `voltage_V`, `power_W` | mA, V, W |
| SW-420 | Vibration | `vibration_count` | counts/min |

**GPIO Mapping** (from `firmware/esp32_timing.h` and config): DHT22→27, DS18B20→4, INA219 SDA/SCL→21/22, SW-420→26, LEDs→25/33.

### Rules R1–R7 (Descriptions Only)

| Rule | Name | Trigger Summary |
|------|------|-----------------|
| R1 | Ambient Temperature | `t_amb` exceeds absolute or baseline-relative thresholds. |
| R2 | High Load + Ambient | Load fraction ≥ 90%/100% of rated with ambient ≥ 38°C/42°C. |
| R3 | Temperature Rise Rate | Short-window (60 s) motor temperature rise rate (°C/min). |
| R4 | Excess Thermal Residual | Residual (measured − expected) under normal load/ambient conditions. |
| R5 | Slow Cooling | Cooling time-constant ratio (τ/τ_baseline) during cooling episodes. |
| R6 | Abnormal Thermal Cycles | Count of residual excursions (low→high dwell) in rolling window. |
| R7 | Cumulative Thermal Stress | Degree-minutes above reference (55°C) over 60-minute window. |

Thresholds are defined in `backend/app/modules/motor/motor_config.yaml`.

### Layer 1: Detection and Rule Evaluation
- **Sensor Validity**: Range checks, flatline detection (5 samples @ 1s / 3 samples @ 2s), spike limits (Δ/s), DS18B20 forbidden values (−127°C), jump confirmation (20°C absolute, 10°C/min rate, 2°C confirmation tolerance).
- **Data Quality Score**: Composite metric from channel validity.
- **State Machine**: Evaluates current against fractions of rated (START 5%, RUNNING 20%, STOP 10%, OFF 2%) with dwell times and watchdog (20 s starting timeout).
- **Rule Persistence**: Warning requires 2 consecutive, Critical requires 3 consecutive, Clear requires 5 consecutive (configurable).

### Layer 2: Severity Assessment and Health Scoring
- **Rule Weights** (sum = 100): R1=5, R2=18, R3=17, R4=20, R5=12, R6=10, R7=18.
- **Severity Multipliers**: Normal=0.0, Warning=0.35, Critical=1.0.
- **Deduction per Rule**: `weight × multiplier`.
- **R2-Suppresses-R1**: If R2 severity ≥ R1 severity and R2 ∈ {WARNING, CRITICAL}, R1 deduction forced to 0.
- **Health Score**: `max(0, 100 − Σ deductions)`, then **critical-rule caps**: 1 Critical → ≤ 45, 2 → ≤ 25, ≥ 3 → ≤ 20. Floor at 20 unless protective trip active.
- **Health Bands**: Healthy [85,100], Good [70,85], Degraded [50,70], Poor [25,50], Critical [0,25].
- **Provisional Flag**: Set if any rule is `NOT_EVALUATED` or monitoring sensors unavailable.

### Layer 3: Operating Status, Risk Classification, Protective Trips
- **Status Logic** (debounced, 2-reading down-count):
  - `TRIPPED` if protective latch active.
  - `CRITICAL` if any rule CRITICAL or thermal/current trip.
  - `ANOMALY` if any rule WARNING.
  - `MONITORING_UNAVAILABLE` if core sensors invalid.
  - `NORMAL` otherwise.
- **Protective Trips** (latched until manual reset + 30 s safe readings):
  - **Casing Temperature**: ≥ 85°C for 3 consecutive readings.
  - **Overcurrent**: ≥ 150% rated for 2 consecutive readings.
  - **Voltage**: Warn ±10%, Critical ±15% of 230 V nominal (alarm only).
- **Health Output**: Score, band, status, breakdown per rule (weight, level, severity, deduction), total deduction, critical count, highest active severity.

### Key Implemented Formulas

**Expected Transient Temperature** (first-order thermal model):
```
T_expected(t) = T_amb + R_th × R_w × I² × (1 − e^(−t/τ))
```
where `R_th = 0.35 K/W`, `R_w = 0.05 Ω`, `τ = 175 s` (configurable), `I` in Amperes.

**Residual**: `residual_K = T_motor − T_expected`

**EWMA Residual**: `ewma_t = λ × residual_t + (1−λ) × ewma_{t−1}` with `λ = 0.10`.

**CUSUM**: Positive/negative cumulative sums with `k = 0.5 × σ` (rolling σ over 30 samples).

**Cooling Time Constant τ** (exponential fit during cooling):
```
τ = −1 / slope( ln(max(0.5, T_motor − T_amb)) vs. time )
```
Requires ≥ 8 points with `T_motor − T_amb > 0.5°C` and R² ≥ 0.80.

**Degree-Minutes** (windowed and lifetime):
```
DM = Σ max(0, (T_start + T_end)/2 − T_ref) × Δt_min
```
with `T_ref = 55°C`, window = 60 min, minimum coverage 50%.

**Abnormal Cycle Detection**: Swing ≥ 20°C, minimum gap 60 s, phase-tracked (seek peak → seek rebound).

---

## Dashboard Screenshots

Screenshots are located in `docs/screenshots/`. Filenames and captions reflect the actual UI pages.

### Transformer Pages
| Page | Screenshot | Description |
|------|------------|-------------|
| Transformer Dashboard | ![Transformer Dashboard](docs/screenshots/Transformer_dasboard.png) | Fleet-level health, trends, active alerts, key telemetry overview. |
| Thermal & Climate | ![Thermal & Climate](docs/screenshots/Transformer_Thermel&Climate.png) | Thermal stress index, temperature rise, El Niño climate context. |
| Predictive Maintenance | ![Predictive Maintenance](docs/screenshots/Transformer_Predictive_Maintenance_Page.png) | Risk levels, risk scores, recommended actions, inspection timeframes. |
| Replay | ![Transformer Replay](docs/screenshots/Transformer_Replay_Page.png) | Case selection, speed control, live charts for 25 predefined cases. |

### Anomaly Detection
| Page | Screenshot | Description |
|------|------------|-------------|
| Anomaly Triggered | ![Anomaly Triggered](docs/screenshots/Anomaly_Triggered.png) | Reconstruction error results, sensor inputs, threshold status, explanation output. |

### Motor Pages
| Page | Screenshot | Description |
|------|------------|-------------|
| Motor Dashboard | ![Motor Dashboard](docs/screenshots/Motors_Dashboard.png) | Aggregated health, trends, alerts across devices. |
| Motor Rules | ![Motor Rules](docs/screenshots/Motors_Rules.png) | R1–R7 configuration, thresholds, persistence settings. |
| Motor Replay | ![Motor Replay](docs/screenshots/Motors_Replay.png) | Motor-specific replay with isolated baseline snapshots. |

**Additional Documentation & Datasets**: Complete project documents, reports, IEEE papers, and synthetic datasets are available at: [Google Drive – GridGuard AI Project](https://drive.google.com/drive/folders/1GbJe9uJr4AVAFX5W9OTDPHX6K6WNr8aI?usp=sharing)

---

## Technology Stack

| Category | Technologies |
|----------|--------------|
| **Backend** | Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic, Pydantic 2, PyJWT, httpx, reportlab, websockets, PyYAML |
| **Frontend** | React 19, Vite 8, React Router 7, TailwindCSS 4, Recharts 3, Three.js 0.187, Lucide React, Oxlint |
| **Machine Learning & Data** | PyTorch 2.4+, TensorFlow CPU 2.16+, NumPy, Pandas, scikit-learn, joblib, custom LSTM-VAE (`gridguard_lstm_vae` package) |
| **Database & Communication** | PostgreSQL 15 / TimescaleDB, WebSocket (native), REST (JSON), Server-Sent Events (optional) |
| **Hardware & Sensors** | ESP32 (Arduino/PlatformIO), DHT22, DS18B20, INA219, SW-420 |
| **Development Tools** | Docker Compose, Ruff, Pytest, Alembic, uv/venv, npm |

---

## Installation and Setup

### Prerequisites
- **Python** 3.11 or 3.12
- **Node.js** 20+ and **npm** 10+
- **PostgreSQL** 15 with TimescaleDB extension (or use Docker Compose)
- **Git**
- Optional: **Docker** and **Docker Compose** for containerized deployment

### 1. Clone Repository
```bash
git clone <REPOSITORY_URL>
cd Grid-Guard-Ai-main
```

### 2. Backend Setup
```bash
cd backend

# Create and activate virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

# Install dependencies (includes dev tools)
pip install -r requirements-dev.txt

# Configure environment (copy and edit)
cp .env.example .env   # if present, otherwise create manually
# Required variables:
# DATABASE_URL=postgresql://postgres:<password>@localhost:5435/gridguard
# JWT_SECRET=<secure-random-string>
# AUTH_REQUIRED=false
# ML_MODE=auto          # mock | auto | production
# ML_ARTIFACT_DIR=../ml/artifacts/transformer/lstm_vae
# SEED_DEMO_DATA=true
# SIMULATOR_ENABLED=true
# CORS_ORIGINS=http://localhost:3000,http://localhost:5173

# Run database migrations
alembic upgrade head

# (Optional) Seed demo transformers and telemetry
SEED_DEMO_DATA=true python -m scripts.seed

# Start backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
- **API**: `http://localhost:8000`
- **Swagger UI**: `http://localhost:8000/docs`
- **Health**: `http://localhost:8000/health`

**ESP32 Note**: For live motor telemetry, configure the ESP32 to POST to the backend's **LAN IPv4 address** (not `localhost`) at `/api/v1/motor/ingest` with `motor_id="motor-A"` and `source="LIVE"`. Ensure port 8000 is allowed on the trusted local network only.

### 3. Frontend Setup
```bash
cd frontend

# Install dependencies
npm ci

# Configure backend URL (optional; defaults to http://localhost:8000)
echo "VITE_BACKEND_URL=http://localhost:8000" > .env.local

# Start development server
npm run dev
```
- **Dashboard**: `http://localhost:3000` (Vite proxies `/api` and `/ws` to `VITE_BACKEND_URL`)

### 4. Docker Compose (Alternative)
```bash
# From repository root
# Required: DB_PASSWORD, JWT_SECRET in environment or .env file
docker compose up --build
```
- **Backend**: `http://localhost:8003` (mapped from container port 8000)
- **Frontend**: `http://localhost:3002` (mapped from container port 80)
- **Database**: `localhost:5435` (TimescaleDB)

### 5. Database Migrations
```bash
cd backend
alembic heads          # Verify head revision (b7c1d2e3f4a5)
alembic upgrade head   # Apply migrations
alembic revision --autogenerate -m "description"  # Create new migration
```
The application **never** creates tables at startup; Alembic owns the schema. The Docker entrypoint applies migrations before Uvicorn starts.

---

## Usage

### Access the Dashboard
Open `http://localhost:3000` (or `http://localhost:3002` via Docker). The home page provides navigation to all sections.

### Transformer Monitoring
- **Dashboard** (`/dashboard` or `/transformer/dashboard`): Fleet-level health, trends, active alerts.
- **Live Monitoring** (`/transformer/live-monitoring`): Real-time sensor stream, 3D view, Layer 1/2/3 status.
- **Thermal Climate** (`/transformer/thermal-climate`): Thermal stress index, El Niño context.
- **AI Anomaly** (`/transformer/ai-anomaly`): Reconstruction error chart (X/96 warmup), feature errors, threshold.
- **Predictive Health** (`/transformer/predictive-health`): Risk category, recommended actions, timeframe.
- **Simulation** (`/transformer/simulation`): Inject single readings, run 96-step scenarios, upload CSV.
- **Alerts** (`/transformer/alerts`): Acknowledge/clear alerts, generate reports.
- **Replay** (`/replay` via API, UI integrated in Transformer Demo): Select CASE-01..CASE-25 or uploaded CSV, control speed, pause/step, live charts.

### Motor Monitoring
- **Monitor** (`/motor/monitor`): Live telemetry, state machine, rule evaluations, health gauge, protective trip status.
- **Dashboard** (`/motor/dashboard`): Aggregated view across devices.
- **Health** (`/motor/health`): Per-rule breakdown, deductions, critical count, history.
- **Alerts** (`/motor/alerts`): Rule alerts, engine alerts, protective trip log.
- **Simulation** (`/motor/simulation`): Select scenario (normal, high_ambient, high_load, restricted_airflow, slow_cooling, repeated_cycling, sensor_unplugged, spike, flatline, cooling_problem).
- **Replay** (`/motor/replay`): Motor-specific replay with isolated baseline snapshots.
- **History** (`/motor/history`): Time-series of readings, features, rule events.
- **Devices** (`/motor/devices`): Registered motors, sources (LIVE, SIMULATION, REPLAY, DUMMY, RECORDED).
- **Rules** (`/motor/rules`): R1–R7 configuration, thresholds, persistence, weights, multipliers (read-only view of config).

### Simulation and Replay
- **Transformer**: `POST /api/v1/simulation/inject` (single), `POST /api/v1/simulation/sequence` (scenario), `POST /api/v1/simulation/csv-upload` (file).
- **Motor**: `POST /api/v1/motor/ingest` with `source=SIMULATION` and `label` (scenario name), or use `/motor/simulation` UI.
- **Replay**: `POST /api/v1/replay/start` with `case_id`, `device_id`, `speed`; control via `/pause`, `/resume`, `/step`, `/stop`, `/speed`. WebSocket `/ws/replay` broadcasts live ticks.

### Alerts and Reports
- **Acknowledge**: `PATCH /api/v1/alerts/{id}/acknowledge`
- **Generate Reports**: `POST /api/v1/reports/generate` with `period` (daily, weekly, monthly), `transformer_id` or `motor_id`.
- **Download**: `GET /api/v1/reports/{id}/download`

---

## Project Structure

```
Grid-Guard-Ai-main/
├── backend/
│   ├── app/
│   │   ├── api/v1/              # Router composition, WebSocket endpoints
│   │   ├── core/                # Config, logging, exceptions, lifespan
│   │   ├── database/            # SQLAlchemy Base, session, get_db
│   │   ├── integrations/        # NOAA ONI / weather client
│   │   ├── ml/                  # Frozen Layer 2 adapter, artifact registry
│   │   └── modules/
│   │       ├── transformer/     # Layer 1 adapter, rules, demo, repository
│   │       ├── motor/           # Service, rules, state machine, physics, features, WS, routes
│   │       ├── telemetry/       # Sensor readings ingestion, repository
│   │       ├── anomaly/         # Frozen LSTM-VAE inference, history
│   │       ├── dashboard/       # Summary, health trends, replay snapshots
│   │       ├── thermal_stress/  # Stress index calculation
│   │       ├── maintenance/     # Recommendation engine
│   │       ├── alerts/          # Alert CRUD, acknowledgement
│   │       ├── reports/         # PDF/CSV generation
│   │       ├── environment/     # ONI dataset, climate context
│   │       ├── simulation/      # Scenario generation, CSV evaluation
│   │       ├── replay/          # Replay worker, cases, uploads, events
│   │       └── auth/            # JWT authentication (no-op until AUTH_REQUIRED=true)
│   ├── alembic/                 # Migration scripts
│   ├── scripts/                 # Seed, operational utilities
│   ├── tests/                   # Pytest suites (transformer, motor, replay, integration)
│   ├── requirements.txt         # Runtime dependencies
│   ├── requirements-dev.txt     # Dev dependencies (ruff, pytest, etc.)
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── pages/               # Transformer + Motor page components
│   │   ├── components/          # Layout, charts, gauges, 3D, alerts, replay controls
│   │   ├── context/             # React context providers (Motor, Transformer, Replay, Auth)
│   │   ├── services/            # API and WebSocket clients
│   │   ├── hooks/               # Custom hooks (useMotorLiveData, etc.)
│   │   └── utils/               # Motor time, readings, fallback helpers
│   ├── package.json
│   ├── vite.config.js
│   └── Dockerfile
├── firmware/
│   └── esp32_timing.h           # ESP32 send intervals (demo 15s, prod 120s)
├── layer1_safety/               # Standalone rule engine (Python package)
│   ├── config/rules.json        # Transformer Layer 1 rule definitions
│   └── pyproject.toml
├── ml/
│   └── artifacts/               # Frozen LSTM-VAE checkpoint, scaler, threshold
├── baseline_precheck/           # Verified normal cases (CASE-01), synthetic sources
├── replay_export/               # Replay engine reference implementation
├── configs/                     # Phase 3 thresholds YAML
├── Ui/                          # UI screenshots for README
├── docker-compose.yml
├── gridguard.db                 # Local SQLite (dev fallback)
└── README.md                    # This file
```

---

## Scope and Limitations

| Aspect | Status | Notes |
|--------|--------|-------|
| **Live Hardware Telemetry** | Implemented | ESP32 ingestion via `/api/v1/motor/ingest`; transformer telemetry via `/api/v1/telemetry`. Requires physical hardware for true live operation. |
| **Simulation Data** | Implemented | Synthetic scenarios for both transformer and motor; single-point and 96-step sequence generation; CSV upload. |
| **Replay Data** | Implemented | 25 predefined transformer cases (CASE-01..CASE-25) + motor replay with isolated baselines; variable speed, step control, WebSocket broadcast. |
| **AI Model (Layer 2)** | Frozen Artifact | `phase2_selected` LSTM-VAE checkpoint, scaler, and threshold are **frozen**. No retraining or fine-tuning in this repository. `ML_MODE=mock` uses deterministic heuristic; `ML_MODE=auto` loads artifact if present; `ML_MODE=production` requires artifact. |
| **Thresholds** | Provisional | All Layer 1 thresholds (transformer and motor) are **demonstration thresholds** derived from historical datasets or engineering approximations. Not certified protection limits. |
| **Production Readiness** | **Not Claimed** | This is an **academic engineering demonstration**. Health scores, anomaly detections, and maintenance recommendations are decision-support outputs. They do not constitute proof of physical failure, nor do they replace certified protection relays or condition-based maintenance programs. |
| **Validation** | Test Suite | 55+ pytest tests covering transformer/motor contracts, rule deductions, replay consistency, WebSocket broadcasts, state machine, physics, protective trips, data quality, and baseline isolation. Run with `ML_MODE=mock ENV=test pytest tests -q`. |
| **Security** | Development Defaults | `AUTH_REQUIRED=false` by default; JWT secret and DB password must be set for any non-local deployment. CORS restricted to configured origins. No TLS termination in Docker Compose (reverse proxy required). |

---

## License

This project is licensed under the terms specified in `LICENSE`.