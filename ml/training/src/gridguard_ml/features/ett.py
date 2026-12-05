"""Feature definitions used by the ETT-based training experiments."""

EXPECTED_FEATURES = ["HUFL", "HULL", "MUFL", "MULL", "LUFL", "LULL", "OT"]

WINDOW_SIZE = 96  # 96 * 15 minutes = 24 hours


def select_features(columns, date_column="date"):
    """Return the expected ETT features present in *columns*.

    Falls back to all numeric columns when the ETT feature names are absent,
    matching the behaviour of the original training script.
    """
    selected = [name for name in EXPECTED_FEATURES if name in columns]
    if selected:
        return selected
    return [name for name in columns if name != date_column]
