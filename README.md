# GridGuard AI

### AI-Based Predictive Maintenance for Electrical Infrastructure

GridGuard AI is an intelligent predictive maintenance platform designed to monitor transformers and motors, detect abnormal operating conditions, and identify potential equipment failures before they occur.

The system combines rule-based monitoring, machine learning, and incident intelligence to improve electrical infrastructure reliability and safety.

## Key Features

- Real-time transformer and motor monitoring.
- Rule-based safety and threshold detection.
- LSTM-VAE-based AI anomaly detection.
- Automated incident correlation and severity management.
- ESP32-based IoT sensor integration.
- Equipment health monitoring and alert visualization.
- Replay-based testing with 25 predefined scenarios.

## System Architecture

GridGuard AI follows a three-layer detection architecture.

<<<<<<< HEAD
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
=======
| Layer | Module | Responsibility |
|---|---|---|
| Layer 1 | Rule-Based Detection | Detects engineering threshold violations. |
| Layer 2 | AI Anomaly Detection | Identifies unusual operating patterns using LSTM-VAE. |
| Layer 3 | Incident Intelligence | Correlates events and manages incident lifecycles. |
>>>>>>> 7d35e7751049b03a67242c1147d76269ed52b1e0

```text
       SENSOR / TELEMETRY INPUT
                  |
             FASTAPI
                  |
          +-------+-------+
          |               |
       LAYER 1          LAYER 2
      Rule Engine      AI Engine
          |               |
          +-------+-------+
                  |
               LAYER 3
        Incident Intelligence
                  |
             DATABASE / API
                  |
           REACT DASHBOARD
```

## Technology Stack

| Component | Technology |
|---|---|
| Frontend | React, Vite |
| Backend | Python, FastAPI |
| Machine Learning | PyTorch, LSTM-VAE |
| Hardware | ESP32 |
| Sensors | DHT22, DS18B20, INA219, SW-420 |
| Testing | Pytest, Replay Testing |

## AI Model Configuration

| Parameter | Value |
|---|---|
| Model | LSTM-VAE |
| Input Window | 96 observations |
| Features | 5 |
| Replay Threshold | 1.2131887987199024 |
| Runtime | PyTorch |

The model uses reconstruction error to identify abnormal operating patterns. Approved model weights, preprocessing, feature order, and threshold must remain consistent.

## Hardware Integration

The ESP32-based motor monitoring system collects:

- Ambient temperature and humidity.
- Motor surface temperature.
- Voltage and current.
- Electrical power.
- Vibration measurements.

**Hardware Configuration**

| Component | GPIO |
|---|---:|
| DHT22 | 27 |
| DS18B20 | 4 |
| INA219 SDA/SCL | 21 / 22 |
| SW-420 | 26 |
| Green LED | 25 |
| Red LED | 33 |

**Motor Telemetry API:**

`POST /api/v1/motor/ingest`

## Replay Testing

The project includes 25 predefined test scenarios:

| Cases | Category |
|---|---|
| 01–05 | Normal Operation |
| 06–10 | Safety Detection |
| 11–15 | AI Anomaly Detection |
| 16–20 | Incident Management |
| 21–25 | Data Quality |

Run the replay system:

```bash
python ml/conditional_lstm_vae/scripts/run_25_case_demo.py
```

## Installation and Setup

**Prerequisites:** Python, Node.js, npm, Git.

### 1. Clone Repository

```bash
git clone <YOUR_REPOSITORY_URL>
cd Grid-Guard-Ai-main
```

### 2. Backend Setup

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate

pip install -r requirements.txt
```

Start the backend using the configured FastAPI entry point:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

API Documentation: `http://127.0.0.1:8010/docs`

### 3. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```
<<<<<<< HEAD
- **Frontend Dashboard**: `http://localhost:3000`
- Vite proxies `/api` and `/ws` to `VITE_BACKEND_URL` (defaults to `http://localhost:8000`). Set it in `frontend/.env.local` if the backend uses another port.
=======
>>>>>>> 7d35e7751049b03a67242c1147d76269ed52b1e0

Open the local URL provided by Vite.

## Testing

**Backend:**
```bash
python -m pytest tests -v
```

**Frontend Build:**
```bash
npm run build
```

**Replay Verification:**
```bash
python ml/conditional_lstm_vae/scripts/run_25_case_demo.py
```

## Engineering Principles

- Backend remains the single source of truth.
- Layer 1 operates independently of Layer 2.
- Valid safety events must never be suppressed.
- Approved AI model configurations must be preserved.
- Missing and invalid sensor data must be handled explicitly.
- Replay scenarios must remain deterministic.
- Frontend classifications must reflect actual backend responses.

## Project Status

**In Progress — Integration and Verification**

Current focus:
- Three-layer system integration.
- AI model consistency between live and replay pipelines.
- Transformer and motor monitoring.
- ESP32 hardware integration.
- End-to-end backend and frontend validation.

## Project Vision

GridGuard AI aims to transform conventional electrical monitoring into proactive predictive maintenance through engineering intelligence, machine learning, and automated incident management.

**Detect early. Predict failures. Improve reliability.**
