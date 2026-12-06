from app.motor.config import load_motor_config
from app.motor.rules.types import RuleResult


def evaluate_r5(state, tau_s, baseline_tau_s, source, cfg=None):
    cfg = cfg or load_motor_config()
    rule_cfg = cfg.rules["R5"]
    if state != "COOLING":
        return RuleResult(
            "R5",
            "SKIPPED",
            None,
            None,
            None,
            "motor is not cooling",
            "SKIPPED_STATE",
            ["ds18b20", "timestamps", "motor_state"],
            source,
        )
    if tau_s is None or baseline_tau_s is None or baseline_tau_s <= 0:
        return RuleResult(
            "R5",
            "SKIPPED",
            None,
            None,
            None,
            "cooling tau or baseline tau unavailable",
            "COLD_START",
            ["ds18b20", "timestamps", "motor_state"],
            source,
        )
    ratio = tau_s / baseline_tau_s
    if ratio >= rule_cfg["crit_tau_ratio"]:
        level = "Critical"
        threshold = rule_cfg["crit_tau_ratio"]
    elif ratio >= rule_cfg["warn_tau_ratio"]:
        level = "Warning"
        threshold = rule_cfg["warn_tau_ratio"]
    else:
        level = "Normal"
        threshold = None
    return RuleResult(
        "R5",
        "TRIGGERED" if level != "Normal" else "OK",
        level,
        ratio,
        threshold,
        f"slow cooling detected (tau ratio {ratio:.2f}x)" if level != "Normal" else "cooling tau within bounds",
        "THRESHOLD" if level != "Normal" else "OK",
        ["ds18b20", "timestamps", "motor_state"],
        source,
    )
