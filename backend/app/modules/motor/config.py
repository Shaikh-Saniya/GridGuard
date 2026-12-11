from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

INTERVAL_DEMO_S = 15
INTERVAL_PROD_S = 120
INTERVAL_DEFAULT_S = 120
POLL_INTERVAL_MS = 8000
STALE_FACTOR = 1.5
STALE_MIN_EXTRA_S = 10
INTERVAL_MIN_S = 5
INTERVAL_MAX_S = 3600
# Live ESP32 cadence observed in production is 15 s per reading. A replay is
# only allowed to run when no LIVE reading has arrived for this many seconds
# (3x the observed cadence: tolerates two missed frames plus latency).
LIVE_FRESH_WINDOW_S = 45.0
REPLAYABLE_SOURCES = ("LIVE", "DUMMY", "RECORDED", "SIMULATION")


@dataclass(frozen=True)
class MotorConfig:
    motor: dict[str, Any]
    validity: dict[str, Any]
    state_machine: dict[str, Any]
    features: dict[str, Any]
    physics: dict[str, Any]
    baseline: dict[str, Any]
    rules: dict[str, Any]
    health: dict[str, Any]
    protective: dict[str, Any]
    alerting: dict[str, Any]
    dummy_feed: dict[str, Any]

    def redacted_dict(self) -> dict[str, Any]:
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
            "timing": {
                "INTERVAL_DEMO_S": INTERVAL_DEMO_S,
                "INTERVAL_PROD_S": INTERVAL_PROD_S,
                "INTERVAL_DEFAULT_S": INTERVAL_DEFAULT_S,
                "POLL_INTERVAL_MS": POLL_INTERVAL_MS,
                "STALE_FACTOR": STALE_FACTOR,
                "STALE_MIN_EXTRA_S": STALE_MIN_EXTRA_S,
                "INTERVAL_MIN_S": INTERVAL_MIN_S,
                "INTERVAL_MAX_S": INTERVAL_MAX_S,
            },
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
