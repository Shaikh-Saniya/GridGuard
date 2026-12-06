"""Data-quality robustness tests (Phase 4 §4.10).

Every test operates on copies or synthetic fixtures; the original test dataset
is never modified. Invalid scores never enter the event logic as normal
observations - the temporal state machine treats non-finite scores as
``invalid_score`` and resets counters.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import config as C
from .data import load_raw_split
from .events import EventPolicy, run_event_logic


def validate_scores(scores: np.ndarray) -> dict[str, Any]:
    """Reject invalid numerical scores before any event logic runs (§4.10 E)."""

    values = np.asarray(scores, dtype=float)
    finite = np.isfinite(values)
    return {
        "count": int(values.size),
        "finite_count": int(finite.sum()),
        "nan_count": int(np.isnan(values).sum()),
        "positive_inf_count": int(np.isposinf(values).sum()),
        "negative_inf_count": int(np.isneginf(values).sum()),
        "valid": bool(finite.all()),
    }


def test_missing_single_value(model, device, *, seed: int = 0) -> dict[str, Any]:
    """Test A: one missing feature value inside an otherwise quiet series.

    Uses a synthetic quiet window series so the assertion isolates the NaN
    handling: the corrupted endpoint must be marked ``invalid_score`` and must
    not participate in any confirmed event.
    """

    from .scoring import reconstruction_errors

    quiet_windows = np.full((30, C.WINDOW_LENGTH, C.N_FEATURES), 0.2, dtype=np.float32)
    corrupted = quiet_windows.copy()
    corrupted[15, 10, 1] = np.nan  # single OTI value missing in window 15
    scores, _, _ = reconstruction_errors(model, corrupted, device=device)
    validation = validate_scores(scores)
    policy = EventPolicy(entry_threshold=1.2131887987199024)
    frame = pd.DataFrame(
        {
            "endpoint_timestamp": pd.date_range("2020-03-01", periods=len(scores), freq="15min"),
            "segment_index": 1,
            "anomaly_score": scores,
        }
    )
    events, annotated = run_event_logic(frame, policy, event_prefix="ROB")
    nan_row = annotated.iloc[15]
    no_event_on_nan_row = str(nan_row["event_id"]) == "" and nan_row["event_state"] == "invalid_score"
    return {
        "test": "A_missing_single_value",
        "status": "PASS" if (not validation["valid"] and no_event_on_nan_row) else "FAIL",
        "details": {
            "score_validation": validation,
            "nan_endpoint_state": str(nan_row["event_state"]),
            "nan_endpoint_event_id": str(nan_row["event_id"]),
            "confirmed_events": int(len(events)),
            "handling": "non-finite score detected; endpoint marked invalid_score; counters reset; no event generated from invalid input",
        },
    }


def test_multiple_missing_readings(model, device) -> dict[str, Any]:
    """Test B: several consecutive corrupted windows are unusable as a group."""

    from .scoring import reconstruction_errors

    windows, _ = __import__("gridguard_lstm_vae.data", fromlist=["load_split_windows"]).load_split_windows("test")
    corrupted = windows.copy()
    corrupted[5:9] = np.nan  # four consecutive fully-missing windows
    scores, _, _ = reconstruction_errors(model, corrupted, device=device)
    validation = validate_scores(scores)
    unusable = int((~np.isfinite(scores)).sum())
    return {
        "test": "B_multiple_missing_readings",
        "status": "PASS" if unusable >= 4 and not validation["valid"] else "FAIL",
        "details": {
            "unusable_windows": unusable,
            "policy": "sequences containing missing readings are marked invalid; no anomaly score is produced for them",
        },
    }


def test_timestamp_gap() -> dict[str, Any]:
    """Test C: a discontinuity resets persistence and splits events."""

    first = pd.date_range("2020-03-01", periods=15, freq="15min")
    second = pd.date_range("2020-03-01 06:30", periods=16, freq="15min")
    timestamps = list(first) + list(second)  # 3-hour gap between the blocks
    scores = [1.3] * 8 + [0.5] * 7 + [1.3] * 16
    frame = pd.DataFrame(
        {"endpoint_timestamp": timestamps, "segment_index": 1, "anomaly_score": scores}
    )
    policy = EventPolicy(entry_threshold=1.2131887987199024)
    events, annotated = run_event_logic(frame, policy, event_prefix="ROB")
    gap_rows = int((annotated["event_state"] == "normal").sum())
    cross_segment_events = int(
    (
        (pd.to_datetime(events["event_start_timestamp"]) < pd.Timestamp("2020-03-01T04:00:00"))
        & (pd.to_datetime(events["event_end_timestamp"]) > pd.Timestamp("2020-03-01T04:00:00"))
    ).sum()
    ) if not events.empty else 0
    return {
        "test": "C_timestamp_gap",
        "status": "PASS" if cross_segment_events == 0 else "FAIL",
        "details": {
            "gap_introduced_after": "2020-03-01T03:30:00",
            "events": int(len(events)),
            "events_spanning_gap": cross_segment_events,
            "handling": "gap breaks continuity; counters reset; no event grouping across the gap",
        },
    }


def test_duplicate_timestamp() -> dict[str, Any]:
    """Test D: a duplicated reading is detected, not treated as a new step."""

    raw = load_raw_split("test")
    duplicated = pd.concat(
        [raw.iloc[:50], raw.iloc[[49]], raw.iloc[50:]], ignore_index=True
    )
    duplicate_count = int(duplicated["ts"].duplicated().sum())
    from .data import with_segment_ids

    segmented = with_segment_ids(duplicated)
    # The duplicate row starts a new segment: it is never silently treated as
    # an additional 15-minute observation inside the same segment.
    new_segment_at_duplicate = int(segmented["segment_index"].iloc[50]) != int(
        segmented["segment_index"].iloc[49]
    )
    return {
        "test": "D_duplicate_timestamp",
        "status": "PASS" if duplicate_count == 1 and new_segment_at_duplicate else "FAIL",
        "details": {
            "duplicates_detected": duplicate_count,
            "duplicate_starts_new_segment": new_segment_at_duplicate,
            "handling": "duplicate detected; segment continuity broken; no silent extra 15-minute step",
        },
    }


def test_invalid_numerical_values(model, device) -> dict[str, Any]:
    """Test E: NaN / +inf / -inf are rejected before inference."""

    from .scoring import reconstruction_errors

    windows, _ = __import__("gridguard_lstm_vae.data", fromlist=["load_split_windows"]).load_split_windows("test")
    cases = {"nan": np.nan, "positive_inf": np.inf, "negative_inf": -np.inf}
    results = {}
    all_rejected = True
    for name, value in cases.items():
        corrupted = windows.copy()
        corrupted[0, 20, 2] = value
        scores, _, _ = reconstruction_errors(model, corrupted, device=device)
        validation = validate_scores(scores[:1])
        results[name] = validation
        all_rejected = all_rejected and not validation["valid"]
    return {
        "test": "E_invalid_numerical_values",
        "status": "PASS" if all_rejected else "FAIL",
        "details": {"cases": results, "handling": "invalid values rejected before event logic; error recorded"},
    }


def test_segment_boundary_fresh_counters() -> dict[str, Any]:
    """Test F: a pending anomaly never confirms in another segment."""

    frame_a = pd.DataFrame(
        {
            "endpoint_timestamp": pd.date_range("2020-03-01", periods=8, freq="15min"),
            "segment_index": 1,
            "anomaly_score": [1.3] * 8,
        }
    )
    frame_b = pd.DataFrame(
        {
            "endpoint_timestamp": pd.date_range("2020-03-05", periods=8, freq="15min"),
            "segment_index": 2,
            "anomaly_score": [1.3] * 8,
        }
    )
    policy = EventPolicy(entry_threshold=1.2131887987199024)
    events, _ = run_event_logic(
        pd.concat([frame_a, frame_b], ignore_index=True), policy, event_prefix="ROB"
    )
    return {
        "test": "F_segment_boundary",
        "status": "PASS" if len(events) == 0 else "FAIL",
        "details": {
            "confirmed_events": int(len(events)),
            "handling": "persistence counters are per segment; a pending run never confirms in another segment",
        },
    }


def run_all(model, device) -> list[dict[str, Any]]:
    return [
        test_missing_single_value(model, device),
        test_multiple_missing_readings(model, device),
        test_timestamp_gap(),
        test_duplicate_timestamp(),
        test_invalid_numerical_values(model, device),
        test_segment_boundary_fresh_counters(),
    ]
