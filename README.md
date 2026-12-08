# GridGuard AI

### AI-Based Predictive Maintenance for Electrical Infrastructure Under El Niño-Induced Thermal Stress

GridGuard AI is an intelligent predictive maintenance platform designed to monitor electrical infrastructure, identify abnormal operating conditions, and detect potential equipment failures before they occur.

The platform combines deterministic engineering rules, machine learning-based anomaly detection, and intelligent incident management to provide a unified monitoring solution for transformers and motors.

---

## 1. Project Overview

GridGuard AI follows a modular three-layer architecture that processes real-time sensor telemetry and converts it into actionable maintenance insights.

### Core Capabilities

- Real-time transformer and motor monitoring.
- Engineering-based safety and threshold detection.
- LSTM-VAE-based anomaly detection.
- Intelligent event correlation and incident management.
- Equipment health and risk monitoring.
- ESP32-based IoT telemetry integration.
- Historical monitoring and replay-based verification.
- Centralized React dashboard.

## 2. Technology Stack

| Category | Technology |
|---|---|
| Frontend | React, Vite |
| Backend | Python, FastAPI |
| Machine Learning | PyTorch, LSTM-VAE |
| Hardware Controller | ESP32 |
| Temperature Sensors | DHT22, DS18B20 |
| Electrical Monitoring | INA219 |
| Vibration Monitoring | SW-420 |
| Communication | REST API |
| Testing | Pytest, Replay Testing |

---

## 3. System Architecture

GridGuard AI processes telemetry through three independent detection and management layers.

### Architecture Overview

```text
              SENSOR / TELEMETRY INPUT
                         |
                 FASTAPI BACKEND
                         |
               TELEMETRY VALIDATION
                         |
              +----------+----------+
              |                     |
           LAYER 1               LAYER 2
        RULE-BASED ENGINE      AI DETECTION ENGINE
              |                     |
         Safety Events          Anomaly Scores
              |                     |
              +----------+----------+
                         |
                      LAYER 3
               INCIDENT INTELLIGENCE
                         |
              +----------+----------+
              |          |          |
          Correlation  Severity  Lifecycle
              |          |          |
              +----------+----------+
                         |
                   DATABASE / API
                         |
                  REACT DASHBOARD
                         |
             Health / Alerts / Trends
```

### Data Processing Flow

1. Sensors or replay datasets generate telemetry.
2. FastAPI validates incoming data.
3. Layer 1 evaluates engineering safety rules.
4. Layer 2 evaluates telemetry using the approved ML model.
5. Layer 3 correlates detection events and manages incidents.
6. Results are stored and exposed through API endpoints.
7. The frontend displays backend-authoritative information.

---

## 4. Layer 1 — Rule-Based Detection

### Purpose

Layer 1 identifies known engineering and operational safety conditions using deterministic threshold-based rules.

It operates independently of the machine learning system, ensuring that safety monitoring remains functional even if Layer 2 becomes unavailable.

### Monitored Parameters

- ATI — Ambient Temperature Indicator.
- OTI — Oil Temperature Indicator.
- DIFF — Temperature Difference.
- Current.
- Voltage.

### Configured Thresholds

| Parameter | Entry Threshold | Exit Threshold |
|---|---:|---:|
| ATI | 42 | 39 |
| OTI | 45 | 42 |
| DIFF | 8 | 6 |
| CURRENT | 150 | 135 |
| VOLTAGE_LOW | Below 220 | 223 |
| VOLTAGE_HIGH | Above 260 | 257 |

**Critical OTI handling:** Entry at 50 and downgrade at 47.

### Temperature Difference

The temperature difference is calculated as:

\[
DIFF = OTI - ATI
\]

For example, if ATI is 35 and OTI is 46:

\[
DIFF = 46 - 35 = 11
\]

This exceeds the configured entry threshold of 8.

### Persistence and Hysteresis

| Configuration | Value |
|---|---:|
| Consecutive samples to enter | 3 |
| Consecutive samples to exit | 2 |
| Stale-data timeout | 21,600 seconds |

These mechanisms prevent unnecessary alert switching and ensure that detections are based on persistent conditions.

---

## 5. Layer 2 — AI Anomaly Detection

### Purpose

Layer 2 identifies unusual operating patterns that may not be captured by conventional threshold-based monitoring.

It uses a frozen LSTM Variational Autoencoder (LSTM-VAE) model to evaluate sequential telemetry and identify abnormal behavior through reconstruction error.

### Model Configuration

| Parameter | Configuration |
|---|---|
| Model Architecture | LSTM-VAE |
| Runtime | PyTorch (replay inference) |
| Input Window | 96 observations |
| Feature Count | 5 |
| Replay Threshold | 1.2131887987199024 |

### Model Processing

The model evaluates a sequence of 96 observations containing five ordered features.

\[
X \in \mathbb{R}^{96 \times 5}
\]

The model reconstructs the input sequence and calculates reconstruction error.

\[
MSE = \frac{1}{N}\sum_{i=1}^{N}(x_i-\hat{x}_i)^2
\]

An anomaly is identified when the reconstruction score exceeds the configured threshold, subject to the authoritative inference implementation.

### Model Integrity

The following must remain consistent with the approved model artifacts:

- Model architecture and weights.
- Feature ordering.
- Input preprocessing.
- Scaler parameters.
- Observation window.
- Reconstruction scoring method.
- Anomaly threshold.

The live TensorFlow and replay PyTorch paths have previously shown different configurations. Their compatibility must be verified before claiming identical inference behavior.

---

## 6. Layer 3 — Incident Intelligence

### Purpose

Layer 3 converts detection events from Layer 1 and Layer 2 into structured operational incidents.

### Primary Responsibilities

**Event Correlation**
- Receives events from both detection layers.
- Associates related events with the correct equipment.
- Preserves event source information.

**Deduplication**
- Prevents repeated detections from generating unlimited duplicate incidents.
- Preserves historical event records.
- Maintains event-to-incident relationships.

**Severity Management**

The established severity precedence is:

`TRIP > ALARM > WARNING > NORMAL`

**Incident Lifecycle**

1. Detection.
2. Event association.
3. Incident creation.
4. Severity assignment.
5. Active incident monitoring.
6. Recovery evaluation.
7. Incident closure.

Recovery must be determined using actual recovery conditions rather than simply the disappearance of an incoming event.

---

## 7. Transformer and Motor Monitoring

GridGuard AI supports two equipment monitoring workflows.

### Transformer Monitoring

The transformer monitoring pipeline evaluates:

- Ambient temperature.
- Oil temperature.
- Temperature difference.
- Current.
- Voltage.
- AI-based operating anomalies.

The three detection layers work together to identify safety violations, abnormal patterns, and operational incidents.

### Motor Monitoring

The motor monitoring system collects real-time telemetry through an ESP32 controller.

**Hardware Components**

| Component | Purpose |
|---|---|
| ESP32 | Main controller |
| DHT22 | Ambient temperature and humidity |
| DS18B20 | Motor surface temperature |
| INA219 | Voltage, current, and power |
| SW-420 | Vibration detection |
| JGB37-3530 | 12V DC geared motor |

### GPIO Configuration

| Component | GPIO |
|---|---:|
| DHT22 | 27 |
| DS18B20 | 4 |
| INA219 SDA | 21 |
| INA219 SCL | 22 |
| SW-420 | 26 |
| Green LED | 25 |
| Red LED | 33 |

### Telemetry Measurements

- Ambient temperature and humidity.
- Motor surface temperature.
- Voltage and current.
- Electrical power.
- Vibration pulse count.

Electrical power is calculated using:

\[
P = V \times I
\]

When current is measured in milliamperes:

\[
P(W)=V(V)\times\frac{I(mA)}{1000}
\]

The current hardware does not have independent motor-running feedback. Therefore, motor state must remain `UNKNOWN` unless a verified feedback source is available.

### Hardware Communication

The motor telemetry endpoint is:

```http
POST /api/v1/motor/ingest
```

The ESP32 communicates with the backend using its LAN IPv4 address and the configured backend port.

---

## 8. Replay Testing and Validation

The project includes 25 predefined replay scenarios to validate the detection pipeline and incident-management behavior.

### Scenario Classification

| Case Range | Category | Objective |
|---|---|---|
| CASE-01 – CASE-05 | Normal | Validate normal operation |
| CASE-06 – CASE-10 | Safety | Validate rule-based detections |
| CASE-11 – CASE-15 | AI | Validate anomaly detection |
| CASE-16 – CASE-20 | Management | Validate incident handling |
| CASE-21 – CASE-25 | Data Quality | Validate missing and invalid data |

### Replay Dataset

```text
baseline_precheck/
    phase6_25_case_demo.json
```

### Execute Replay

From the backend directory:

```bash
python ml/conditional_lstm_vae/scripts/run_25_case_demo.py
```

### Replay API

```http
GET /api/v1/replay/{run_id}/events?after_seq=N
```

Replay validation includes:

- Input and timestamp integrity.
- Equipment identification.
- Layer 1 rule evaluation.
- Layer 2 model inference.
- Layer 3 incident processing.
- Severity and recovery.
- API response validation.
- Frontend consistency.

All 25 predefined cases must retain their original values, timestamps, and ordering.

---

## 9. API Documentation

The backend uses FastAPI to expose application endpoints and API documentation.

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/v1/motor/ingest` | POST | Receive motor telemetry |
| `/api/v1/replay/{run_id}/events?after_seq=N` | GET | Retrieve replay events |
| `/docs` | GET | Interactive API documentation |
| `/openapi.json` | GET | OpenAPI specification |

Local documentation:

```text
http://127.0.0.1:8010/docs
http://127.0.0.1:8010/openapi.json
```

Refer to the actual OpenAPI specification for authentication requirements, request models, and response schemas.

---

## 10. Project Setup

### Prerequisites

- Python
- Node.js and npm
- Git
- Arduino IDE
- ESP32 board package

### Clone Repository

```bash
git clone <YOUR_REPOSITORY_URL>
cd Grid-Guard-Ai-main
```

### Backend Setup

```bash
cd backend

python -m venv .venv

# Windows
.venv\Scripts\activate

python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Start Backend

Using the configured FastAPI application entry point:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

### Frontend Setup

Open another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open the local URL provided by Vite, commonly:

```text
http://localhost:5173
```

Use the actual application entry point and package scripts defined in the repository.

---

## 11. Testing and Verification

### Backend Tests

```bash
python -m pytest tests -v
```

### Focused Motor Tests

```bash
python -m pytest tests/motor tests/iot -v
```

### Frontend Build

```bash
npm run build
```

### Replay Verification

```bash
python ml/conditional_lstm_vae/scripts/run_25_case_demo.py
```

### Verification Checklist

**Layer 1**
- [ ] Rule thresholds and recovery thresholds.
- [ ] Persistence and hysteresis.
- [ ] Critical OTI handling.
- [ ] Missing and stale data handling.
- [ ] Independent operation.

**Layer 2**
- [ ] Approved model artifacts.
- [ ] Correct feature order and scaler.
- [ ] 96-observation input window.
- [ ] Correct reconstruction scoring.
- [ ] Approved anomaly threshold.

**Layer 3**
- [ ] Event correlation and deduplication.
- [ ] Severity precedence.
- [ ] Recovery and incident closure.
- [ ] Historical event preservation.

**Hardware**
- [ ] ESP32 Wi-Fi connectivity.
- [ ] Sensor readings.
- [ ] Telemetry transmission.
- [ ] Backend response parsing.
- [ ] LED classification behavior.

---

## 12. Engineering Principles

The following principles guide system development and integration:

1. **Backend Authority:** The backend remains the single source of truth for anomaly classification, health, severity, and incidents.
2. **Layer Independence:** Layer 1 must operate independently of Layer 2.
3. **Safety Preservation:** Layer 3 must never suppress valid Layer 1 safety events.
4. **Model Integrity:** Approved model artifacts and configurations must remain unchanged during integration fixes.
5. **Data Integrity:** Missing, stale, and invalid readings must be handled explicitly.
6. **Replay Consistency:** All replay consumers must use the same authoritative replay session.
7. **Incident Integrity:** Maintain event history and prevent duplicate active incidents.
8. **Frontend Consistency:** Display actual backend results without independently generating classifications.
9. **Verification:** Successful compilation alone does not establish correct system behavior.

---

## 13. Current Project Status

**Status: In Progress — Integration and Verification**

The following areas require continued verification:

| Area | Verification Required |
|---|---|
| Transformer | End-to-end Layer 1, Layer 2, and Layer 3 integration |
| AI Model | Consistency between live and replay inference |
| Replay | Shared replay state and deterministic execution |
| Frontend | Consistent backend-authoritative dashboard data |
| Motor | Health calculations and telemetry processing |
| Hardware | Physical ESP32 and sensor integration |

These items represent outstanding verification areas, not confirmed completed functionality.

---

## 14. Development Roadmap

### Phase 1 — Transformer Integration
- Verify rule-based detection.
- Validate frozen AI model inference.
- Integrate incident intelligence.
- Validate all 25 replay scenarios.
- Verify dashboard consistency.

### Phase 2 — Motor Integration
- Validate ESP32 telemetry.
- Integrate motor safety rules.
- Verify motor AI inference.
- Validate health calculations.
- Integrate incident management.

### Phase 3 — System Verification
- Validate Transformer and Motor independently.
- Verify API contracts and database persistence.
- Test live telemetry and replay separation.
- Perform frontend regression testing.
- Complete physical hardware testing.

---

## 15. Project Completion Criteria

GridGuard AI will be considered fully verified when:

- All three detection layers operate correctly.
- The approved AI model is integrated and validated.
- All 25 replay scenarios produce independently verified results.
- Transformer and Motor monitoring work independently.
- Incident management and recovery function correctly.
- Live hardware telemetry reaches the backend.
- Frontend information matches backend responses.
- Backend and frontend tests pass.
- Physical hardware integration is verified.
- No unresolved critical integration issues remain.

---

## 16. Project Vision

GridGuard AI aims to improve the reliability and safety of electrical infrastructure through intelligent monitoring and predictive maintenance.

By combining engineering-based safety detection, machine learning, and automated incident intelligence, the platform moves beyond conventional monitoring toward proactive equipment failure prevention.

**Detect abnormal conditions. Predict potential failures. Improve infrastructure reliability.**
