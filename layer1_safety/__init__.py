"""GridGuard AI - Layer 1 independent rule-based safety monitoring.

Layer 1 is deliberately self-contained:

* No import of Layer 2 (LSTM-VAE), Layer 3, the dashboard, or any replay engine.
* No anomaly scores or machine-learning predictions are used anywhere.
* Readings arrive as timestamped CSV/simulated inputs (no physical hardware).
* All thresholds are simulation/demo thresholds, not certified protection limits.

The engine (`layer1_safety.engine.safety_engine.SafetyEngine`) is directly
importable so tests and the CSV replay adapter use the exact same code path as
the API.
"""

from __future__ import annotations

__version__ = "0.1.0"
