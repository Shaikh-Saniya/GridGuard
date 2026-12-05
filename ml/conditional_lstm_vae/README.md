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
+-- gridguard_lstm_vae/       Python package
|   +-- config.py             Single source of truth for paths and constants
|   +-- data.py               Read-only loaders, segment reconstruction, validation
|   +-- model.py              LSTM-VAE architecture, loss, seeds, checkpoint I/O
|   +-- training.py           Training loop, validation evaluation, early stopping
|   +-- scoring.py            Deterministic reconstruction scoring (Phases 2-4)
|   +-- plots.py              Diagnostic plots
|
+-- scripts/
|   +-- verify_dataset.py     Phase 1 dataset verification (Part 1)
|   +-- train_lstm_vae.py     Phase 2: train A/B/C, select, save artifacts (Part 2)
|   +-- verify_phase2_model.py  Separate-process checkpoint reload + determinism check
|
+-- configs/
|   +-- phase2_experiments.json
|
+-- artifacts/                Created at runtime; all new outputs go here
    +-- models/               lstm_vae_best.pt, per-config checkpoints, config/metadata/history
    +-- scores/               validation_scores.csv, feature_error_scores.csv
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

## Part 2 - LSTM-VAE development

Run from the repository root:

```powershell
python ml/conditional_lstm_vae/scripts/train_lstm_vae.py
```

What it does:

1. Re-checks the Phase 1 verification report (refuses to train if it failed).
2. Loads only the training (617) and validation (918) windows.
3. Trains exactly three configurations - A `(32, 8)`, B `(64, 16)`, C `(96, 16)` -
   with beta `0.001`, batch `32`, Adam lr `0.001`, max 100 epochs, patience 12,
   seed `42`, CPU or CUDA.
4. Selects the model using **validation total loss only** (1% relative tie rule
   prefers the smaller architecture).
5. Saves: `lstm_vae_best.pt`, per-config checkpoints, `model_config.json`,
   `model_metadata.json`, `training_history.csv`, validation scores,
   feature-wise error scores, plots and `phase2_training_report.json`.
6. Reloads the checkpoint in a **separate Python process** to prove
   reloadability, exact `(n, 96, 5)` output shape and deterministic inference.

Calibration and test windows are never loaded; their file hashes are recorded
before and after training to prove they were untouched.

## Status

- **Part 1:** dataset and configuration verification - **complete, 149/149 checks passed.**
- **Part 2:** LSTM-VAE architecture, training engine and 3-configuration run - **in progress.**
- **Part 3:** scoring, threshold calibration and event logic - awaiting approval.
- **Part 4:** evaluation, baseline, fault injection and robustness - awaiting approval.

PyTorch 2.x (CPU) and Matplotlib are installed in the current Python
environment (`python -m pip install -r ml/conditional_lstm_vae/requirements.txt`).

## Limitations

- No verified transformer-fault labels exist, so no supervised accuracy,
  precision, recall or F1 may be claimed.
- Calibration coverage is limited and uneven; any threshold is provisional.
- Stride-1 windows overlap heavily and are not independent observations.
- Synthetic fault detection rates demonstrate response to tested perturbations
  only; they are not real-world fault-detection accuracy.
