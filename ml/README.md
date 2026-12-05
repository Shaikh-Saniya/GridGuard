# GridGuard AI — Machine Learning

Offline training lives in [`training/`](training/) and versioned inference
artifacts live in [`artifacts/`](artifacts/). The FastAPI backend only imports
the inference package under `backend/app/ml/`.

- Production inference: [`artifacts/transformer/lstm_vae`](artifacts/transformer/lstm_vae)
- Training provenance: [`training/scripts/gridguard_colab_training.py`](training/scripts/gridguard_colab_training.py)
- Architecture notes: [`../docs/architecture/ml-architecture.md`](../docs/architecture/ml-architecture.md)

Model binaries are **not** retrained or modified during repository refactors.
