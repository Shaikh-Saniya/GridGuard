# GridGuard AI — ML Training

This directory holds offline training and experimentation code. It is **not**
installed or imported by the production backend.

## Layout

| Path | Purpose |
|---|---|
| `notebooks/` | Historical Google Colab notebook, kept verbatim. |
| `scripts/` | Historical standalone training script, kept verbatim. |
| `src/gridguard_ml/` | Reusable helpers extracted from the script without changing model logic. |
| `configs/` | Experiment configuration (add when experiments are parameterised). |
| `data/raw/` | Untouched input datasets. |
| `data/interim/` | Intermediate datasets. |
| `data/processed/` | Cleaned datasets used by experiments. |
| `tests/` | Training-code unit tests. |
| `reports/` | Evaluation plots and metric exports. |

## Important: two different transformer models exist

The **deployed** LSTM autoencoder (`ml/artifacts/transformer/lstm_vae/`) was
trained on `transformer_3feature_cleaned.csv` with three features
(`temperature_deviation`, `current`, `voltage`), a 96-step window and a
threshold of `0.243166`.

The historical Colab script in `scripts/` trains a **Dense** autoencoder on the
public ETTm1 dataset with seven features (`HUFL`, `HULL`, `MUFL`, `MULL`,
`LUFL`, `LULL`, `OT`). It is preserved for provenance and can be re-run, but it
does **not** reproduce the deployed LSTM artifacts. Do not replace the deployed
artifacts with its output without an explicit model migration.

## Running the historical script

```bash
cd ml/training
pip install -e .
python scripts/gridguard_colab_training.py
```

The script downloads ETTm1 from GitHub, so it requires network access. The
exported files are written to `/content/gridguard_ml` on Colab or
`./gridguard_ml` locally.

## Data

`data/processed/transformer_3feature_cleaned.csv` is the cleaned dataset
referenced by the deployed model metadata.

`data/raw/high_risk_transformer_96_readings.csv` was found at the repository
root and is **not referenced by any backend or training code**. It was moved
here rather than deleted. Confirm with the project owner before removing it.
