# ML Architecture

Training and inference are deliberately separated. The backend never imports
training code, and training code never becomes a runtime dependency.

## 1. Deployed transformer model

| Property | Value |
|---|---|
| Model | LSTM autoencoder, `(96, 3)` input |
| Artifact directory | `ml/artifacts/transformer/lstm_vae/` |
| Feature order | `temperature_deviation`, `current`, `voltage` |
| Window | 96 observations = 24 hours at 15-minute resolution |
| Threshold | `0.243166` (95th percentile of normal validation error) |
| Source dataset | `transformer_3feature_cleaned.csv` |
| Split strategy | Month-stratified blocked temporal holdout |
| Training/evaluation code | Historical Colab script, preserved under `ml/training/` |

Artifact files:

| File | Purpose |
|---|---|
| `model.keras` | Serialized Keras LSTM autoencoder |
| `scaler.joblib` | `StandardScaler` fitted on training features |
| `metadata.json` | Feature order, window size, threshold, architecture |
| `metrics.json` | Training and evaluation metrics |
| `seasonal_temperature_baseline.json` | Monthly temperature medians |
| `split_manifest.json` | Chronological split manifest |
| `test_results.csv` | Held-out reconstruction results |

`ml/artifacts/transformer/legacy_autoencoder/` preserves the older Dense
autoencoder that the historical ETTm1 experiment exported. It is **not** the
deployed model.

## 2. Runtime inference

`backend/app/ml/` is the only ML code imported by the API.

```
settings.ML_ARTIFACT_DIR
        |
        v
ArtifactRegistry ──> model.keras, scaler.joblib, metadata.json, baseline
        |
        v
load_artifacts() ── validates files, reads feature order + threshold
        |
        v
RealMLInferenceService ── preprocessing -> scaler -> LSTM -> MSE
        |
        v
scores + explanation (same response shape as the mock)
```

Key properties:

- **One configured directory.** There is no multi-path fallback search. If the
  configured artifacts are missing, the service says so.
- **Cached singleton.** `get_ml_service()` is `lru_cache`d so TensorFlow loads
  once per process. Tests can call `get_ml_service.cache_clear()`.
- **Frozen preprocessing.** `preprocessing.py` derives
  `temperature_deviation = temperature - expected_monthly_temperature` and
  builds the feature matrix in metadata order. Reordering features would
  silently corrupt predictions and is treated as a model change.
- **Explicit failure in production.** `ML_MODE=production` raises
  `InferenceError` when artifacts cannot load. It never substitutes a
  heuristic.
- **Labelled fallback.** `auto` uses real artifacts when they load; otherwise it
  returns the mock with `ml_mode="heuristic_fallback"` in the payload.
  `mock` always uses the heuristic and labels it.

`ML_MODE` values:

| Mode | Behaviour |
|---|---|
| `mock` | Deterministic heuristic; labelled `mock` |
| `auto` | Real artifacts if valid, else labelled heuristic |
| `production` | Real artifacts required; fail loudly if unavailable |

The Docker Compose default is `ML_MODE=mock` for a small, deterministic demo
stack. Set `ML_MODE=production` (and ensure the artifacts are mounted and
TensorFlow is installed) for real inference.

## 3. Training and experiments

```
ml/training/
├── notebooks/     # historical Colab notebook, verbatim
├── scripts/       # historical standalone training script, verbatim
├── src/gridguard_ml/
│   ├── features/       # ETT feature selection
│   ├── preprocessing/  # sliding windows
│   ├── models/         # Dense autoencoder definition
│   ├── calibration/    # percentile threshold
│   └── evaluation/     # scoring and single-window inference
├── data/          # raw, interim and processed datasets
├── configs/       # experiment configuration
├── tests/         # training-code tests
└── reports/       # plots and metric exports
```

The extracted helpers mirror the historical script. They do not change model
architecture, feature engineering, splits, thresholds or evaluation.

### Important provenance note

The historical Colab script trains a **Dense autoencoder on ETTm1 with seven
features** (`HUFL`, `HULL`, `MUFL`, `MULL`, `LUFL`, `LULL`, `OT`). It does
**not** reproduce the deployed 3-feature LSTM. The deployed artifacts remain
the source of truth. Do not overwrite them with the historical script's output
without an explicit, reviewed model migration.

## 4. Non-goals of this refactor

- No retraining.
- No threshold tuning.
- No feature reordering or new preprocessing.
- No change to the response schema consumed by the frontend.
- No promotion of the legacy autoencoder.
