# GridGuard AI

> **AI-Based Predictive Maintenance for Power Grid Infrastructure under El Niño-Induced Thermal Stress using IoT Sensor Data**

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.110.0-009688.svg)](https://fastapi.tiangolo.com/)
[![React 19](https://img.shields.io/badge/React-19.0.0-61DAFB.svg)](https://react.dev/)
[![TensorFlow](https://img.shields.io/badge/TensorFlow-2.18-FF6F00.svg)](https://www.tensorflow.org/)
[![Vite](https://img.shields.io/badge/Vite-6.2.0-646CFF.svg)](https://vitejs.dev/)
[![Tailwind CSS](https://img.shields.io/badge/TailwindCSS-4.0-38BDF8.svg)](https://tailwindcss.com/)
[![Docker](https://img.shields.io/badge/Docker-Supported-2496ED.svg)](https://www.docker.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 📌 Project Overview

**GridGuard AI** is an IoT + machine-learning predictive-maintenance platform for
power-grid transformers and motors. It ingests telemetry, computes thermal
stress, runs the deployed LSTM autoencoder when artifacts are available (or a
clearly labelled heuristic otherwise), and turns the results into maintenance
recommendations, alerts and PDF/CSV reports.

- **Documentation index:** [`docs/README.md`](docs/README.md)
- **Architecture:** [`docs/architecture/system-architecture.md`](docs/architecture/system-architecture.md)
- **API reference:** [`docs/api/api-overview.md`](docs/api/api-overview.md)
- **Local setup:** [`docs/development/local-setup.md`](docs/development/local-setup.md)

### ML runtime modes

| `ML_MODE` | Behaviour |
|---|---|
| `mock` | Deterministic heuristic; the response is labelled `mock` |
| `auto` | Deployed LSTM when artifacts load, otherwise a labelled heuristic |
| `production` | Deployed LSTM required; fails loudly if artifacts are missing |

The deployed model is a 96-step, 3-feature LSTM autoencoder with a frozen
threshold of `0.243166`; see
[`docs/architecture/ml-architecture.md`](docs/architecture/ml-architecture.md).
Docker Compose defaults to `ML_MODE=mock` for a small, deterministic demo stack.
Set `ML_MODE=production` (artifacts are mounted read-only) for real inference.

> [!NOTE]
> GridGuard AI is decision-support software. Health and anomaly scores do not
> prove a physical failure.

---

## 🔧 Frontend–Backend Integration Fixes & Run Guide

### What Was Fixed
1. **Defaulted Frontend to Live Backend API Mode (`sampleMode = false`)**
   * `frontend/src/context/SampleDataContext.jsx` previously defaulted `sampleMode` to `true`, causing most pages (`LiveMonitoring`, `ThermalStress`, `AIAnomalyDetection`, `PredictiveMaintenance`, `AlertsReports`, `DevicesSensors`, `DataSimulation`) to display hardcoded sample numbers while `Dashboard` displayed live backend DB values.
   * Removed silent sample fallbacks in Live API mode across `Home.jsx`, `AlertsReports.jsx`, `ThermalStress.jsx`, `PredictiveMaintenance.jsx`, and `DevicesSensors.jsx`, surfacing real backend state and errors instead.
2. **Completed API & WebSocket Wiring**
   * Added missing `getTransformerModelStatus`, `getTransformerHealth`, `getTransformerRules`, and `getTransformerIncidents` methods to `frontend/src/services/api.js`, and `getDevices` to `frontend/src/services/motor_api.js`.
   * Wired `Home.jsx` footer metrics (`Assets monitored`, `Open alerts`) to `/api/v1/transformer/assets`, `/api/v1/motor/devices`, and `/api/v1/alerts?acknowledged=false`.
   * Fixed `Monitor.jsx` initial motor simulation scenario (`'normal'` → `'NORMAL'`) to match backend Pydantic validation.
3. **Live-Updating Replay Graphs & Isolated Motor/Transformer Replay**
   * Added `/ws/replay` WebSocket endpoint (`backend/app/api/v1/ws.py`) and live `replay_tick` broadcasts (`backend/app/modules/replay/worker.py`).
   * Updated `frontend/src/components/ReplayControlPanel.jsx` to subscribe to `/ws/replay` and render 4 live-updating charts (`Ambient Temperature & Temperature Deviation`, `Load Current`, `Line Voltage`, and `LSTM Autoencoder Reconstruction Error vs Frozen Threshold` with `X/96` warmup progress).
   * Implemented isolated `start_motor_replay`, `ACTIVE_REPLAYS`, baseline snapshot restore, `_compute_rule_match_pct`, and `schedule_broadcast` (`backend/app/modules/motor/replay.py`, `routes/replay_route.py`, `ws.py`, `simulation.py`, `baseline.py`, `validity.py`).
4. **Backend Stability & Timeout Fixes**
   * Guarded `None` values for `reconstruction_error`, `threshold`, and `health_score` in `backend/app/modules/maintenance/service.py` to prevent `500` errors on `/api/v1/simulation/inject`, `/sequence`, and `/csv-upload`.
   * Added `1.5s` timeout + fallback caching in `backend/app/integrations/weather/client.py` so `/api/v1/environment/summary` responds immediately when offline.
   * Added shutdown cleanup for active motor simulation/replay workers in `backend/app/core/lifespan.py`.

### Quick Run Commands (x86_64 Local)
> **Note:** On **x86_64** (Python 3.11/3.12 or Docker), `torch` installs normally so the frozen Layer 2 LSTM-VAE (`lstm_vae_best.pt`) runs with `ML_MODE=auto`.

**1. Backend (port `8000`)**
```powershell
cd backend
pip install -r requirements.txt
alembic upgrade head
$env:SEED_DEMO_DATA="true"
$env:ML_MODE="auto"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

For ESP32 motor telemetry, use the computer's LAN IPv4 address (not
`localhost`) with `POST /api/v1/motor/ingest`, `motor_id="motor-A"`, and
`source="LIVE"`. Keep the backend port allowed only on the trusted local
network.

**2. Frontend (port `3000`, proxies `/api` and `/ws` to `8000`)**
```powershell
cd frontend
npm ci
npm run dev
```

**Or via Docker Compose:**
```bash
docker compose up --build
```

---

## 📸 Platform Screenshots

### 1. Home Landing Page
![GridGuard AI Home](docs/screenshots/01-home.png)
*Hero landing page introducing GridGuard AI's core predictive maintenance capabilities, system overview, and platform navigation.*

---

### 2. Operations Dashboard
![GridGuard AI Dashboard](docs/screenshots/02-dashboard.png)
*Executive overview presenting real-time transformer health score, operational status, key telemetry parameters (temperature, vibration, load current, humidity), and historical stability index trends.*

---

### 3. Live Monitoring
![GridGuard AI Live Monitoring](docs/screenshots/03-live-monitoring.png)
*Real-time sensor telemetry streaming view featuring dynamic sparkline charts, side parameter cards, 3D transformer model visualization, and active WebSocket connection status.*

---

### 4. El Niño Climate Monitor
![GridGuard AI El Niño Monitor](docs/screenshots/04-el-nino-monitor.png)
*Environmental tracking dashboard displaying ENSO climate status, Sea Surface Temperature (SST) anomaly trends, ambient weather conditions, and regional thermal outlooks.*

---

### 5. Thermal Stress Analysis
![GridGuard AI Thermal Stress](docs/screenshots/05-thermal-stress.png)
*Quantitative evaluation of transformer temperature rise above ambient conditions, computing the System Thermal Stress Index under regional heatwave stress.*

---

### 6. AI Anomaly Detection
![GridGuard AI Anomaly Detection](docs/screenshots/06-ai-anomaly-detection.png)
*Anomaly analysis interface displaying backend reconstruction-error results, sensor inputs, threshold status, and explanation output.*

---

### 7. Predictive Maintenance
![GridGuard AI Predictive Maintenance](docs/screenshots/07-predictive-maintenance.png)
*AI-driven decision support system showing risk levels, calculated risk scores, recommended maintenance actions, underlying thermal/electrical causes, and inspection timeframes.*

---

### 8. Alerts & Reports
![GridGuard AI Alerts & Reports](docs/screenshots/08-alerts-reports.png)
*Incident management center displaying active deduplicated alerts with acknowledgement workflows alongside automated PDF/CSV report generation tools.*

---

## 🔌 System Workflow & Architecture Diagram

```
                ESP32 IoT
                    |
                    v
              FastAPI Backend
                    |
          +---------+---------+
          |                   |
          v                   v
    Transformer Data      ONI / El Niño
          |                Dataset
          v                   |
 Temperature Deviation        |
 Current                      |
 Voltage                      |
          |                   |
          v                   |
   Backend Health / Anomaly Scoring |
          |                   |
          +---------+---------+
                    |
                    v
             Decision Support
                    |
          +---------+---------+
          |                   |
          v                   v
     Anomaly/Risk       Environmental
       Detection          Context
          |                   |
          +---------+---------+
                    |
                    v
             Recommendations
```

> **Important Data Isolation Note**:  
> The El Niño/ONI dataset is used as environmental context and visualization. It is **not** one of the three input features listed in the stored LSTM artifact metadata.

---

## 🔄 End-to-End System Workflow

1. **Real IoT Monitoring / Data Ingestion**:
   - Physical ESP32 sensors or simulator send multi-parameter telemetry (`temperature`, `current`, `voltage`, `humidity`, `vibration`) to FastAPI ingestion endpoints.
2. **Simulation / Data Injection Mode**:
   - Users can test predictive maintenance without physical hardware using manual telemetry injection, 96-step scenario sequence generators, or CSV sequence uploads.
3. **Seasonal Temperature Baseline Normalization**:
   - `temperature_deviation` is computed dynamically: `temperature_deviation = actual_temperature - expected_monthly_temperature` using the saved seasonal baseline (`final_seasonal_temperature_baseline.json`).
4. **96-Step (24-Hour) Time-Series Windowing**:
   - Inference requires a rolling sequence of 96 consecutive observations at 15-minute intervals (24 hours).
5. **Configured Model Artifacts**:
   - Artifact metadata describes a 96-step `[temperature_deviation, current, voltage]` sequence and the saved scaler/model. These artifacts are not loaded by the current Docker runtime; the backend heuristic fallback is active instead.
6. **Reconstruction Error Calculation**:
   - Feature-wise and overall Mean Squared Error (MSE) is computed between input sequence and reconstructed output.
7. **Anomaly Detection & Score**:
   - Reconstruction error is compared against the frozen threshold (`0.243166`).
8. **Health & Risk Score Assignment**:
   - Health score ($0-100\%$) and risk levels (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`) are calculated.
9. **El Niño / ONI Environmental Context**:
   - Regional Oceanic Niño Index (ONI) dataset is monitored in parallel to provide ambient climate context.
10. **Maintenance Decision Support**:
    - The rule-based recommendation engine combines AI anomaly results and environmental context to suggest actionable maintenance precautions.

---

### Feature Isolation Principle
The system captures 5 physical IoT telemetry metrics:
1. **Transformer Temperature** (°C)
2. **Ambient Humidity** (%)
3. **Mechanical Vibration** (mm/s)
4. **Load Current** (A)
5. **Grid Voltage** (V)

To ensure maximum model generalization, **Humidity** and **Vibration** are monitored and displayed on the Live Monitoring page as supplementary operational telemetry, but are **NOT** fed into the 3-feature AI model input vector.

The stored model metadata specifies these 3 features for the **LSTM Autoencoder**:
$$\text{Input Features} = \begin{bmatrix} \text{temperature\_deviation} \\ \text{current} \\ \text{voltage} \end{bmatrix}$$

### Thermal Stress Rule

The existing backend rule calculates temperature rise as transformer temperature minus ambient temperature, then clamps the index to `[0, 1]`:

```text
index = clamp(0.65 * max(temperature_rise, 0) / 45
            + 0.35 * max(ambient_temperature, 0) / 40, 0, 1)
```

The backend labels index values below `0.34` Low, below `0.67` Moderate, and otherwise High. This documents the application rule; it is not a claim that the formula is an independently validated physical transformer model.

---

## 🔩 ESP32 IoT Prototype Architecture

![GridGuard AI ESP32 IoT Prototype Architecture](docs/screenshots/09-esp32-iot.png)

The ESP32 microcontroller serves as the edge telemetry acquisition device. It samples digital and analog sensors at configured intervals, formats the observations into a JSON payload, and transmits them over Wi-Fi to the FastAPI ingestion endpoint.

### Sensor Hardware Mapping
| Sensor Component | Physical Variable | Microcontroller Interface | Operating Range |
| :--- | :--- | :--- | :--- |
| **DS18B20** | Transformer Temperature | GPIO 4 (OneWire) | -55°C to +125°C |
| **DHT22** | Ambient Humidity & Temp | GPIO 15 (Digital) | 0–100% RH / -40°C to +80°C |
| **SW-420** | Mechanical Vibration | GPIO 14 (Digital Interrupt) | Digital Motion / Vibration |
| **ACS712 (30A)** | Transformer Load Current | ADC GPIO 34 (Analog) | 0 to 30A AC/DC |
| **AC Voltage Module** | Grid Voltage | ADC GPIO 35 (Analog) | 0 to 250V AC |

---

## Stored LSTM Artifact Specification (Active with `ML_MODE=auto` or `production`)

The transformer model is stored under `ml/artifacts/transformer/lstm_vae/` and
loaded when a single configured `ML_ARTIFACT_DIR` contains the model, scaler and
metadata. `ML_MODE=mock` deliberately bypasses it with a labelled heuristic.

## 📊 Verified Model Performance Metrics

The model was evaluated using a **month-stratified blocked temporal holdout** strategy:

| Metric | Verified Value |
| :--- | :--- |
| **Total Dataset Rows** | 18,283 |
| **Total Window Sequences** | 14,156 |
| **Normal Training Windows** | 11,836 |
| **Validation Windows** | 1,032 |
| **Test Windows** | 1,166 |
| **Best Training Loss (MSE)** | `0.066674` |
| **Best Validation Loss (MSE)** | `0.082504` |
| **Saved Decision Threshold** | `0.243166` (95th percentile of normal validation error) |
| **Test Set Anomaly Count** | 21 windows |
| **Test Set Anomaly Rate** | **1.80%** |

### Test Set Risk Category Distribution
- **LOW Risk**: 1,097 windows (94.08%)
- **MEDIUM Risk**: 33 windows (2.83%)
- **HIGH Risk**: 36 windows (3.09%)
- **CRITICAL Risk**: 0 windows (0.00%)

---

## 🌡️ Temperature Normalization & Feature Engineering

Under El Niño conditions, ambient temperatures increase dramatically, causing transformer temperatures to rise naturally. To prevent the model from misclassifying ordinary summer heat as a structural hardware failure, the system applies **Seasonal Baseline Subtraction**:

$$\text{temperature\_deviation} = T_{\text{measured}} - T_{\text{baseline}}(m)$$

Where $T_{\text{baseline}}(m)$ is the historical median temperature for month $m$ derived exclusively from normal training data:

| Month | Jan | Feb | Mar | Apr | Jun | Jul | Aug | Sep | Oct | Nov | Dec |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline (°C)** | 19.0 | 21.0 | 27.0 | 29.0 | 33.4 | 29.0 | 29.0 | 29.0 | 27.0 | 25.0 | 22.0 |

---

## 🧮 Health & Risk Scoring Formulas

1. **Reconstruction Error Standard Normalization ($z$-score)**:
   $$z = \frac{\text{reconstruction\_error} - \mu_{\text{val}}}{\sigma_{\text{val}}}$$
   *(where $\mu_{\text{val}} = 0.082504$ and $\sigma_{\text{val}} = 0.060983$)*

2. **Anomaly Score**:
   $$\text{anomaly\_score} = \text{clip}\left( \frac{z}{5.0}, \, 0.0, \, 1.0 \right)$$

3. **Health Score**:
   $$\text{health\_score} = 100.0 \times (1.0 - \text{anomaly\_score})$$

4. **Risk Classification**:
   - **LOW**: $\text{anomaly\_score} < 0.20$ ($\text{Health} \ge 80\%$)
   - **MEDIUM**: $0.20 \le \text{anomaly\_score} < 0.40$ ($60\% \le \text{Health} < 80\%$)
   - **HIGH**: $0.40 \le \text{anomaly\_score} < 0.70$ ($30\% \le \text{Health} < 60\%$)
   - **CRITICAL**: $\text{anomaly\_score} \ge 0.70$ ($\text{Health} < 30\%$)

---

## 🚀 Key Features

- ⚡ **Real-Time Telemetry Ingestion**: High-throughput FastAPI endpoints receiving multi-sensor IoT payloads.
- 🔄 **WebSocket Live Streaming**: Low-latency bidirectional updates pushing live telemetry to frontend cards and sparklines.
- 🧠 **LSTM Autoencoder Anomaly Detection**: Deep-learning reconstruction error analysis for early anomaly detection.
- 🌡️ **Thermal Stress Engine**: Real-time evaluation of transformer heat rise under El Niño weather patterns.
- 🛠️ **Predictive Maintenance Recommendations**: Automated maintenance advice, cause diagnosis, and inspection timeframes.
- 🔔 **Alert Management**: Deduplicated alerts with 15-minute cooldown windows and active acknowledgement workflows.
- 📄 **PDF & CSV Report Generation**: Automated ReportLab PDF summary reports for Daily, Weekly, and Monthly logs.
- 🎛️ **Multi-Transformer Switching**: Instant selection between grid transformers (`TX-101`, `TX-102`) updating all metrics.
- 🧪 **Development Simulator**: Integrated background telemetry generator for demonstration and offline testing.

---

## 📡 API Endpoint Reference

Full reference, including motor routes and WebSockets: [`docs/api/api-overview.md`](docs/api/api-overview.md).


| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/api/v1/telemetry` | Ingest IoT sensor payload from ESP32 or simulator |
| `GET` | `/api/v1/dashboard/summary` | Fetch dashboard summary, key metrics, and health trends |
| `GET` | `/api/v1/anomaly` | Get latest LSTM Autoencoder anomaly status & reconstruction history |
| `GET` | `/api/v1/maintenance` | Get predictive maintenance risk, reasons, and recommendations |
| `GET` | `/api/v1/transformers` | List registered grid transformers |
| `GET` | `/api/v1/transformers/{id}/telemetry` | Retrieve historical sensor readings for a transformer |
| `GET` | `/api/v1/thermal-stress` | Fetch thermal stress index, ambient temperature, and rise trend |
| `GET` | `/api/v1/environment/summary` | Get El Niño ENSO status, sea surface temperature, and weather |
| `GET` | `/api/v1/alerts` | Retrieve active or historical system alerts |
| `PATCH`| `/api/v1/alerts/{id}/acknowledge` | Acknowledge an active alert |
| `GET` | `/api/v1/reports` | List generated reports |
| `GET` | `/api/v1/reports/{type}/download` | Download PDF or CSV report for daily/weekly/monthly periods |
| `POST` | `/api/v1/dev/simulate` | Manually trigger a simulated IoT telemetry tick |
| `WS`   | `/ws/transformers/{id}` | Real-time WebSocket telemetry stream |

### Sample Telemetry Ingestion Payload
`POST /api/v1/telemetry`
```json
{
  "transformer_id": "TX-101",
  "timestamp": "2026-09-26T20:30:00Z",
  "temperature": 68.4,
  "ambient_temperature": 32.7,
  "humidity": 54.0,
  "vibration": 2.35,
  "current": 156.8,
  "voltage": 230.0,
  "power_factor": 0.95
}
```

---

## 🛠️ Local Setup & Installation

Full instructions: [`docs/development/local-setup.md`](docs/development/local-setup.md).

### Prerequisites
- **Python**: `3.11`
- **Node.js**: `20` LTS (18+ should work)
- **npm**: `9+`
- **Docker**: optional, for the Compose stack

### 1. Backend Setup
```bash
cd backend

python -m venv venv
# Windows:
.\venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

pip install -r requirements-dev.txt

# Alembic owns the schema; startup never creates tables.
alembic upgrade head

# Optional demo data (or set SEED_DEMO_DATA=true)
python -m scripts.seed

# Start FastAPI
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
- **Backend API**: `http://localhost:8000`
- **Interactive Swagger Docs**: `http://localhost:8000/docs`
- **Health probe**: `http://localhost:8000/health`

---

### 2. Frontend Setup
```bash
cd frontend
npm ci
npm run dev
```
- **Frontend Dashboard**: `http://localhost:3000`
- Vite proxies `/api` and `/ws` to `VITE_BACKEND_URL` (defaults to `http://localhost:8000`). Set it in `frontend/.env.local` if the backend uses another port.

---

## 🐳 Docker Deployment

The repository includes a complete multi-container Compose stack. Full
instructions: [`docs/deployment/docker-deployment.md`](docs/deployment/docker-deployment.md).

```bash
cp .env.example .env
# set DB_PASSWORD and JWT_SECRET in .env

docker compose up --build -d
docker compose ps
docker compose logs -f backend
```

- **Frontend**: `http://localhost:3002`
- **Backend**: `http://localhost:8003`
- **Swagger**: `http://localhost:8003/docs`

The backend entrypoint applies `alembic upgrade head` before Uvicorn starts, and
the ML artifacts are mounted read-only at `/app/ml/artifacts`.

---

## 📁 Repository Directory Structure

```
gridguard-ai/
├── backend/                       # FastAPI modular monolith
│   ├── app/
│   │   ├── api/v1/                # router composition + WebSocket routes
│   │   ├── core/                  # config, logging, exceptions, lifespan
│   │   ├── database/              # declarative Base, session, get_db
│   │   ├── integrations/          # weather / NOAA ONI client
│   │   ├── ml/                    # artifact registry, loader, preprocessing, inference
│   │   └── modules/               # auth, transformer, telemetry, dashboard, anomaly,
│   │                              # maintenance, alerts, reports, environment,
│   │                              # thermal_stress, simulation, motor
│   ├── alembic/                   # migration history
│   ├── scripts/                   # seed and operational scripts
│   ├── tests/                     # pytest suites
│   └── Dockerfile
├── frontend/                      # React 19 + Vite SPA
│   └── src/
│       ├── app/                   # App, router, providers
│       ├── components/            # shared cards, charts, gauges, layout
│       ├── contexts/              # Auth, Transformer, SampleData
│       ├── features/              # feature folders (pages + feature services)
│       └── services/              # shared API and WebSocket clients
├── ml/
│   ├── artifacts/                 # deployed and legacy model artifacts
│   └── training/                  # notebooks, scripts, gridguard_ml helpers, data
├── docs/                          # architecture, api, deployment, development,
│                                  # project, hardware, archive
├── infrastructure/                # shared deployment assets and scripts
├── .github/workflows/             # backend, frontend and integration CI
├── docker-compose.yml
└── README.md
```

The previous duplicate frontend under `docs/frontend`, the old
`backend/app/{models,schemas,services,api/routes,motor}` packages, `ml_training/`
and `backend/models/` were migrated into the layout above. See
[`docs/project/changelog.md`](docs/project/changelog.md) for the full record.

---

## ⚠️ Known Limitations

1. **No Ground-Truth Fault Labels**: The training dataset does not contain labeled hardware fault classes. The model detects statistical reconstruction deviations from normal operating patterns.
2. **Anomaly Score $\neq$ Failure Probability**: An anomaly score represents the distance of current sensor patterns from learned normal operation. It does not calculate exact component Remaining Useful Life (RUL).
3. **Sequence History Requirement**: Live ML inference requires a rolling sequence of 96 observations (24 hours of consecutive 15-minute sensor data).
4. **3 AI Model Input Features**: Humidity and vibration are monitored on the dashboard for environmental visibility, but are excluded from the current 3-feature Autoencoder inference input vector.

---

## 🔒 Security Best Practices

- Development secret keys and JWT tokens should be replaced with strong random strings in production environments.
- Environment configurations should be managed via `.env` files and never committed to public repositories.
- Cross-Origin Resource Sharing (CORS) origins must be explicitly specified when exposing API endpoints.

---

## 🔮 Future Work

- [ ] Incorporate labeled fault datasets to support multi-class defect classification (e.g., winding short circuit, oil degradation).
- [ ] Train multi-variate Autoencoder including humidity and vibration when long-term correlated training data is available.
- [ ] Integrate native MQTT broker listener for low-bandwidth cellular IoT deployments.
- [ ] Implement cloud-native automated retraining pipeline with continuous MLflow tracking.

---

## 📜 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
