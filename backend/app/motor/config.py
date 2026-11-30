from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

import yaml


@dataclass(frozen=True)
class MotorConfig:
    motor: Dict[str, Any]
    validity: Dict[str, Any]
    state_machine: Dict[str, Any]
    features: Dict[str, Any]
    physics: Dict[str, Any]
    baseline: Dict[str, Any]
    rules: Dict[str, Any]
    health: Dict[str, Any]
    protective: Dict[str, Any]
    alerting: Dict[str, Any]
    dummy_feed: Dict[str, Any]

    def redacted_dict(self) -> Dict[str, Any]:
        return {
            "motor": self.motor,
            "validity": self.validity,
            "state_machine": self.state_machine,
            "features": self.features,
            "physics": self.physics,
            "baseline": self.baseline,
            "rules": self.rules,
            "health": self.health,
            "protective": self.protective,
            "alerting": self.alerting,
            "dummy_feed": self.dummy_feed,
        }


def load_motor_config(path: str | Path | None = None) -> MotorConfig:
    config_path = Path(path) if path else Path(__file__).with_name("motor_config.yaml")
    with config_path.open("r", encoding="utf-8") as handle:
        raw = yaml.safe_load(handle)
    if not isinstance(raw, dict):
        raise ValueError("motor_config.yaml must contain a mapping")

    required = (
        "motor",
        "validity",
        "state_machine",
        "features",
        "physics",
        "baseline",
        "rules",
        "health",
        "protective",
        "alerting",
        "dummy_feed",
    )
    missing = [key for key in required if key not in raw]
    if missing:
        raise ValueError(f"Missing motor config sections: {', '.join(missing)}")

    state = raw["state_machine"]
    if state["starting_watchdog_s"] <= 0:
        raise ValueError("starting_watchdog_s must be > 0")
    if state["starting_watchdog_s"] < state["starting_min_s"]:
        raise ValueError("starting_watchdog_s must be >= starting_min_s")

    current_range = raw["validity"]["ranges"]["current_mA"]
    spike_delta = raw["validity"]["spike_max_delta_per_s"]["current_mA"]
    if current_range[1] <= spike_delta:
        raise ValueError("current_mA range must allow a detectable in-range spike")

    weights = raw["health"]["weights"]
    if set(weights) != {"R1", "R2", "R3", "R4", "R5", "R6", "R7"}:
        raise ValueError("health.weights must contain exactly R1 through R7")
    if sum(float(value) for value in weights.values()) != 100:
        raise ValueError("health.weights must sum to 100")

    bands = raw["health"]["bands"]
    ordered = ("Healthy", "Good", "Degraded", "Poor", "Critical")
    if set(bands) != set(ordered):
        raise ValueError("health.bands must contain Healthy, Good, Degraded, Poor, and Critical")
    ranges = [bands[name] for name in ordered]
    if ranges[0][1] != 100 or ranges[-1][0] != 0:
        raise ValueError("health bands must cover 0 through 100")
    for lower_name, upper_name in zip(("Critical", "Poor", "Degraded", "Good"), ("Poor", "Degraded", "Good", "Healthy")):
        lower_upper = float(bands[lower_name][1])
        upper_lower = float(bands[upper_name][0])
        if lower_upper != upper_lower:
            raise ValueError("health bands must be contiguous")

    return MotorConfig(**{key: raw[key] for key in required})


motor_config = load_motor_config()
