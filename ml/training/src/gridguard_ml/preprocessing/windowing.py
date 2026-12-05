"""Sliding-window construction for time-series autoencoders."""

import numpy as np


def create_sliding_windows(data_array, timestamps_array, window_size=96):
    """Build overlapping windows and track the timestamp at each window end."""
    windows = []
    window_timestamps = []
    for i in range(len(data_array) - window_size + 1):
        windows.append(data_array[i : i + window_size])
        window_timestamps.append(timestamps_array[i + window_size - 1])
    return np.array(windows), np.array(window_timestamps)
