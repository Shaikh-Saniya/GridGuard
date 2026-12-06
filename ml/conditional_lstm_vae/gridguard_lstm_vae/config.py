"""Central configuration for the GridGuard LSTM-VAE Phase 2-4 work.

Everything is resolved from this file so that scripts behave identically no
matter which directory they are launched from.  The preprocessing artifacts
under ``layer2/.../model_ready`` are treated as read-only inputs; outputs are
written to the isolated ``artifacts/`` tree next to this package.

The feature order, window length and sampling interval are hard requirements
from the project specification and must not be changed.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Filesystem layout
# ---------------------------------------------------------------------------
PACKAGE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = PACKAGE_DIR.parent
REPO_ROOT = PROJECT_DIR.parents[1]

# Existing, read-only dataset produced by the Layer 2 preprocessing pipeline.
DATASET_DIR = (
    PROJECT_DIR
    / "layer2"
    / "gridguard_layer2"
    / "backend"
    / "data"
    / "processed"
    / "model_ready"
)
FINAL_DATASET_NAME = "training_ready.csv"
FINAL_DATASET_CSV = DATASET_DIR / FINAL_DATASET_NAME
SCALER_JSON = DATASET_DIR / "scaler.json"
WINDOW_COUNTS_JSON = DATASET_DIR / "window_counts.json"
SEGMENT_MANIFEST_CSV = DATASET_DIR / "segment_manifest.csv"

# Isolated output tree (never inside the preprocessing directory).
ARTIFACTS_DIR = PROJECT_DIR / "artifacts"
MODELS_DIR = ARTIFACTS_DIR / "models"
SCORES_DIR = ARTIFACTS_DIR / "scores"
EVALUATION_DIR = ARTIFACTS_DIR / "evaluation"
REPORTS_DIR = ARTIFACTS_DIR / "reports"
PHASE1_REPORT_DIR = REPORTS_DIR / "phase1"
PHASE2_REPORT_DIR = REPORTS_DIR / "phase2"
PHASE3_REPORT_DIR = REPORTS_DIR / "phase3"
PHASE4_REPORT_DIR = REPORTS_DIR / "phase4"
PLOTS_DIR = ARTIFACTS_DIR / "plots"
CONFIGS_DIR = PROJECT_DIR / "configs"
LOGS_DIR = ARTIFACTS_DIR / "logs"

OUTPUT_DIRS: tuple[Path, ...] = (
    ARTIFACTS_DIR,
    MODELS_DIR,
    SCORES_DIR,
    EVALUATION_DIR,
    REPORTS_DIR,
    PHASE1_REPORT_DIR,
    PHASE2_REPORT_DIR,
    PHASE3_REPORT_DIR,
    PHASE4_REPORT_DIR,
    PLOTS_DIR,
    CONFIGS_DIR,
    LOGS_DIR,
)


def ensure_output_dirs() -> tuple[Path, ...]:
    """Create the isolated output tree and return the created/checked paths."""

    for directory in OUTPUT_DIRS:
        directory.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIRS


def raw_split_path(split: str) -> Path:
    return DATASET_DIR / f"{split}.csv"


def scaled_split_path(split: str) -> Path:
    return DATASET_DIR / "scaled" / f"{split}_scaled.csv"


def windows_npz_path(split: str) -> Path:
    return DATASET_DIR / "windows" / f"{split}_windows.npz"


# ---------------------------------------------------------------------------
# Dataset invariants (binding project specification)
# ---------------------------------------------------------------------------
FEATURE_COLUMNS: tuple[str, ...] = (
    "ATI",
    "OTI",
    "OTI_ATI_DIFF",
    "CURRENT_AGG",
    "VOLTAGE_AGG",
)
N_FEATURES = len(FEATURE_COLUMNS)

WINDOW_LENGTH = 96
SAMPLING_INTERVAL_MINUTES = 15
WINDOW_DURATION_HOURS = WINDOW_LENGTH * SAMPLING_INTERVAL_MINUTES / 60.0

SPLIT_ORDER: tuple[str, ...] = ("train", "validation", "calibration", "test")

# Training windows use stride 4; every inference partition uses stride 1.
SPLIT_STRIDES: dict[str, int] = {
    "train": 4,
    "validation": 1,
    "calibration": 1,
    "test": 1,
}

EXPECTED_WINDOW_COUNTS: dict[str, int] = {
    "train": 617,
    "validation": 918,
    "calibration": 378,
    "test": 452,
}

EXPECTED_RAW_ROWS: dict[str, int] = {
    "train": 10298,
    "validation": 2574,
    "calibration": 1716,
    "test": 2576,
}

EXPECTED_FINAL_ROWS = sum(EXPECTED_RAW_ROWS.values())
MINIMUM_TRAINING_WINDOWS = 200

# ---------------------------------------------------------------------------
# Phase 2 - LSTM-VAE development
# ---------------------------------------------------------------------------
BETA = 0.001
BATCH_SIZE = 32
LEARNING_RATE = 0.001
MAX_EPOCHS = 100
EARLY_STOPPING_PATIENCE = 12
RANDOM_SEED = 42
OPTIMIZER = "Adam"

# Exactly three predefined configurations; no additional search is allowed.
MODEL_CONFIGS: dict[str, dict[str, Any]] = {
    "A": {"name": "A", "hidden_size": 32, "latent_dim": 8},
    "B": {"name": "B", "hidden_size": 64, "latent_dim": 16},
    "C": {"name": "C", "hidden_size": 96, "latent_dim": 16},
}
SELECTION_METRIC = "validation_total_loss"

# ---------------------------------------------------------------------------
# Phase 3 - scoring, threshold calibration and alert logic
# ---------------------------------------------------------------------------
THRESHOLD_PERCENTILES: tuple[float, ...] = (95.0, 97.5, 99.0)
MAD_SCALE_FACTOR = 1.4826
MAD_K_VALUES: tuple[float, ...] = (3.0, 3.5, 4.0)
N_ENTER = 9
N_EXIT = 3
EXIT_THRESHOLD_RATIO = 0.80

# Version tags written into Phase 3 artifacts.
THRESHOLD_CONFIG_VERSION = "phase3_threshold_v1"
EVENT_POLICY_VERSION = "phase3_event_policy_v1"

# One-at-a-time parameter sensitivity sweep (calibration data only).
# These are evaluation settings; they never change the frozen policy defaults.
PARAM_SWEEP_N_ENTER: tuple[int, ...] = (3, 5, 7, 9)
PARAM_SWEEP_EXIT_RATIOS: tuple[float, ...] = (0.7, 0.8, 0.9)
PARAM_SWEEP_N_EXIT: tuple[int, ...] = (1, 2, 3, 5)

# Splits used for the seasonal distribution investigation (test is excluded).
SEASONAL_SPLITS: tuple[str, ...] = ("train", "validation", "calibration")

# ---------------------------------------------------------------------------
# Phase 4 - evaluation, baseline, injection and robustness
# ---------------------------------------------------------------------------
INJECTION_LEVELS: tuple[float, ...] = (1.0, 2.0, 3.0)
INJECTION_DURATIONS: tuple[int, ...] = (4, 8, 12)
ROLLING_BASELINE_WINDOW = 96
ROLLING_BASELINE_EPSILON = 1e-8


# ---------------------------------------------------------------------------
# Serialisable view for provenance reports
# ---------------------------------------------------------------------------
def resolved_config() -> dict[str, Any]:
    """Return a JSON-friendly snapshot of every binding configuration value."""

    return {
        "paths": {
            "project_dir": str(PROJECT_DIR),
            "dataset_dir": str(DATASET_DIR),
            "final_dataset_csv": str(FINAL_DATASET_CSV),
            "scaler_json": str(SCALER_JSON),
            "window_counts_json": str(WINDOW_COUNTS_JSON),
            "segment_manifest_csv": str(SEGMENT_MANIFEST_CSV),
            "artifacts_dir": str(ARTIFACTS_DIR),
            "models_dir": str(MODELS_DIR),
            "scores_dir": str(SCORES_DIR),
            "evaluation_dir": str(EVALUATION_DIR),
            "reports_dir": str(REPORTS_DIR),
        },
        "dataset": {
            "feature_columns": list(FEATURE_COLUMNS),
            "n_features": N_FEATURES,
            "window_length": WINDOW_LENGTH,
            "sampling_interval_minutes": SAMPLING_INTERVAL_MINUTES,
            "window_duration_hours": WINDOW_DURATION_HOURS,
            "split_order": list(SPLIT_ORDER),
            "split_strides": dict(SPLIT_STRIDES),
            "expected_window_counts": dict(EXPECTED_WINDOW_COUNTS),
            "expected_raw_rows": dict(EXPECTED_RAW_ROWS),
            "expected_final_rows": EXPECTED_FINAL_ROWS,
            "minimum_training_windows": MINIMUM_TRAINING_WINDOWS,
        },
        "phase2": {
            "beta": BETA,
            "batch_size": BATCH_SIZE,
            "learning_rate": LEARNING_RATE,
            "max_epochs": MAX_EPOCHS,
            "early_stopping_patience": EARLY_STOPPING_PATIENCE,
            "random_seed": RANDOM_SEED,
            "optimizer": OPTIMIZER,
            "selection_metric": SELECTION_METRIC,
            "model_configs": {key: dict(value) for key, value in MODEL_CONFIGS.items()},
        },
        "phase3": {
            "threshold_percentiles": list(THRESHOLD_PERCENTILES),
            "mad_scale_factor": MAD_SCALE_FACTOR,
            "mad_k_values": list(MAD_K_VALUES),
            "n_enter": N_ENTER,
            "n_exit": N_EXIT,
            "exit_threshold_ratio": EXIT_THRESHOLD_RATIO,
        },
        "phase4": {
            "injection_levels": list(INJECTION_LEVELS),
            "injection_durations": list(INJECTION_DURATIONS),
            "rolling_baseline_window": ROLLING_BASELINE_WINDOW,
            "rolling_baseline_epsilon": ROLLING_BASELINE_EPSILON,
        },
    }
