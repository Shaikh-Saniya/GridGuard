"""Configuration and frozen model constants for the Transformer Monitoring System.

Note: Frozen model artifacts and the original AI reconstruction threshold
(0.24316641199165895) are read-only and cannot be modified via runtime settings.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Dict, Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
SYSTEM_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = Path(__file__).resolve().parents[3]

FROZEN_MODELS_DIR = REPO_ROOT / "models"
FROZEN_MODEL_PATH = FROZEN_MODELS_DIR / "final_lstm_autoencoder.keras"
FROZEN_SCALER_PATH = FROZEN_MODELS_DIR / "final_scaler.joblib"
FROZEN_BASELINE_PATH = FROZEN_MODELS_DIR / "final_seasonal_temperature_baseline.json"
FROZEN_METADATA_PATH = FROZEN_MODELS_DIR / "final_model_metadata.json"
FROZEN_METRICS_PATH = FROZEN_MODELS_DIR / "final_metrics.json"
FROZEN_SPLIT_MANIFEST_PATH = FROZEN_MODELS_DIR / "final_split_manifest.json"
FROZEN_TEST_RESULTS_PATH = FROZEN_MODELS_DIR / "final_test_results.csv"
HISTORICAL_DATASET_PATH = FROZEN_MODELS_DIR / "transformer_3feature_cleaned.csv"

SIMULATION_DATA_DIR = SYSTEM_ROOT / "simulation_data"
PREPARED_SCENARIOS_DIR = SIMULATION_DATA_DIR / "prepared_scenarios"
GENERATED_SCENARIOS_DIR = SIMULATION_DATA_DIR / "generated_scenarios"
REPORTS_DIR = SYSTEM_ROOT / "reports"
DOCS_DIR = SYSTEM_ROOT / "docs"
DB_PATH = BACKEND_DIR / "transformer_monitoring.db"
RUNTIME_CONFIG_PATH = BACKEND_DIR / "runtime_config.json"

# Frozen LSTM Autoencoder specification (immutable)
FROZEN_WINDOW_SIZE: int = 96
FROZEN_INTERVAL_MINUTES: int = 15
FROZEN_FEATURES: tuple[str, str, str] = ("temperature_deviation", "current", "voltage")
FROZEN_ANOMALY_THRESHOLD: float = 0.24316641199165895
FROZEN_EXTREME_VOLTAGE_V: float = 180.0


@dataclass
class RuleThresholdConfig:
    """Configurable ON/OFF thresholds and timing parameters for a single Layer 1 rule."""

    enabled: bool = True
    on_threshold: float = 0.0
    off_threshold: float = 0.0
    persistence_steps: int = 2
    min_hold_steps: int = 2
    recovery_steps: int = 2
    severity: str = "WARNING"
    direction: str = "high"  # "high" (>= on, <= off) or "low" (<= on, >= off)


@dataclass
class Layer1Config:
    """Layer 1 independent rule-based detection configuration.

    Default thresholds are derived from empirical quantiles of
    `transformer_3feature_cleaned.csv` (18,283 rows) as demonstration rules,
    not certified electrical nameplate safety limits.
    """

    ambient_warning: RuleThresholdConfig = field(
        default_factory=lambda: RuleThresholdConfig(
            enabled=True,
            on_threshold=36.0,   # ~95th percentile (36.0 C)
            off_threshold=34.0,  # 2.0 C hysteresis (~90th percentile)
            persistence_steps=2,
            min_hold_steps=2,
            recovery_steps=2,
            severity="WARNING",
            direction="high",
        )
    )
    ambient_critical: RuleThresholdConfig = field(
        default_factory=lambda: RuleThresholdConfig(
            enabled=True,
            on_threshold=40.0,   # ~98.5th percentile
            off_threshold=38.0,  # 2.0 C hysteresis
            persistence_steps=2,
            min_hold_steps=3,
            recovery_steps=2,
            severity="CRITICAL",
            direction="high",
        )
    )
    current_overload: RuleThresholdConfig = field(
        default_factory=lambda: RuleThresholdConfig(
            enabled=True,
            on_threshold=145.0,  # ~95th percentile (148.5 A)
            off_threshold=135.0, # 10.0 A hysteresis (~90th percentile)
            persistence_steps=2,
            min_hold_steps=2,
            recovery_steps=2,
            severity="WARNING",
            direction="high",
        )
    )
    current_critical: RuleThresholdConfig = field(
        default_factory=lambda: RuleThresholdConfig(
            enabled=True,
            on_threshold=175.0,  # ~99th percentile (176.4 A)
            off_threshold=165.0, # 10.0 A hysteresis
            persistence_steps=2,
            min_hold_steps=3,
            recovery_steps=2,
            severity="CRITICAL",
            direction="high",
        )
    )
    voltage_low: RuleThresholdConfig = field(
        default_factory=lambda: RuleThresholdConfig(
            enabled=True,
            on_threshold=220.0,  # ~1st percentile (219.8 V)
            off_threshold=224.0, # 4.0 V hysteresis (~5th percentile)
            persistence_steps=2,
            min_hold_steps=2,
            recovery_steps=2,
            severity="HIGH",
            direction="low",
        )
    )
    voltage_high: RuleThresholdConfig = field(
        default_factory=lambda: RuleThresholdConfig(
            enabled=True,
            on_threshold=255.0,  # ~97th percentile (253.8..256.4 V)
            off_threshold=252.0, # 3.0 V hysteresis (~90th percentile)
            persistence_steps=2,
            min_hold_steps=2,
            recovery_steps=2,
            severity="HIGH",
            direction="high",
        )
    )


@dataclass
class Layer3Config:
    """Layer 3 Combined Alert Decision Engine configuration.

    Note: `tau_on` and `tau_off` are Layer 3 event decision thresholds calibrated on
    validation windows — distinct from the frozen Layer 2 model threshold (0.24316641199165895).
    """

    tau_on: float = 0.24316641199165895   # Calibrated on validation split (95th pct)
    tau_off: float = 0.19453312959332716  # 0.80 * tau_on hysteresis band
    n_enter: int = 2                      # Consecutive active steps to open/confirm Layer 3 alert
    n_exit: int = 2                       # Consecutive clear steps after min_hold to close alert
    min_hold_steps: int = 3               # Minimum steps an alert remains active
    merge_gap_steps: int = 2              # Merge consecutive events separated by <= merge_gap_steps
    allow_rule_only: bool = True
    allow_ai_only: bool = True
    escalate_combined_severity: bool = True


@dataclass
class ReplayConfig:
    """Replay timing preferences (speed alters delay only, never values or outputs)."""

    default_speed: str = "5x"
    base_interval_seconds: float = 0.5  # 1x delay per 15-min simulated step


@dataclass
class SystemConfig:
    """Mutable system configuration persisted locally without touching frozen model artifacts."""

    layer1: Layer1Config = field(default_factory=Layer1Config)
    layer3: Layer3Config = field(default_factory=Layer3Config)
    replay: ReplayConfig = field(default_factory=ReplayConfig)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SystemConfig":
        l1_raw = data.get("layer1", {})
        l1 = Layer1Config(
            ambient_warning=RuleThresholdConfig(**l1_raw.get("ambient_warning", asdict(Layer1Config().ambient_warning))),
            ambient_critical=RuleThresholdConfig(**l1_raw.get("ambient_critical", asdict(Layer1Config().ambient_critical))),
            current_overload=RuleThresholdConfig(**l1_raw.get("current_overload", asdict(Layer1Config().current_overload))),
            current_critical=RuleThresholdConfig(**l1_raw.get("current_critical", asdict(Layer1Config().current_critical))),
            voltage_low=RuleThresholdConfig(**l1_raw.get("voltage_low", asdict(Layer1Config().voltage_low))),
            voltage_high=RuleThresholdConfig(**l1_raw.get("voltage_high", asdict(Layer1Config().voltage_high))),
        )
        l3_raw = data.get("layer3", {})
        l3 = Layer3Config(**{**asdict(Layer3Config()), **l3_raw})
        rep_raw = data.get("replay", {})
        rep = ReplayConfig(**{**asdict(ReplayConfig()), **rep_raw})
        return cls(layer1=l1, layer3=l3, replay=rep)


def load_system_config() -> SystemConfig:
    if RUNTIME_CONFIG_PATH.exists():
        try:
            with open(RUNTIME_CONFIG_PATH, "r", encoding="utf-8") as f:
                return SystemConfig.from_dict(json.load(f))
        except Exception:
            pass
    return SystemConfig()


def save_system_config(cfg: SystemConfig) -> SystemConfig:
    RUNTIME_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(RUNTIME_CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg.to_dict(), f, indent=2)
    return cfg
