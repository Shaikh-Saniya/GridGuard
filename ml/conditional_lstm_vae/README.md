# GridGuard AI - LSTM-VAE Phases 2-4

This folder contains the isolated implementation of:

- **Phase 2** - LSTM-VAE model development and configuration selection.
- **Phase 3** - anomaly scoring, threshold calibration, hysteresis and alert logic.
- **Phase 4** - historical evaluation, rolling-Z-score baseline, synthetic fault
  injection and robustness testing.

The existing production backend, the transformer artifacts in `ml/artifacts`,
and the Layer 2 preprocessing outputs are **not modified**. The dataset under
`layer2/gridguard_layer2/backend/data/processed/model_ready` is read-only input.

## Dataset invariants

- Final dataset: `layer2/gridguard_layer2/backend/data/processed/model_ready/training_ready.csv`
- Windows: `train=(617, 96, 5)`, `validation=(918, 96, 5)`,
  `calibration=(378, 96, 5)`, `test=(452, 96, 5)`
- Feature order: `ATI, OTI, OTI_ATI_DIFF, CURRENT_AGG, VOLTAGE_AGG`
- Sampling interval: 15 minutes; window length: 96 steps (24 hours)
- Train stride 4; validation/calibration/test stride 1
- The NPZ windows are already scaled with `scaler.json` (fitted on training rows
  only). They must never be rescaled.
- Calibration and test data are not used for training or model selection.

## Layout

```text
ml/conditional_lstm_vae/
|
+-- gridguard_lstm_vae/       Python package (config, data, later model/score/event code)
|   +-- config.py             Single source of truth for paths and constants
|   +-- data.py               Read-only loaders, segment reconstruction, validation
|
+-- scripts/
|   +-- verify_dataset.py     Phase 1 dataset verification (Part 1)
|
+-- configs/
|   +-- phase2_experiments.json
|
+-- artifacts/                Created at runtime; all new outputs go here
    +-- models/
    +-- scores/
    +-- evaluation/
    +-- plots/
    +-- reports/phase1|phase2|phase3|phase4/
```

## Part 1 - dataset verification

Run from the repository root (or any directory):

```powershell
python ml/conditional_lstm_vae/scripts/verify_dataset.py
```

Outputs:

- `artifacts/reports/phase1/dataset_verification.json`
- `artifacts/reports/phase1/dataset_verification.md`

The verifier checks:

- Required files exist and the final dataset is `17,164 x 6`.
- Final dataset is exactly the chronological concatenation of the four splits.
- Split row/window/segment counts match `window_counts.json` and
  `segment_manifest.csv`.
- NPZ feature order is exactly the required order.
- Every window is `(96, 5)`, finite and 15-minute contiguous.
- Window endpoint timestamps are unique and strictly increasing.
- NPZ windows match the scaled CSVs (proving they are already scaled).
- `scaler.json` means/scales exactly match statistics recomputed from
  `train.csv` only, with `ddof=0`.
- `OTI_ATI_DIFF == OTI - ATI` in the raw data.
- Windows never cross a segment boundary and per-segment window counts match.
- Calibration coverage is quantified and reported as a limitation.
- SHA-256 hashes are recorded for provenance.

## Status

- **Part 1 (current):** dataset and configuration verification scaffold.
- **Part 2:** LSTM-VAE architecture and the three-configuration training run.
- **Part 3:** scoring, threshold calibration and event logic.
- **Part 4:** evaluation, baseline, fault injection and robustness.

PyTorch is not installed in the current Python environment. It is required from
Part 2 onward; install it before training:

```powershell
python -m pip install -r ml/conditional_lstm_vae/requirements.txt
```

## Limitations

- No verified transformer-fault labels exist, so no supervised accuracy,
  precision, recall or F1 may be claimed.
- Calibration coverage is limited and uneven; any threshold is provisional.
- Stride-1 windows overlap heavily and are not independent observations.
- Synthetic fault detection rates demonstrate response to tested perturbations
  only; they are not real-world fault-detection accuracy.
