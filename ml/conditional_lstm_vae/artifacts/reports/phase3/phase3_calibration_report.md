# GridGuard LSTM-VAE - Phase 3 Calibration Report

- **Status:** `COMPLETED`
- **Generated (UTC):** `2026-12-05T22:29:31+00:00`
- **Provisional threshold:** `percentile_97_5` = **1.21319**
- **Event policy:** N_ENTER=9, exit ratio=0.8, N_EXIT=3 (exit threshold=0.970551)

## Threshold candidates (calibration data only)

| Candidate | Threshold | Exceedance % | Events | Events/endpoint-hour | Segments | Isolated runs | Selected |
|---|---:|---:|---:|---:|---:|---:|---|
| percentile_95 | 1.19536 | 5.03 | 1 | 0.01058 | 1 | 1 |  |
| percentile_97_5 | 1.21319 | 2.65 | 1 | 0.01058 | 1 | 0 | **YES** |
| percentile_99 | 1.23024 | 1.06 | 0 | 0 | 0 | 1 |  |
| mad_k_3 | 1.71593 | 0.00 | 0 | 0 | 0 | 0 |  |
| mad_k_3_5 | 1.85409 | 0.00 | 0 | 0 | 0 | 0 |  |
| mad_k_4 | 1.99225 | 0.00 | 0 | 0 | 0 | 0 |  |

## Selection rationale

percentile_97_5 has a calibration exceedance rate of 2.65%, closest to the neutral 2.5% target among candidates with at least one confirmed event (1 events, 1 segments). 2.5% is a neutral comparison target from the predefined percentile family, not a guaranteed false-alarm rate; the threshold is provisional.

## Calibration evidence and limitations

- Scored windows: 378 = 94.5 endpoint-hours
- Represented segments: 30; producing windows: 5; largest share: 70.1%
- Score summary: median 0.887, mean 0.8877, p95 1.195, max 1.247 (scaled units squared)
- 378 overlapping windows are not 378 independent operating periods.
- 94.5 endpoint-hours is endpoint exposure, not 94.5 hours of independent evidence.
- The largest contributing segment supplies most scored windows; coverage is uneven.

## Seasonal investigation (key findings)

- Training covers 2019-07, 2019-08, 2019-09, 2019-10, 2019-11, 2019-12; validation covers 2019-12, 2020-01, 2020-02; calibration covers 2020-02. The partitions are chronological and therefore seasonally distinct.
- Mean ambient temperature shifts by -7.56 degC and mean oil temperature by -8.49 degC from training to validation, so the validation and calibration partitions operate under measurably different seasonal conditions.
- Mean reconstruction score moves from 0.6314 (train) to 0.9286 (validation) and 0.8877 (calibration). Elevated out-of-sample scores are consistent with this seasonal/operating-condition shift; they are NOT automatically anomalies and no individual high score is classified as a fault.
- Correlations between per-window operating level and score are descriptive only; association does not establish causation.

## ATI dominance (key findings)

- validation: ATI-dominant windows 100.0%, mean ATI error share 2.336, ATI-share median in top decile 0.517
- calibration: ATI-dominant windows 100.0%, mean ATI error share 2.363, ATI-share median in top decile 0.490
- ATI dominance is a property of the frozen model on the given partitions; the model, scaler and score formula were not modified to change it.
- A dominant feature identifies where reconstruction error concentrates; it is not a physical fault diagnosis.
- Because ATI dominates, changes in other features may contribute little to the overall score; Phase 4 feature-wise injection experiments quantify this sensitivity directly.

## Parameter sensitivity (N_ENTER / exit ratio / N_EXIT)

| Sweep | Value | Events | Mean confirmation delay (min) |
|---|---:|---:|---:|
| n_enter | 3 | 1 | 30.0 |
| n_enter | 5 | 1 | 60.0 |
| n_enter | 7 | 1 | 90.0 |
| n_enter | 9 | 1 | 120.0 |
| exit_ratio | 0.7 | 1 | 120.0 |
| exit_ratio | 0.8 | 1 | 120.0 |
| exit_ratio | 0.9 | 1 | 120.0 |
| n_exit | 1 | 1 | 120.0 |
| n_exit | 2 | 1 | 120.0 |
| n_exit | 3 | 1 | 120.0 |
| n_exit | 5 | 1 | 120.0 |

## Acceptance checks

| Check | Result |
|---|---|
| `phase1_verification_passed` | PASS |
| `phase2_training_completed` | PASS |
| `phase2_checkpoint_frozen` | PASS |
| `model_configuration_matches_metadata` | PASS |
| `phase3_logic_tests_pass` | PASS |
| `calibration_scores_reproducible` | PASS |
| `validation_scores_consistent_with_phase2` | PASS |
| `seasonal_investigation_completed` | PASS |
| `ati_dominance_investigation_completed` | PASS |
| `six_candidates_compared` | PASS |
| `provisional_threshold_selected_and_justified` | PASS |
| `temporal_parameters_evaluated` | PASS |
| `test_partition_and_demo_cases_untouched` | PASS |
| `calibration_scores_have_timestamps_and_segments` | PASS |
| `five_feature_wise_errors_saved` | PASS |
| `events_grouped_within_segments` | PASS |
| `threshold_and_model_versions_saved` | PASS |
| `no_undocumented_parameters_introduced` | PASS |
| `calibration_limitations_reported` | PASS |
| `plots_generated` | PASS |

## Limitations

- The threshold is provisional: calibration coverage is limited and uneven, and verified fault labels do not exist.
- No industrial false-alarm rate is established or claimed.
- Reconstruction scores are in scaled units and are not probabilities of transformer failure.
- The test partition was not used for any threshold or policy decision.
- The 20 reserved demonstration cases were not used.
