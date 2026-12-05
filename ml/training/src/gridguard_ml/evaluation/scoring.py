"""Scoring helpers shared by training evaluation and reload checks."""

import numpy as np


def get_risk_category(score):
    if score < 0.10:
        return "LOW"
    elif score < 0.30:
        return "MEDIUM"
    elif score < 0.60:
        return "HIGH"
    else:
        return "CRITICAL"


def anomaly_and_health_scores(reconstruction_errors, threshold):
    anomaly_scores = np.clip(np.asarray(reconstruction_errors) / threshold, 0.0, 1.0)
    health_scores = np.clip(100.0 * (1.0 - anomaly_scores), 0.0, 100.0)
    return anomaly_scores, health_scores
