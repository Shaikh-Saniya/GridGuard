# GridGuard LSTM-VAE - Phase 1 Dataset Verification

- **Status:** `PASSED`
- **Generated (UTC):** `2026-12-06T01:47:06+00:00`
- **Critical checks:** 149/149 passed
- **Dataset directory:** `C:\Grid-Guard-Ai-main (1)\Grid-Guard-Ai-main\ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready`

## Final dataset

`training_ready.csv`: **17164 rows x 6 columns** (2019-07-04T17:15:00 to 2020-04-14T00:30:00)

## Split summary

| Split | Raw rows | Windows | Segments | Eligible | Contributing | Endpoint range |
|---|---:|---:|---:|---:|---:|---|
| train | 10298 | 617 | 229 | 30 | 30 | 2019-07-20T14:45:00 to 2019-11-28T08:15:00 |
| validation | 2574 | 918 | 29 | 11 | 11 | 2019-12-02T01:45:00 to 2020-02-01T21:15:00 |
| calibration | 1716 | 378 | 30 | 5 | 5 | 2020-02-05T16:00:00 to 2020-02-28T12:30:00 |
| test | 2576 | 452 | 65 | 6 | 6 | 2020-03-04T23:30:00 to 2020-04-11T20:45:00 |

## Calibration coverage (limitation, not a failure)

- Scored windows: **378** (= 94.5 endpoint-hours)
- Represented segments: **30**; segments that actually produce windows: **5**
- Largest contributing segment: **265 windows (70.1%)**, segment_index 2, final_segment_id 285
- Elapsed span of scored endpoints: **572.25 hours**
- Overlapping stride-1 windows are not independent observations; the calibration threshold will therefore be provisional.

## All checks

| Check | Critical | Result | Reason |
|---|---|---|---|
| `dataset:required_files_exist` | yes | PASS |  |
| `scaler:definition` | yes | PASS |  |
| `scaler:feature_order` | yes | PASS |  |
| `scaler:parameter_shapes` | yes | PASS |  |
| `scaler:parameters_finite` | yes | PASS |  |
| `scaler:positive_scales` | yes | PASS |  |
| `scaler:std_ddof` | yes | PASS |  |
| `scaler:no_future_information` | yes | PASS |  |
| `scaler:fitted_on_training_means` | yes | PASS |  |
| `scaler:fitted_on_training_scales` | yes | PASS |  |
| `scaler:training_rows` | yes | PASS |  |
| `scaler:training_time_range` | yes | PASS |  |
| `final_dataset:row_count` | yes | PASS |  |
| `final_dataset:chronological` | yes | PASS |  |
| `final_dataset:unique_timestamps` | yes | PASS |  |
| `final_dataset:finite_values` | yes | PASS |  |
| `final_dataset:derived_feature_consistency` | yes | PASS |  |
| `final_dataset:matches_split_concatenation_timestamps` | yes | PASS |  |
| `final_dataset:matches_split_concatenation_values` | yes | PASS |  |
| `final_dataset:matches_split_concatenation_rows` | yes | PASS |  |
| `train:raw_row_count` | yes | PASS |  |
| `train:raw_timestamps_sorted` | yes | PASS |  |
| `train:raw_timestamps_unique` | yes | PASS |  |
| `train:raw_values_finite` | yes | PASS |  |
| `train:derived_feature_consistency` | yes | PASS |  |
| `train:npz_feature_order` | yes | PASS |  |
| `train:npz_window_shape` | yes | PASS |  |
| `train:npz_floating_dtype` | yes | PASS |  |
| `train:npz_values_finite` | yes | PASS |  |
| `train:npz_timestamp_shape` | yes | PASS |  |
| `train:window_15min_contiguity` | yes | PASS |  |
| `train:endpoint_order` | yes | PASS |  |
| `train:endpoint_uniqueness` | yes | PASS |  |
| `train:scaled_rebuild_shape` | yes | PASS |  |
| `train:npz_is_already_scaled` | yes | PASS |  |
| `train:scaled_rebuild_timestamps` | yes | PASS |  |
| `train:windows_do_not_cross_segments` | yes | PASS |  |
| `train:window_counts_per_segment` | yes | PASS |  |
| `train:segment_assignment_matches_rebuild` | yes | PASS |  |
| `validation:raw_row_count` | yes | PASS |  |
| `validation:raw_timestamps_sorted` | yes | PASS |  |
| `validation:raw_timestamps_unique` | yes | PASS |  |
| `validation:raw_values_finite` | yes | PASS |  |
| `validation:derived_feature_consistency` | yes | PASS |  |
| `validation:npz_feature_order` | yes | PASS |  |
| `validation:npz_window_shape` | yes | PASS |  |
| `validation:npz_floating_dtype` | yes | PASS |  |
| `validation:npz_values_finite` | yes | PASS |  |
| `validation:npz_timestamp_shape` | yes | PASS |  |
| `validation:window_15min_contiguity` | yes | PASS |  |
| `validation:endpoint_order` | yes | PASS |  |
| `validation:endpoint_uniqueness` | yes | PASS |  |
| `validation:scaled_rebuild_shape` | yes | PASS |  |
| `validation:npz_is_already_scaled` | yes | PASS |  |
| `validation:scaled_rebuild_timestamps` | yes | PASS |  |
| `validation:windows_do_not_cross_segments` | yes | PASS |  |
| `validation:window_counts_per_segment` | yes | PASS |  |
| `validation:segment_assignment_matches_rebuild` | yes | PASS |  |
| `calibration:raw_row_count` | yes | PASS |  |
| `calibration:raw_timestamps_sorted` | yes | PASS |  |
| `calibration:raw_timestamps_unique` | yes | PASS |  |
| `calibration:raw_values_finite` | yes | PASS |  |
| `calibration:derived_feature_consistency` | yes | PASS |  |
| `calibration:npz_feature_order` | yes | PASS |  |
| `calibration:npz_window_shape` | yes | PASS |  |
| `calibration:npz_floating_dtype` | yes | PASS |  |
| `calibration:npz_values_finite` | yes | PASS |  |
| `calibration:npz_timestamp_shape` | yes | PASS |  |
| `calibration:window_15min_contiguity` | yes | PASS |  |
| `calibration:endpoint_order` | yes | PASS |  |
| `calibration:endpoint_uniqueness` | yes | PASS |  |
| `calibration:scaled_rebuild_shape` | yes | PASS |  |
| `calibration:npz_is_already_scaled` | yes | PASS |  |
| `calibration:scaled_rebuild_timestamps` | yes | PASS |  |
| `calibration:windows_do_not_cross_segments` | yes | PASS |  |
| `calibration:window_counts_per_segment` | yes | PASS |  |
| `calibration:segment_assignment_matches_rebuild` | yes | PASS |  |
| `test:raw_row_count` | yes | PASS |  |
| `test:raw_timestamps_sorted` | yes | PASS |  |
| `test:raw_timestamps_unique` | yes | PASS |  |
| `test:raw_values_finite` | yes | PASS |  |
| `test:derived_feature_consistency` | yes | PASS |  |
| `test:npz_feature_order` | yes | PASS |  |
| `test:npz_window_shape` | yes | PASS |  |
| `test:npz_floating_dtype` | yes | PASS |  |
| `test:npz_values_finite` | yes | PASS |  |
| `test:npz_timestamp_shape` | yes | PASS |  |
| `test:window_15min_contiguity` | yes | PASS |  |
| `test:endpoint_order` | yes | PASS |  |
| `test:endpoint_uniqueness` | yes | PASS |  |
| `test:scaled_rebuild_shape` | yes | PASS |  |
| `test:npz_is_already_scaled` | yes | PASS |  |
| `test:scaled_rebuild_timestamps` | yes | PASS |  |
| `test:windows_do_not_cross_segments` | yes | PASS |  |
| `test:window_counts_per_segment` | yes | PASS |  |
| `test:segment_assignment_matches_rebuild` | yes | PASS |  |
| `partitions:train_before_validation` | yes | PASS |  |
| `partitions:validation_before_calibration` | yes | PASS |  |
| `partitions:calibration_before_test` | yes | PASS |  |
| `window_counts:sampling_interval` | yes | PASS |  |
| `window_counts:window_length` | yes | PASS |  |
| `window_counts:input_shape` | yes | PASS |  |
| `window_counts:strides` | yes | PASS |  |
| `window_counts:minimum_training_windows` | yes | PASS |  |
| `window_counts:train_windows` | yes | PASS |  |
| `window_counts:train_rows` | yes | PASS |  |
| `window_counts:train_segments` | yes | PASS |  |
| `window_counts:train_eligible_segments` | yes | PASS |  |
| `window_counts:train_short_segments` | yes | PASS |  |
| `window_counts:train_stride` | yes | PASS |  |
| `window_counts:validation_windows` | yes | PASS |  |
| `window_counts:validation_rows` | yes | PASS |  |
| `window_counts:validation_segments` | yes | PASS |  |
| `window_counts:validation_eligible_segments` | yes | PASS |  |
| `window_counts:validation_short_segments` | yes | PASS |  |
| `window_counts:validation_stride` | yes | PASS |  |
| `window_counts:calibration_windows` | yes | PASS |  |
| `window_counts:calibration_rows` | yes | PASS |  |
| `window_counts:calibration_segments` | yes | PASS |  |
| `window_counts:calibration_eligible_segments` | yes | PASS |  |
| `window_counts:calibration_short_segments` | yes | PASS |  |
| `window_counts:calibration_stride` | yes | PASS |  |
| `window_counts:test_windows` | yes | PASS |  |
| `window_counts:test_rows` | yes | PASS |  |
| `window_counts:test_segments` | yes | PASS |  |
| `window_counts:test_eligible_segments` | yes | PASS |  |
| `window_counts:test_short_segments` | yes | PASS |  |
| `window_counts:test_stride` | yes | PASS |  |
| `window_counts:total_training_windows_stride_4` | yes | PASS |  |
| `window_counts:total_validation_windows_stride_1` | yes | PASS |  |
| `window_counts:total_calibration_windows_stride_1` | yes | PASS |  |
| `window_counts:total_test_windows_stride_1` | yes | PASS |  |
| `window_counts:total_inference_windows_stride_1` | yes | PASS |  |
| `segment_manifest:train_row_count` | yes | PASS |  |
| `segment_manifest:train_segment_type` | yes | PASS |  |
| `segment_manifest:train_stride` | yes | PASS |  |
| `segment_manifest:train_alignment` | yes | PASS |  |
| `segment_manifest:validation_row_count` | yes | PASS |  |
| `segment_manifest:validation_segment_type` | yes | PASS |  |
| `segment_manifest:validation_stride` | yes | PASS |  |
| `segment_manifest:validation_alignment` | yes | PASS |  |
| `segment_manifest:calibration_row_count` | yes | PASS |  |
| `segment_manifest:calibration_segment_type` | yes | PASS |  |
| `segment_manifest:calibration_stride` | yes | PASS |  |
| `segment_manifest:calibration_alignment` | yes | PASS |  |
| `segment_manifest:test_row_count` | yes | PASS |  |
| `segment_manifest:test_segment_type` | yes | PASS |  |
| `segment_manifest:test_stride` | yes | PASS |  |
| `segment_manifest:test_alignment` | yes | PASS |  |
| `calibration:coverage_diagnostic` | no | PASS |  |

## Environment

- `python`: `3.11.9`
- `platform`: `Windows-10-10.0.26300-SP0`
- `numpy`: `2.4.4`
- `pandas`: `3.0.2`
- `torch_available`: `True`
- `torch_version`: `2.15.0+cpu`

<details>
<summary>SHA-256 provenance hashes</summary>

| File | SHA-256 |
|---|---|
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\training_ready.csv` | `86a2bf12127150e58126259b25f863583ffbdcdf5bc24e55a8c389b6e9a10c01` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\scaler.json` | `345d14eaa1e67c1eac7c917eac984d5ec053dd385856ac926da9710052f727ef` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\window_counts.json` | `ff278759b738d7c9c6d3205ebeafbf28216eb4cc426da2b3d5de280379e4ddae` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\segment_manifest.csv` | `e8866aee6441adcdf1d6612d9a7e1c3fcb0d9330497fdbf477990777778b04ab` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\train.csv` | `78e710b53e9f951e795bdbccf7d839f1adcb8f25f71e1f1b750331a11f004323` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\scaled\train_scaled.csv` | `b06959207a46e9d575164829a8aa92f27fda5d48e3304573a98326942c141af6` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\windows\train_windows.npz` | `5726a8ba231b907e0dcbe6e88258ff802705281243d247e63e14fd611cb7ee5e` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\validation.csv` | `945f6d7848d3fcc05ff5a509b27747396e63b5cb656fe942fd4c95c3b867863e` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\scaled\validation_scaled.csv` | `801c15d42088961597197a0de72b01294644f92792fc936e6bb11d5d4573d5fe` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\windows\validation_windows.npz` | `9725200279f8efafeda75cb6f2d2429889d9cdc7786b3648ecedd6e6c0338c53` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\calibration.csv` | `fc4fbcaa5df3c74b6640404119ed0d6d68ae6705b0f824fae46732e3a3746e02` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\scaled\calibration_scaled.csv` | `8ced9b30b54f299f5819e20703518c626f5f34e04ec954279c78cb8535a09a35` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\windows\calibration_windows.npz` | `897124a2926c7b3eceebe9e97821080cef8b547ba853687a30f83e93fadb0d21` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\test.csv` | `79dbfb0cf4f3620c4a4537195f7d30857f0d8e87452cd8fe72bbc7322668e076` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\scaled\test_scaled.csv` | `bf356407e85f9b00bf7bf520543d0e7f3b3835008aed708e07d0e888dde0d3ac` |
| `ml\conditional_lstm_vae\layer2\gridguard_layer2\backend\data\processed\model_ready\windows\test_windows.npz` | `1853eb7be0235604b1f7ced6ab7d7303979985037f00cf76a161f07cd28fcdd0` |

</details>

## Limitations

- The dataset has no verified transformer-fault labels; no supervised accuracy can be claimed.
- Calibration coverage is limited and uneven; any threshold is provisional.
- Overlapping windows are not independent observations.
- This report verifies data integrity only; it does not evaluate model performance.
