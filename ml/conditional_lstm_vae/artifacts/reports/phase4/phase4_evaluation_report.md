# GridGuard LSTM-VAE - Phase 4 Evaluation Report

- **Status:** `COMPLETED`
- **Generated (UTC):** `2026-12-05T22:51:21+00:00`

## 1. Historical unsupervised evaluation (untouched test partition)

- Scored endpoints: **452** = 113.0 endpoint-hours (overlapping windows, six contributing segments)
- Threshold-exceeding endpoints: 221
- Confirmed anomaly events: **4** (0.0354/endpoint-hour)
- Mean/max event duration: 1628/3075 minutes
- Peak score: 1.355
- Events are anomaly candidates, not confirmed faults; no accuracy/precision/recall is claimed.

## 2. Baseline comparison (rolling Z-score)

- Baseline threshold: percentile_95 = 2.289 (calibrated on calibration data only)
- Baseline test events: 0 (0/endpoint-hour over 446 reading endpoints)
- LSTM-VAE test events: 4 (0.0354/endpoint-hour over 452 window endpoints)
- The baseline scores every 15-minute reading (2,576 test readings) while the LSTM-VAE scores 24-hour window endpoints (452 windows = 113 endpoint-hours); counts are therefore compared alongside their endpoint bases, and no metric is forced in the LSTM-VAE's favour.

## 3. Synthetic abnormality experiments

- **Synthetic scenario detection rate: 0/29 (0.0%)** - this is NOT real-world fault detection accuracy.
- Not detected: 29 (explicitly recorded)
- Mean detection delay: None minutes

| Family | Scenarios | Detection rate |
|---|---:|---:|
| combined | 4 | 0.0% |
| current | 11 | 0.0% |
| temperature | 11 | 0.0% |
| voltage | 3 | 0.0% |

## 4. Layer 1 versus Layer 2

- Layer 1 (rule-based) alerts in the test period: 29 {'L1_OTI_WARNING': 15, 'L1_ATI_HIGH': 13, 'L1_DIFF_HIGH': 1}
- Layer 2 (LSTM-VAE) events: 4
- Endpoints with both active: 55; Layer 1 alarms preserved after combining: True

## 5. Robustness tests

- `A_missing_single_value`: **PASS**
- `B_multiple_missing_readings`: **PASS**
- `C_timestamp_gap`: **PASS**
- `D_duplicate_timestamp`: **PASS**
- `E_invalid_numerical_values`: **PASS**
- `F_segment_boundary`: **PASS**

## 6. Computational performance

- Model load: 0.005s on cpu
- Single-window inference: mean 1.9 ms (p95 2.9 ms) vs 15-minute sampling interval
- Batch (452 windows): 0.09s (4977 windows/s)

## 7. Limitations

- No verified fault labels exist; historical events are anomaly candidates, not confirmed faults, and no accuracy/precision/recall is claimed.
- Synthetic detection rates describe response to the tested perturbations only - they are not real-world fault recall.
- Historical test alerts are not classified as false alarms (no ground truth).
- 452 windows = 113 endpoint-hours of endpoint exposure with overlapping windows; this is a short evaluation period from six contributing segments.
- The baseline scores reading endpoints while the LSTM-VAE scores window endpoints; comparisons include both endpoint bases.
- The offline performance benchmark does not establish real-time deployment performance.

## Acceptance checks

- `phase2_checkpoint_frozen`: PASS
- `phase3_threshold_frozen`: PASS
- `all_452_test_windows_evaluated`: PASS
- `rolling_z_score_baseline_evaluated`: PASS
- `synthetic_injection_reproducible_and_recorded`: PASS
- `temperature_derived_features_recalculated`: PASS
- `undetected_scenarios_explicitly_recorded`: PASS
- `clean_counterpart_results_available`: PASS
- `layer1_cannot_be_suppressed_by_layer2`: PASS
- `layer1_behaviour_during_synthetic_abnormalities_recorded`: PASS
- `missing_values_gaps_and_invalid_inputs_handled`: PASS
- `runtime_measurements_recorded`: PASS
- `evaluation_plots_generated`: PASS
