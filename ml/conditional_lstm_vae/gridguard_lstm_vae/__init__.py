"""GridGuard AI - LSTM-VAE anomaly detection (Phases 2-4).

This package is intentionally isolated from the production backend and from the
existing transformer artifacts.  It only reads the preprocessing artifacts
inside ``layer2/gridguard_layer2/backend/data/processed/model_ready`` and writes
new files to ``artifacts/``.
"""

from __future__ import annotations

__version__ = "0.1.0"
__all__ = ["__version__"]
