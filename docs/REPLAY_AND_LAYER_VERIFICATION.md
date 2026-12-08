# Replay & Three-Layer Verification

Date: 2026-12-08 · Backend: `uvicorn app.main:app` on 127.0.0.1:8010 (also 8000 for UI) · Env: development

## 1. What changed

- **Frozen PyTorch Layer 2 is the single authoritative AI model** (live telemetry AND replay). Threshold is frozen at `1.2131887987199024` (`ml/conditional_lstm_vae/artifacts/evaluation/selected_threshold.json`). No model, scaler, threshold or case-reading artifact was modified.
- `backend/app/ml/frozen_layer2.py`: added `evaluate_frozen_layer2_bootstrap` — cold-start scoring of a single reading against the last 95 rows of the approved CASE-01 normal baseline (`validation.csv`, `2019-12-01T02:00:00`–`2019-12-05T09:00:00`) using the unchanged frozen model/scaler/threshold. Used only while the device buffer is warming up (<96 readings). Added `reset_frozen_layer2_device`.
- `backend/app/ml/frozen_summary.py` (new): `summarize_frozen_layer2` translates the frozen Layer 2 output into the legacy live-summary contract (`_calculate_scores` → health/risk/status) and exports `FROZEN_THRESHOLD`.
- `telemetry/service.py`: live pipeline now calls the frozen runtime (+ bootstrap when warming up); `get_ml_service()` removed.
- `anomaly/router.py`, `dashboard/router.py`, `maintenance/router.py`: read the latest persisted `AnomalyResult` and derive health/risk via `_calculate_scores`; `get_ml_service()` removed from all three (grep shows zero callers left in `app/`).
- `anomaly/repository.py`: added `latest_for`.
- Duplicate batch runner `POST /transformer/demo/run` removed → returns **404**; `GET /transformer/demo/cases` returns `replay_supported: true`, `source: ARCHIVED_DEMO_REPORT`, 25 cases. Frontend `TransformerDemo.jsx`/`api.js` cleaned; contract test updated (4 passed).
- Replay remains the single engine (`backend/app/modules/replay/`); Layer 1 thresholds and Layer 3 incident logic untouched.
- Frontend `ActiveReplayContext.jsx`: health/risk/thermal/Layer-2 headline values come only from the backend `/replay/active` snapshot; `calcHealthFromL2`/`calcThermalStress` deleted. Chart series are event-derived only. TopBar banner: `Replay: {case_id} — {current_index}/{total_readings}`; last completed run stays visible after completion (Stop no longer clears results).

## 2. curl A / B / C (frozen Layer 2, live telemetry)

**A — normal** `POST /api/v1/telemetry` `CURL-A` temp 33 (ambient 28), current 200, voltage 230 → `GET /api/v1/anomaly?transformer_id=CURL-A`:

```
anomaly_score: 0.2433, reconstruction_error: 0.8432340133968592,
threshold: 1.2131887987199024, is_anomaly: false, status: NORMAL,
health_score: 75.7, risk_category: LOW
"explanation": "Frozen 5-feature LSTM-VAE reconstruction error 0.8432 (threshold 1.2132, ratio 0.70). Dominant signal: Ambient Temperature."
"model_status": "Frozen phase2_selected LSTM-VAE (live)"
```

**B — anomalous** `CURL-B` temp 73 (ambient 28), current 600, voltage 230 → `GET /api/v1/anomaly?transformer_id=CURL-B`:

```
anomaly_score: 0.7876, reconstruction_error: 2.295553777608153,
threshold: 1.2131887987199024, is_anomaly: true, status: "ANOMALY DETECTED",
health_score: 21.2, risk_category: CRITICAL
"explanation": "... error 2.2956 (threshold 1.2132, ratio 1.89). Dominant signal: Temperature Rise."
```

**C — repeat B** `CURL-C` same values → identical result: `is_anomaly: true`, error `2.295553777608153`, health `21.2`, `CRITICAL`.

Dashboard/maintenance agree: `CURL-A` health 75.7 / LOW / `is_anomaly=false`; `CURL-B` health 21.2 / CRITICAL / `is_anomaly=true`. Replay CASE-01 (same baseline segment) shows L2 score `0.8338409898332623` < threshold, health 75.9, risk LOW — consistent with A.

## 3. Layer 1 / Layer 3 linkage (no logic changes)

- **L1 → L3**: CASE-06 alert `rule_id: L1_OTI_WARNING, source: layer1` → incident `INC-870563BC9B217F2D28C885C2, unified_severity_origin: LAYER1_AUTHORITY, linked_source: true`.
- **L2 → L3**: CASE-11 `overall_score 1.3026 > 1.2132, event_state: event_exceedance, event_id: L2-E001` → incident `INC-A319AE421BC657A39CD4E89E, unified_severity: WARNING, unified_severity_origin: LAYER3_DEFAULT`.
- **Severity precedence**: CASE-16 L1 critical + L2 warning merge → `unified_severity: CRITICAL, origin: LAYER1_AUTHORITY, critical_episode_count: 1` (L1 authority wins).
- **No duplicates**: CASE-16 incident `INC-B2E338C959ADA1ED22457637` appears across 118 replay ticks with exactly **1** `created_incident` flag; CASE-06 key `INC-870563BC9B217F2D28C885C2` across 103 ticks, 1 create. Re-ingest updates, never duplicates.

## 4. 25-case replay summary

Full table: `reports/25_case_results.csv` (25 rows, all `COMPLETED`). Pre-registered pass conditions were written before evaluating results.

| Group | Result |
|---|---|
| Normal 01–05 | **5/5 pass** — 0 L1, 0 L2 confirmed, 0 incidents, health 75.9 ≥ 70 |
| Safety 06–10 | **5/5 pass** — ≥1 L1 alert + ≥1 incident each (health 1.7–55.0, risk HIGH/CRITICAL) |
| AI 11–15 | 11, 12 pass (L2 event + incident); 13 pass (negative control, 0 incidents); 14, 15 `invalid_expectation` — state-only segments, anomaly not observable in sensor replay |
| Management 16–20 | 16, 18 pass; **17, 19 fail** (0 incidents); **20 fail** (observed severity WARNING, expected CRITICAL) |
| Data-quality 21–25 | 23, 25 pass; 21, 22, 24 `invalid_expectation` (expected DQ state not observable in replay data — classified, not failed) |

Totals: **18 pass · 3 fail · 4 invalid_expectation**. Failures/invalids are reported verbatim in the `failure_reason` column; no status was hardcoded.

## 5. Frontend consistency (opened in browser, `localhost:3000`)

CASE-01 completed (`tr_replay_c73223f3002e`, 413/413). All Transformer pages show the banner **`Replay: CASE-01 — 413/413`** and keep results after completion:

- `/transformer/dashboard` — health 75.9/100, `Replay CASE-01 · COMPLETED`, L2 error 0.8338/1.2132, thermal 0.21 Low.
- `/transformer/ai-anomaly` — score 0.833841, threshold 1.2131887987199024, event state normal, 96 snapshots, chart from replay events.
- `/transformer/demo` (Three-Layer Analysis) — `Active replay source: CASE-01 · Run tr_replay_c73223f3002e · COMPLETED · 413/413 readings`.
- `/transformer/predictive-health` — Replay CASE-01, health 76/100, risk Low.
- `/transformer/thermal-climate` — stress 0.21 Low, ambient 24 °C, oil 23 °C from snapshot.
- `/transformer/simulation` (ReplayControlPanel) reads the same `/replay/active` + run status.

**Build/lint**: `npm run build` ✅ (vite 8.3.1, 2504 modules). `npm run lint` (oxlint) exits 0 with warnings only — `set-state-in-effect` (Dashboard, AIAnomalyDetection, ThermalStress, AlertsReports, TransformerDemo, LiveMonitoring, ElNinoMonitor, motor/Monitor, AuthContext), `only-export-components` (AuthContext, SampleDataContext, TransformerContext, ActiveReplayContext), `exhaustive-deps` (TransformerContext, motor/Monitor, LiveMonitoring), `no-unused-vars` (AlertRow `Info`, ElNinoMonitor icons), `preserve-manual-memoization` (ActiveReplayContext derived memo).

## 6. Remaining limits

- **CASE-17/19/20 fail**: the replay segments for these Layer-3 management scenarios do not reproduce the archived single-run behaviour (17/19 create no incident in sensor replay; 20 stays WARNING because `L1_OTI_WARNING` fires at warning, not critical, in this segment). Layer 3 logic was not modified — this is recorded as observed output.
- **CASE-14/15/21/22/24 `invalid_expectation`**: their expected event/DQ states are state-only and not observable in sensor replay output.
- **Cold-start bootstrap** scores single live readings against the approved normal window; per-device sequences still need 96 readings before the stateful runtime takes over (`WARMING_UP` → ready).
- Replay CASE-01 after all 25 cases ends the DB clean: `run tr_replay_ca1c1a2ad9bb, COMPLETED 413/413, health 75.9, risk LOW, L2 0.8338/normal`.
- **Operational note**: run only ONE backend instance against the SQLite DB. Two app instances (e.g. 8000 + 8010) each run a stale-heartbeat watchdog and will mark each other's running replays `FAILED(worker_lost)` (observed when a UI-started run on 8000 coexisted with a curl-started run on 8010). The verification above is valid with the single instance on port 8000.
