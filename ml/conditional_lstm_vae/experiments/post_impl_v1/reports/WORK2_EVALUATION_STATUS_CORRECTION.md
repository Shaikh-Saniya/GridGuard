# Work 2 — Evaluation-status correction

**Original result is preserved verbatim and is not edited.**
The immutable source is `ml/conditional_lstm_vae/artifacts/reports/phase4/phase4_evaluation_report.json`
(SHA-256 `510b8f6a8ea08808846125e59f78e1c58e0f64fb16562c183a862a8ba20f03a9`).
The exact `synthetic_injection` object (29 scenarios, 0 detected) is copied unchanged into
`work2_evaluation_status_correction.json`.

## Corrected interpretation: `NOT_EVALUABLE_SATURATED`

The recorded **0/29 must not be reported as a 0% fault-detection rate**. It is not evaluable
for new-event detection because every injection point fell inside an already-open event.

Evidence from the frozen event layer on the test partition:

| Quantity | Value |
|---|---|
| Test endpoints | 452 |
| Strictly normal endpoints | 10 |
| Pending-exceedance endpoints | 4 |
| Endpoints inside confirmed events | 438 |
| Confirmed events | 4 |
| Injected scenarios | 29 |
| Scenarios inside a pre-existing event | 29 |
| Test exceedance rate | 48.9% |
| Calibration exceedance rate | 2.65% |

Reasons the result is not evaluable:

1. The provisional P97.5 threshold transfers poorly to the March–April test period
   (48.9% test exceedance versus 2.65% calibration).
2. The event layer saturates: 438/452 endpoints lie inside confirmed events, leaving only
   10 strictly normal and 4 pending endpoints.
3. No injection could therefore create or fail to create a new event.
4. Score-level uplift remains valid sensitivity evidence and is reported separately by
   fault-injection protocol v2.

The test set has already been inspected and is **not** described as untouched. The frozen
threshold remains provisional and was not retuned after observing test results.

## Implementation verification vs performance evidence

Every report separates these two axes:

* **Implementation verification** — code/schema correctness, unit/integration tests,
  determinism, persistence, API/runtime behaviour, regression compatibility.
* **Performance evidence** — score distributions, threshold exceedance, injection response,
  detection delay, false-alarm behaviour, seasonal/regime transfer, feature sensitivity,
  reliability behaviour.

A passing implementation test does **not** establish successful anomaly detection.
A failed performance criterion remains **FAILED**. An unmeasurable criterion is marked
**NOT_EVALUABLE** or **INSUFFICIENT_EVIDENCE**.
