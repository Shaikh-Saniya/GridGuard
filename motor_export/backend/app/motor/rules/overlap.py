def effective_r1_weight(r1_result, r2_result, cfg):
    level = getattr(r1_result, "level", None)
    if level in ("Warning", "Critical"):
        return float(cfg.health.get("deductions", {}).get("R1", {}).get(level, 0.0))
    return 0.0
