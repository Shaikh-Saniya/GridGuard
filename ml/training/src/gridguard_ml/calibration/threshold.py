"""Threshold calibration for reconstruction-error anomaly detection."""

import numpy as np


def percentile_threshold(validation_errors, percentile=95):
    """Return the percentile threshold used by the published experiment."""
    return float(np.percentile(validation_errors, percentile))


def reconstruction_errors(inputs, reconstructions):
    """Mean squared reconstruction error per window."""
    return np.mean(np.square(inputs - reconstructions), axis=1)
