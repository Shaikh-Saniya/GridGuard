def get_health_status(health_score: float) -> str:
    if health_score > 75:
        return "Healthy"
    if health_score >= 50:
        return "Warning"
    return "Critical"