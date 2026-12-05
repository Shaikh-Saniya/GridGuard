"""Single-window inference helper used by the reload verification step."""

import numpy as np

from gridguard_ml.evaluation.scoring import get_risk_category


def predict_anomaly(window_raw_df, scaler, model, threshold, features):
    """Score one raw window exactly as the historical training script did."""
    scaled_data = scaler.transform(window_raw_df[features].values)
    flat_input = scaled_data.reshape(1, -1)
    reconstruction = model.predict(flat_input, verbose=0)
    mse = float(np.mean(np.square(flat_input - reconstruction)))

    anomaly_score = float(np.clip(mse / threshold, 0.0, 1.0))
    health_score = float(np.clip(100.0 * (1.0 - anomaly_score), 0.0, 100.0))
    return {
        "reconstruction_error": round(mse, 6),
        "anomaly_score": round(anomaly_score, 4),
        "health_score": round(health_score, 2),
        "risk": get_risk_category(anomaly_score),
        "is_anomaly": bool(mse >= threshold),
    }
