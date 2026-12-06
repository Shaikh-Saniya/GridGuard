from app.motor.config import load_motor_config
from app.motor.rules.types import RuleResult


def evaluate_r1(t_amb, baseline, source, cfg=None):
    cfg = cfg or load_motor_config()
    rule_cfg = cfg.rules["R1"]
    if t_amb is None:
        return RuleResult(
            "R1",
            "UNAVAILABLE",
            None,
            None,
            None,
            "DHT22 temperature unavailable",
            "INVALID_INPUT",
            ["dht22_temperature"],
            source,
        )
    threshold = None
    level = "Normal"
    reason = "ambient temperature within bounds"
    delta = (t_amb - baseline.mean) if baseline is not None else 0.0

    if t_amb >= rule_cfg["crit_abs_C"] or (
        baseline is not None and delta >= rule_cfg["crit_delta_over_baseline_C"]
    ):
        level = "Critical"
        threshold = (
            rule_cfg["crit_abs_C"]
            if t_amb >= rule_cfg["crit_abs_C"]
            else round(baseline.mean + rule_cfg["crit_delta_over_baseline_C"], 2)
        )
        reason = (
            f"ambient temperature {t_amb:.1f} C exceeded critical threshold"
            if baseline is None
            else f"ambient temperature {t_amb:.1f} C (+{delta:.1f} C vs baseline {baseline.mean:.1f} C) exceeded critical threshold"
        )
    elif t_amb >= rule_cfg["warn_abs_C"] or (
        baseline is not None and delta >= rule_cfg["warn_delta_over_baseline_C"]
    ):
        level = "Warning"
        threshold = (
            rule_cfg["warn_abs_C"]
            if t_amb >= rule_cfg["warn_abs_C"]
            else round(baseline.mean + rule_cfg["warn_delta_over_baseline_C"], 2)
        )
        reason = (
            f"ambient temperature {t_amb:.1f} C exceeded warning threshold"
            if baseline is None
            else f"ambient temperature {t_amb:.1f} C (+{delta:.1f} C vs baseline {baseline.mean:.1f} C) exceeded warning threshold"
        )

    return RuleResult(
        "R1",
        "TRIGGERED" if level != "Normal" else "OK",
        level,
        t_amb,
        threshold,
        reason,
        "THRESHOLD" if level != "Normal" else "OK",
        ["dht22_temperature"],
        source,
    )
