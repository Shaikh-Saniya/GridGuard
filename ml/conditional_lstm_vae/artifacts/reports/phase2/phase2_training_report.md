# GridGuard LSTM-VAE - Phase 2 Training Report

- **Status:** `COMPLETED`
- **Generated (UTC):** `2026-12-05T20:10:13+00:00`
- **Device:** `cpu` (torch 2.15.0+cpu)
- **Selected configuration:** `C`
- **Selection metric:** `validation_total_loss`

## Configuration comparison

| Config | Hidden | Latent | Status | Best epoch | Val recon | Val KL | Val total | Train total | Seconds |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| A | 32 | 8 | completed | 64 | 1.13705 | 3.32274 | 1.14038 | 0.661917 | 178.0 |
| B | 64 | 16 | completed | 30 | 1.05013 | 2.71665 | 1.05285 | 0.670922 | 148.8 |
| C | 96 | 16 | completed | 41 | 0.928576 | 5.21701 | 0.933793 | 0.632871 | 272.4 |

## Selection

Configuration C had the lowest validation total loss (0.93379332); no other configuration was within 1%.

## Validation summary

- `count`: 918
- `min`: 0.35218730855370467
- `max`: 1.6835652497421563
- `mean`: 0.9285762838601074
- `median`: 0.8511778455558336
- `std`: 0.30698060069936645
- `p90`: 1.3625806491184398
- `p95`: 1.4579816479798613
- `p97_5`: 1.5494154788231795
- `p99`: 1.6569939869760815

## Feature-wise validation analysis

| Feature | Mean MSE | Median MSE | Mean share of score |
|---|---:|---:|---:|
| ATI | 2.16944 | 1.86777 | 0.4541 |
| OTI | 1.10614 | 0.976926 | 0.2319 |
| OTI_ATI_DIFF | 0.528639 | 0.507805 | 0.1193 |
| CURRENT_AGG | 0.523198 | 0.540322 | 0.1221 |
| VOLTAGE_AGG | 0.315463 | 0.320208 | 0.0726 |

## Acceptance checks

| Check | Critical | Result |
|---|---|---|
| `phase1_verification_passed` | yes | PASS |
| `all_three_configurations_completed` | yes | PASS |
| `selection_used_validation_total_loss_only` | yes | PASS |
| `per_configuration_checkpoints_saved` | yes | PASS |
| `selected_checkpoint_saved` | yes | PASS |
| `training_history_saved` | yes | PASS |
| `training_history_has_required_columns` | yes | PASS |
| `training_history_finite` | yes | PASS |
| `validation_scores_saved` | yes | PASS |
| `feature_wise_errors_saved` | yes | PASS |
| `reconstruction_errors_finite` | yes | PASS |
| `checkpoint_reloadable_in_separate_process` | yes | PASS |
| `output_shape_exact` | yes | PASS |
| `deterministic_inference` | yes | PASS |
| `metadata_complete` | yes | PASS |
| `feature_order_unchanged` | yes | PASS |
| `scaler_reference_recorded` | yes | PASS |
| `calibration_and_test_data_untouched` | yes | PASS |
| `calibration_and_test_not_used` | yes | PASS |
| `reproducibility_controls_recorded` | yes | PASS |

## Limitations

- Reconstruction errors are in scaled units, not degrees Celsius, amperes or volts.
- The dataset has no verified transformer-fault labels; no supervised accuracy is claimed.
- A low reconstruction loss does not automatically imply the best anomaly detector; Phase 4 must evaluate detection behaviour.
- Calibration and test windows were not used for training, early stopping or model selection.
- Stride-1 validation windows overlap and are not independent observations.
- The selected model is a research prototype, not a live deployment validation.
