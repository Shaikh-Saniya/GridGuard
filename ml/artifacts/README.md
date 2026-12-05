# GridGuard AI — Model Artifacts

Production inference reads a single configured directory per model. The
backend setting `ML_ARTIFACT_DIR` defaults to
`ml/artifacts/transformer/lstm_vae`.

## Transformer

### `transformer/lstm_vae/` — deployed model

| File | Role |
|---|---|
| `model.keras` | LSTM autoencoder (96 timesteps × 3 features). |
| `scaler.joblib` | `StandardScaler` fitted on training data. |
| `metadata.json` | Feature order, window size, threshold and architecture. |
| `metrics.json` | Training/evaluation metrics. |
| `seasonal_temperature_baseline.json` | Monthly temperature medians. |
| `split_manifest.json` | Chronological split manifest. |
| `test_results.csv` | Held-out reconstruction results. |

Feature order is fixed: `temperature_deviation`, `current`, `voltage`.

### `transformer/legacy_autoencoder/` — legacy model

Dense autoencoder trained on ETTm1 with seven features. It is preserved because
the historical training script exports this artifact set. The production
backend does not load it unless a legacy path is explicitly configured.

## `motor/`

Motor predictive maintenance is rule-based and uses `motor_config.yaml` as the
single source of thresholds. No trained binary artifacts are stored here yet.

## Versioning

Artifacts required by the current deployment are tracked in Git so the
container can serve predictions without an external registry. Large experiment
outputs should not be committed. If artifact storage moves to object storage,
set `ML_ARTIFACT_DIR` to the mounted path and update this document.
