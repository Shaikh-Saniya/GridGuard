def effective_r1_weight(r1_result, r2_result, cfg):
    if cfg.health["overlap"]["R2_suppresses_R1_penalty"] and r2_result.level in ("Warning", "Critical"):
        return 0.0
    return cfg.health["weights"]["R1"]
