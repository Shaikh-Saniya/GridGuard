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

| Layer | Module | Responsibility |
|---|---|---|
| Layer 1 | Rule-Based Detection | Detects engineering threshold violations. |
| Layer 2 | AI Anomaly Detection | Identifies unusual operating patterns using LSTM-VAE. |
| Layer 3 | Incident Intelligence | Correlates events and manages incident lifecycles. |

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
