from app.modules.motor.config import load_motor_config
from app.modules.motor.rules.types import RuleResult


def evaluate_r2(t_amb, current_mA, rated_current_mA, source, cfg=None):
    cfg = cfg or load_motor_config()
    rule_cfg = cfg.rules["R2"]
    if t_amb is None or current_mA is None:
        return RuleResult("R2", "UNAVAILABLE", None, None, None, "ambient or current unavailable", "INVALID_INPUT", ["dht22_temperature", "ina219"], source)
    factor = current_mA / rated_current_mA
    if t_amb >= rule_cfg["ambient_crit_C"] and factor >= rule_cfg["current_crit_fraction_of_rated"]:
        level = "Critical"
        threshold = rule_cfg["current_crit_fraction_of_rated"]
        reason = "high load and high ambient temperature"
    elif t_amb >= rule_cfg["ambient_warn_C"] and factor >= rule_cfg["current_warn_fraction_of_rated"]:
        level = "Warning"
        threshold = rule_cfg["current_warn_fraction_of_rated"]
        reason = "combined high load and ambient warning"
    else:
        level = "Normal"
        threshold = None
        reason = "load and ambient within combined bounds"
    return RuleResult("R2", "TRIGGERED" if level != "Normal" else "OK", level, factor, threshold, reason, "THRESHOLD" if level != "Normal" else "OK", ["dht22_temperature", "ina219"], source)
