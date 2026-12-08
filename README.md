# GridGuard AI
## AI-Based Predictive Maintenance for Power Grid Infrastructure Under El Niño-Induced Thermal Stress

**Project:** GridGuard AI  
**System:** Transformer and Motor Predictive Maintenance  
**Architecture:** Three-Layer Detection and Incident Management  
**Backend:** FastAPI  
**Frontend:** React + Vite  
**Hardware:** ESP32-based motor telemetry  
**Status:** In Progress — implementation and integration verification required

---

# 1. Project Overview

GridGuard AI is an intelligent predictive maintenance platform designed to monitor electrical infrastructure and identify abnormal operating conditions before they develop into equipment failures.

The platform combines:

- Rule-based monitoring for engineering safety limits.
- Machine-learning-based anomaly detection.
- Incident correlation and lifecycle management.
- Live sensor telemetry.
- Historical data and replay-based verification.
- A centralized dashboard for monitoring equipment health.

The system follows a three-layer architecture:

| Layer | Name | Primary Responsibility |
|---|---|---|
| Layer 1 | Rule-Based Detection | Detect engineering limit violations and safety conditions. |
| Layer 2 | AI Anomaly Detection | Detect abnormal patterns using the frozen ML model. |
| Layer 3 | Incident Intelligence | Combine detection events and manage incident lifecycle. |

The three layers must remain logically independent. Layer 3 coordinates their outputs; it must not silently suppress a valid Layer 1 safety event.

---

# 2. System Architecture

```text
                    SENSOR / TELEMETRY INPUT
                              |
               +--------------+--------------+
               |                             |
        Transformer Data                Motor Data
               |                             |
               +--------------+--------------+
                              |
                       FASTAPI BACKEND
                              |
                   TELEMETRY VALIDATION
                              |
                 +------------+------------+
                 |                         |
              LAYER 1                   LAYER 2
          RULE-BASED ENGINE          AI DETECTION ENGINE
                 |                         |
          Safety Events              Anomaly Scores
                 |                         |
                 +------------+------------+
                              |
                           LAYER 3
                     INCIDENT INTELLIGENCE
                              |
               +--------------+--------------+
               |              |              |
           Correlation     Severity       Lifecycle
               |              |              |
               +--------------+--------------+
                              |
                     DATABASE / API
                              |
                      REACT DASHBOARD
                              |
              Alerts / Health / Trends / Replay
```

## 2.1 Data flow

1. Sensors or replay data produce telemetry.
2. The backend validates the incoming data.
3. Layer 1 evaluates configured engineering rules.
4. Layer 2 evaluates the model's anomaly score.
5. Layer 3 processes detection events and manages incidents.
6. Results are persisted and exposed through API endpoints.
7. The frontend displays the backend's actual results.

**Important:** The frontend must not independently invent anomaly classifications, health scores, incident severity, or equipment status.

---

# 3. Layer 1 — Rule-Based Detection

## 3.1 Purpose

Layer 1 is responsible for detecting known engineering and operational safety conditions using deterministic rules.

It must work independently of the AI model.

A model failure, missing model, or Layer 2 timeout must not disable Layer 1 safety detection.

## 3.2 Monitored parameters

The Transformer rules include:

- ATI — Ambient Temperature Indicator.
- OTI — Oil Temperature Indicator.
- Temperature difference (DIFF).
- Current.
- Voltage.

The exact mapping between telemetry field names and ATI/OTI must follow the backend's actual sensor schema.

## 3.3 Configured thresholds

The following threshold configuration was established in the project audit.

| Rule | Entry threshold | Exit threshold |
|---|---:|---:|
| ATI | 42 | 39 |
| OTI | 45 | 42 |
| DIFF | 8 | 6 |
| CURRENT | 150 | 135 |
| VOLTAGE_LOW | Below 220 | Recovery at 223 |
| VOLTAGE_HIGH | Above 260 | Recovery at 257 |

Additional OTI critical handling:

| Condition | Threshold |
|---|---:|
| OTI critical entry | 50 |
| OTI critical downgrade | 47 |

These values must be treated as the configured project thresholds, not universal electrical engineering standards.

## 3.4 Temperature difference formula

The temperature difference is:

\[
DIFF = OTI - ATI
\]

For example:

- ATI = 35
- OTI = 46

\[
DIFF = 46 - 35 = 11
\]

The configured DIFF entry threshold is 8.

Therefore, this value crosses the configured entry threshold.

The actual event transition and persistence behavior must still be applied by the Layer 1 rule engine.

## 3.5 Persistence and hysteresis

Layer 1 uses persistence and hysteresis to prevent alerts from rapidly switching on and off.

Configured values:

| Parameter | Value |
|---|---:|
| Consecutive samples to enter | 3 |
| Consecutive samples to exit | 2 |
| Stale-data timeout | 21,600 seconds |

The persistence configuration means:

- A rule requires three consecutive qualifying samples to enter its active state.
- An active rule requires two consecutive recovery samples to exit.
- The entry and exit thresholds are different to prevent threshold oscillation.
- Data older than the configured stale timeout must not be treated as fresh telemetry.

Do not replace these rules with a single threshold comparison in the frontend.

## 3.6 Layer 1 requirements

- Evaluate every configured rule independently.
- Preserve rule-specific thresholds.
- Preserve consecutive-sample counters.
- Apply entry and exit hysteresis.
- Handle missing and stale data explicitly.
- Preserve critical OTI handling.
- Generate deterministic events.
- Continue operating if Layer 2 is unavailable.
- Do not let Layer 3 erase a valid safety event.

---

# 4. Layer 2 — AI Anomaly Detection

## 4.1 Purpose

Layer 2 identifies unusual operating patterns that may not be captured by fixed engineering thresholds.

It uses the project's frozen PyTorch LSTM-VAE model for the replay inference path.

The model must be treated as a fixed artifact during integration and verification.

## 4.2 Model configuration

| Parameter | Configured value |
|---|---|
| Model family | LSTM-VAE |
| Runtime used by replay | PyTorch |
| Input window | 96 observations |
| Feature count | 5 |
| Threshold | 1.2131887987199024 |

The exact five-feature order, scaler parameters, model weights, and preprocessing configuration must be loaded from the project's authoritative model artifacts.

They must not be recreated or guessed in this README or in application code.

## 4.3 Input window

The model evaluates a sequence of 96 observations.

Conceptually:

\[
X \in \mathbb{R}^{96 \times 5}
\]

Where:

- 96 represents the observation window.
- 5 represents the ordered model features.

The exact feature order must remain identical to training.

Changing feature order changes the meaning of the model input and can invalidate inference.

## 4.4 Reconstruction error

The reconstruction error is calculated from the difference between the input and reconstructed values.

A general mean squared reconstruction error is:

\[
MSE =
\frac{1}{N}
\sum_{i=1}^{N}
(x_i-\hat{x}_i)^2
\]

Where:

- \(x_i\) is the original input.
- \(\hat{x}_i\) is the reconstructed output.
- \(N\) is the number of evaluated elements.

The production implementation must use the exact scoring procedure defined by the frozen model.

## 4.5 Anomaly decision

The configured replay threshold is:

\[
Threshold = 1.2131887987199024
\]

The general decision is:

\[
Anomaly =
\begin{cases}
True, & Score > Threshold\\
False, & Score \leq Threshold
\end{cases}
\]

The actual comparison operator and any additional persistence logic must match the authoritative inference implementation.

## 4.6 Model integrity requirements

The following must remain unchanged unless a separately approved model-training task is undertaken:

- Model architecture.
- Model weights.
- Feature order.
- Feature preprocessing.
- Scaler.
- Input window size.
- Anomaly threshold.
- Scoring method.

Do not silently substitute a different model runtime or model artifact.

**Important integration warning:** The project audit identified inconsistent outputs between the live TensorFlow model path and the replay PyTorch model path.

The replay PyTorch threshold is 1.2131887987199024. A separate live TensorFlow path was observed using threshold 0.2432.

These are not interchangeable configurations. The live and replay paths must be reconciled against the approved model before claiming that both use the same production inference behavior.

## 4.7 Layer 2 requirements

- Use the approved frozen model.
- Use the correct feature order.
- Apply the correct scaler.
- Build the correct 96-observation window.
- Use the approved anomaly threshold.
- Handle insufficient data.
- Handle missing and invalid input values.
- Avoid generating fake scores.
- Preserve the actual model output.
- Expose model errors rather than silently substituting mock predictions.

---

# 5. Layer 3 — Incident Intelligence

## 5.1 Purpose

Layer 3 receives detection events from Layer 1 and Layer 2 and coordinates the incident-management process.

It is responsible for converting detection outputs into meaningful operational incidents.

Layer 3 must not replace the underlying detection logic.

## 5.2 Responsibilities

### A. Event correlation

- Receive events from Layer 1.
- Receive anomaly events from Layer 2.
- Associate related events with the same equipment.
- Preserve the source of every event.
- Avoid combining unrelated equipment events.

### B. Deduplication

- Prevent repeated identical detections from generating unlimited duplicate incidents.
- Preserve event history.
- Avoid deleting valid recurring events.
- Maintain the relationship between events and incidents.

### C. Severity authority

The established severity precedence is:

\[
TRIP > ALARM > WARNING > NORMAL
\]

This is the precedence order, not a complete numerical severity formula.

The authoritative severity assignment rules must remain in the backend incident engine.

### D. Incident lifecycle

The incident engine must support:

1. Detection.
2. Event association.
3. Incident creation.
4. Severity assignment.
5. Active incident tracking.
6. Recovery evaluation.
7. Incident closure.

Recovery must be based on actual recovery conditions, not simply on the disappearance of one incoming event.

## 5.3 Layer 3 requirements

- Preserve Layer 1 safety events.
- Preserve Layer 2 anomaly events.
- Maintain source attribution.
- Prevent duplicate active incidents.
- Apply severity precedence consistently.
- Track recovery and closure.
- Preserve incident history.
- Avoid frontend-side incident generation.

The exact correlation window, deduplication key, severity mapping, and closure timers must be taken from the authoritative Layer 3 implementation. They should not be invented or independently redefined.

---

# 6. How the Three Layers Work Together

Example: Transformer temperature increases.

| Stage | Expected responsibility |
|---|---|
| Telemetry | Receive temperature readings. |
| Layer 1 | Evaluate ATI, OTI, and DIFF thresholds. |
| Layer 2 | Evaluate the 96-observation model window. |
| Layer 3 | Associate valid detection events and manage the incident. |
| Backend | Persist the authoritative result. |
| Frontend | Display the returned status, score, severity, and incident. |

Possible outcomes:

- Layer 1 detects a safety violation while Layer 2 remains normal.
- Layer 2 detects an unusual pattern while Layer 1 remains within configured limits.
- Both layers detect an abnormal condition.
- Neither layer detects an abnormal condition.
- One layer is unavailable while the other continues operating.

The architecture must preserve these distinctions.

---

# 7. Replay System — 25 Predefined Cases

## 7.1 Purpose

The replay system is used to verify the complete processing pipeline using a fixed set of 25 predefined cases.

The replay data must remain deterministic.

The replay process must not modify:

- Original case values.
- Scenario definitions.
- Timestamps.
- Case ordering.
- Model weights.
- Model scaler.
- Model threshold.
- Layer 1 rules.
- Layer 3 rules.

## 7.2 Dataset location

```text
baseline_precheck/
    phase6_25_case_demo.json
```

## 7.3 Case grouping

| Case range | Category | Purpose |
|---|---|---|
| CASE-01 to CASE-05 | Normal | Verify normal operation. |
| CASE-06 to CASE-10 | Safety | Verify rule-based safety detections. |
| CASE-11 to CASE-15 | AI | Verify AI anomaly detection. |
| CASE-16 to CASE-20 | Management | Verify incident and management behavior. |
| CASE-21 to CASE-25 | Data Quality | Verify invalid, missing, or poor-quality data handling. |

## 7.4 Replay acceptance criteria

For every case, verify:

- Correct input case.
- Correct timestamp.
- Correct equipment identity.
- Correct Layer 1 evaluation.
- Correct Layer 2 inference.
- Correct Layer 3 processing.
- Correct incident state.
- Correct severity.
- Correct health and risk outputs.
- Correct API response.
- Correct frontend representation.

The expected result must be independently asserted. A replay script completing without an exception does not prove that the results are correct.

## 7.5 Replay command

From the backend directory:

```bash
python ml/conditional_lstm_vae/scripts/run_25_case_demo.py
```

The runner must use the approved 25-case dataset.

Do not introduce a second competing replay generator. All replay consumers must reference the same replay session and case sequence.

## 7.6 Replay API

The established event retrieval endpoint is:

```http
GET /api/v1/replay/{run_id}/events?after_seq=N
```

Example:

```http
GET /api/v1/replay/demo-run-001/events?after_seq=0
```

Do not substitute this with:

```http
/replay/events/{run_id}
```

That is not the established route.

---

# 8. Motor Monitoring and ESP32 Integration

## 8.1 Hardware

The motor monitoring setup uses:

| Component | GPIO / Interface |
|---|---|
| ESP32 | Main controller |
| DHT22 | GPIO 27 |
| DS18B20 | GPIO 4 |
| INA219 SDA | GPIO 21 |
| INA219 SCL | GPIO 22 |
| SW-420 | GPIO 26 |
| Normal LED | GPIO 25 |
| Anomaly LED | GPIO 33 |
| Motor | JGB37-3530 12V DC geared motor |

## 8.2 Sensor measurements

The ESP32 collects:

- Ambient temperature.
- Ambient humidity.
- Motor surface temperature.
- Voltage.
- Current.
- Power.
- Vibration pulse count.

Sampling intervals:

| Measurement | Interval |
|---|---:|
| INA219 | 1 second |
| SW-420 | 1 second |
| Backend telemetry | 1 second |
| DHT22 | 2 seconds |
| DS18B20 | 2 seconds |

## 8.3 Power calculation

Electrical power is:

\[
P = V \times I
\]

Where:

- \(P\) = power in watts.
- \(V\) = voltage in volts.
- \(I\) = current in amperes.

For current measured in milliamperes:

\[
P(W) = V(V)\times\frac{I(mA)}{1000}
\]

The INA219 library also provides measured power. Use the approved backend/hardware measurement path consistently.

## 8.4 Motor state

The current hardware does not have an independent motor-running feedback sensor.

Therefore:

```json
{
  "motor_state": "UNKNOWN"
}
```

Do not report ON or OFF without an actual source of motor-state feedback.

## 8.5 LED behavior

| LED | GPIO | Meaning |
|---|---:|---|
| Green | 25 | Backend reports normal. |
| Red | 33 | Backend reports anomaly. |

The ESP32 must follow the backend's returned classification.

It must not independently invent the GridGuard AI anomaly classification.

If the backend response does not contain a recognized classification, both LEDs should remain off.

## 8.6 Arduino libraries

Install these libraries through Arduino IDE Library Manager:

| Library | Author |
|---|---|
| DHT sensor library | Adafruit |
| Adafruit Unified Sensor | Adafruit |
| OneWire | Paul Stoffregen |
| DallasTemperature | Miles Burton |
| Adafruit INA219 | Adafruit |
| ArduinoJson | Benoit Blanchon |

The ESP32 board package is installed separately through Boards Manager.

Required board platform:

```text
esp32 by Espressif Systems
```

Board selection:

```text
DOIT ESP32 DEVKIT V1
```

## 8.7 ESP32 API configuration

The motor ingestion endpoint is:

```http
POST /api/v1/motor/ingest
```

The ESP32 API URL must use the backend computer's LAN IPv4 address and the actual backend port.

Example:

```cpp
const char* API_URL =
  "http://192.168.1.5:8010/api/v1/motor/ingest";
```

The port must match the backend process actually running.

Do not use `127.0.0.1` or `localhost` as the ESP32 destination.

The backend must listen on:

```text
0.0.0.0
```

The device-key authentication requirement must be checked against the actual backend authentication dependency. Do not invent an API key.

---

# 9. API Documentation

FastAPI automatically exposes its OpenAPI documentation when enabled.

Typical local URLs:

```text
http://127.0.0.1:8010/docs
http://127.0.0.1:8010/openapi.json
```

The motor telemetry route:

```http
POST /api/v1/motor/ingest
```

The replay events route:

```http
GET /api/v1/replay/{run_id}/events?after_seq=N
```

The project also contains authentication endpoints. Use the actual OpenAPI specification to verify request and response models before integrating new clients.

Do not assume a successful HTTP response contains an `is_anomaly` or `status` field unless the actual response schema confirms it.

---

# 10. Installation and Environment Setup

## 10.1 Requirements

- Python.
- Node.js and npm.
- Git.
- Arduino IDE.
- ESP32 board package.
- Required Python dependencies.
- Required frontend dependencies.

## 10.2 Clone the repository

```bash
git clone <YOUR_REPOSITORY_URL>
```

Open the project directory:

```bash
cd Grid-Guard-Ai-main
```

If the repository is already downloaded, open its existing root directory instead.

## 10.3 Backend environment

Open a terminal in the backend directory:

```bash
cd backend
```

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it on Windows:

```bash
.venv\Scripts\activate
```

Upgrade pip:

```bash
python -m pip install --upgrade pip
```

Install dependencies:

```bash
pip install -r requirements.txt
```

The actual dependency file in the repository is authoritative.

## 10.4 Backend startup

The project has previously used port 8010 as its active backend port.

Start the backend using the repository's actual FastAPI application import path.

Example, if the application entry point is `app.main:app`:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

If the repository uses another application entry point, use that entry point instead.

Verify:

```text
http://127.0.0.1:8010/docs
```

Do not run against an old backend process on port 8000 while expecting results from the current port 8010 process.

## 10.5 Frontend installation

Open another terminal:

```bash
cd frontend
```

Install dependencies:

```bash
npm install
```

Start the frontend:

```bash
npm run dev
```

Open the URL printed by Vite, commonly:

```text
http://localhost:5173
```

Use the actual frontend directory and scripts defined by the repository's package.json.

---

# 11. Testing and Verification

## 11.1 Focused backend tests

From the backend environment:

```bash
python -m pytest tests/motor tests/iot -v
```

## 11.2 Complete backend tests

```bash
python -m pytest tests -v
```

## 11.3 Frontend build

From the frontend directory:

```bash
npm run build
```

## 11.4 Frontend tests

If the repository defines a test script:

```bash
npm test
```

Use the exact scripts from `package.json`.

## 11.5 Replay verification

From the backend directory:

```bash
python ml/conditional_lstm_vae/scripts/run_25_case_demo.py
```

## 11.6 Verification checklist

### Layer 1

- [ ] All configured rules execute.
- [ ] Entry thresholds are correct.
- [ ] Exit thresholds are correct.
- [ ] Persistence counters work.
- [ ] Hysteresis works.
- [ ] Critical OTI behavior works.
- [ ] Stale data is handled correctly.
- [ ] Layer 1 operates independently.

### Layer 2

- [ ] Correct frozen model is loaded.
- [ ] Correct model runtime is used.
- [ ] Five-feature order is verified.
- [ ] Scaler is verified.
- [ ] 96-observation window is correct.
- [ ] Threshold is correct.
- [ ] Reconstruction score is correct.
- [ ] Missing data is handled.
- [ ] No mock output silently replaces inference.

### Layer 3

- [ ] Layer 1 events are received.
- [ ] Layer 2 events are received.
- [ ] Correlation works.
- [ ] Deduplication works.
- [ ] Severity precedence works.
- [ ] Recovery works.
- [ ] Incident closure works.
- [ ] History is preserved.

### Replay

- [ ] Exactly 25 predefined cases are used.
- [ ] Case order is preserved.
- [ ] Timestamps are preserved.
- [ ] No duplicate replay worker creates competing results.
- [ ] All modules use the same replay session.
- [ ] Expected results are asserted independently.

### Hardware

- [ ] ESP32 connects to Wi-Fi.
- [ ] DHT22 readings are valid.
- [ ] DS18B20 readings are valid.
- [ ] INA219 readings are valid.
- [ ] SW-420 pulse counting works.
- [ ] UTC timestamp is valid.
- [ ] Telemetry reaches the correct backend.
- [ ] Backend response is parsed correctly.
- [ ] LEDs follow backend classification.

---

# 12. Important Engineering Rules

The following rules are mandatory for project maintenance.

1. **Backend authority:** The backend is the source of truth for anomaly classification, equipment health, severity, and incidents.

2. **Layer independence:** Layer 1 must operate independently of Layer 2.

3. **Safety preservation:** Layer 3 must not suppress valid Layer 1 safety events.

4. **Frozen model:** Do not change the approved Layer 2 model, weights, scaler, feature order, window, or threshold during integration fixes.

5. **No fabricated values:** Do not replace missing sensor readings or failed model outputs with invented values.

6. **No silent fallback:** Do not silently switch between mock and production inference.

7. **Replay integrity:** Preserve all 25 predefined replay cases and their original sequence and values.

8. **Single replay session:** All replay-dependent modules must consume the same session.

9. **Incident integrity:** Do not generate duplicate active incidents for the same underlying condition.

10. **Frontend consistency:** All frontend pages must display the same backend-authoritative state.

11. **Data quality:** Missing, stale, invalid, and disconnected sensor readings must remain distinguishable.

12. **Verification:** A successful build is not proof of correct detection logic. Validate actual Layer 1, Layer 2, and Layer 3 outputs.

---

# 13. Known Integration Risks

The project audit identified areas requiring verification before declaring the system production-ready.

| Area | Known concern | Required action |
|---|---|---|
| Transformer live pipeline | Layer 1–3 runtime integration was partially disconnected. | Verify actual end-to-end execution. |
| Layer 2 | Different live and replay model configurations were observed. | Reconcile approved model artifacts and runtime. |
| Replay | Replay runner was isolated from the live telemetry path. | Verify one authoritative replay session. |
| Frontend | Multiple dashboard paths need consistent replay state. | Verify shared ActiveReplayContext. |
| Motor | Some baseline and health calculations remained incomplete. | Verify against actual motor implementation. |
| Hardware | API and sensor integration require physical testing. | Verify on ESP32 hardware. |

These are verification requirements, not claims that the issues have already been fixed.

---

# 14. Development Workflow

Recommended order for implementation and debugging:

### Part 1 — Transformer

- Verify Layer 1 rules.
- Verify the frozen Layer 2 model.
- Verify Layer 3 incident handling.
- Verify telemetry integration.
- Verify all 25 replay cases.
- Verify frontend consistency.

### Part 2 — Motor

- Verify motor telemetry.
- Verify Layer 1 motor rules.
- Verify motor AI inference.
- Verify health calculations.
- Verify incident integration.
- Verify motor dashboard consistency.

### Part 3 — Complete System Verification

- Verify Transformer and Motor independently.
- Verify shared backend behavior.
- Verify replay and live telemetry separation.
- Verify API contracts.
- Verify database persistence.
- Verify frontend pages.
- Run regression tests.
- Verify ESP32 hardware communication.

---

# 15. Project Completion Criteria

GridGuard AI should only be considered fully verified when:

- All three layers execute in the actual runtime.
- Layer 1 independently evaluates engineering rules.
- Layer 2 uses the approved frozen model.
- Layer 3 correctly manages incidents.
- All 25 replay cases produce verified outputs.
- Replay state remains consistent across modules.
- Live telemetry reaches the backend.
- Transformer and Motor processing are independently verified.
- Frontend values match backend responses.
- Backend and frontend tests pass.
- Hardware integration has been physically tested.
- No unresolved critical integration errors remain.

---

# 16. Final Project Principle

GridGuard AI is not just a dashboard displaying sensor values.

It is a three-layer predictive maintenance system in which:

- **Layer 1 protects against known engineering limit violations.**
- **Layer 2 identifies unusual patterns using machine learning.**
- **Layer 3 converts detection events into managed operational incidents.**

The correctness of the system depends on preserving the independence of these layers, using the approved model artifacts, maintaining deterministic replay, and ensuring that the backend remains the single source of truth.

**Never declare a layer complete based only on successful compilation or a passing isolated test. Verify the actual end-to-end behavior.**
