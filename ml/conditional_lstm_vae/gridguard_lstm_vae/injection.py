"""Controlled synthetic fault injection (Phase 4 §4.6).

Injection route (documented, used consistently): perturbations are applied to
**copies of the scaled test segment rows**, where one unit equals one training
feature standard deviation (``INJECTION_LEVELS`` in scaled units). Temperature
changes propagate to the derived feature consistently: raising OTI by ``d``
scaled units raises OTI_ATI_DIFF by ``d * (std_OTI / std_DIFF)`` because the
raw difference changes by the same raw amount as OTI. The original dataset is
never modified; every scenario keeps an unmodified clean counterpart.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np
import pandas as pd

from . import config as C
from .data import load_scaler, with_segment_ids
from .events import EventPolicy, run_event_logic


@dataclass
class Scenario:
    scenario_id: str
    family: str
    pattern: str
    affected_features: list[str]
    level: float
    duration: int
    description: str
    seed: int = C.RANDOM_SEED


def _apply_pattern(
    values: np.ndarray,  # (n_rows, 5) scaled, feature order = C.FEATURE_COLUMNS
    start: int,
    duration: int,
    scenario: Scenario,
    diff_scale_ratio: float,
) -> np.ndarray:
    """Return a modified copy of the scaled rows for one scenario."""

    modified = values.copy()
    end = start + duration
    level = scenario.level
    index = {feature: position for position, feature in enumerate(C.FEATURE_COLUMNS)}
    oti, ati, diff = index["OTI"], index["ATI"], index["OTI_ATI_DIFF"]
    current, voltage = index["CURRENT_AGG"], index["VOLTAGE_AGG"]

    def ramp(step: int, steps: int) -> float:
        return level * (step + 1) / steps

    pattern = scenario.pattern

    if pattern == "oti_gradual":
        for offset in range(duration):
            d = ramp(offset, duration)
            modified[start + offset, oti] += d
            modified[start + offset, diff] += d * diff_scale_ratio
    elif pattern == "oti_sudden":
        modified[start:end, oti] += level
        modified[start:end, diff] += level * diff_scale_ratio
    elif pattern == "diff_abnormal":
        # Ambient drop creates an unusual OTI-ATI difference; the derived
        # feature is recalculated consistently (ATI down by level).
        modified[start:end, ati] -= level
        modified[start:end, diff] += level
    elif pattern == "current_surge":
        spike = min(2, duration)
        modified[start : start + spike, current] += level
    elif pattern == "current_sustained":
        modified[start:end, current] += level
    elif pattern == "current_fluctuation":
        for offset in range(duration):
            sign = 1.0 if offset % 2 == 0 else -1.0
            modified[start + offset, current] += sign * level / 2.0
    elif pattern == "voltage_sag":
        spike = min(2, duration)
        modified[start : start + spike, voltage] -= level
    elif pattern == "voltage_sustained":
        modified[start:end, voltage] -= level
    elif pattern == "voltage_fluctuation":
        for offset in range(duration):
            sign = -1.0 if offset % 2 == 0 else 1.0
            modified[start + offset, voltage] += sign * level / 2.0
    elif pattern == "combined_oti_current":
        modified[start:end, oti] += level
        modified[start:end, diff] += level * diff_scale_ratio
        modified[start:end, current] += level
    elif pattern == "combined_oti_voltage":
        modified[start:end, oti] += level
        modified[start:end, diff] += level * diff_scale_ratio
        modified[start:end, voltage] -= level
    elif pattern == "combined_current_voltage":
        modified[start:end, current] += level
        modified[start:end, voltage] -= level
    elif pattern == "combined_all":
        modified[start:end, oti] += level
        modified[start:end, diff] += level * diff_scale_ratio
        modified[start:end, current] += level
        modified[start:end, voltage] -= level
    elif pattern == "ati_sudden":
        # Context-novelty channel: ambient step (protocol v2; never a fault alert).
        modified[start:end, ati] += level
    elif pattern == "oti_high_low_load":
        # Deliberately unusual joint combination: hot oil under very low load.
        # CURRENT is forced to the scaled value of the historical minimum (22 A
        # -> (22 - 90.18) / 37.18 = -1.83 sigma); OTI raised by `level` with the
        # derived difference recalculated consistently.
        modified[start:end, oti] += level
        modified[start:end, diff] += level * diff_scale_ratio
        modified[start:end, current] = -1.83
    else:
        raise ValueError(f"unknown injection pattern: {pattern}")
    return modified


PATTERN_CATALOG: dict[str, dict[str, Any]] = {
    "oti_gradual": {"family": "temperature", "features": ["OTI", "OTI_ATI_DIFF"], "description": "Gradual oil-temperature increase over the scenario duration; OTI_ATI_DIFF recalculated."},
    "oti_sudden": {"family": "temperature", "features": ["OTI", "OTI_ATI_DIFF"], "description": "Step-like oil-temperature increase; OTI_ATI_DIFF recalculated."},
    "diff_abnormal": {"family": "temperature", "features": ["ATI", "OTI_ATI_DIFF"], "description": "Ambient-temperature drop creating an unusual oil-to-ambient difference; derived feature recalculated consistently."},
    "current_surge": {"family": "current", "features": ["CURRENT_AGG"], "description": "Sudden two-endpoint current spike."},
    "current_sustained": {"family": "current", "features": ["CURRENT_AGG"], "description": "Sustained elevated current over the scenario duration."},
    "current_fluctuation": {"family": "current", "features": ["CURRENT_AGG"], "description": "Controlled alternating current variability."},
    "voltage_sag": {"family": "voltage", "features": ["VOLTAGE_AGG"], "description": "Sudden two-endpoint voltage sag."},
    "voltage_sustained": {"family": "voltage", "features": ["VOLTAGE_AGG"], "description": "Sustained undervoltage over the scenario duration."},
    "voltage_fluctuation": {"family": "voltage", "features": ["VOLTAGE_AGG"], "description": "Controlled alternating voltage variability."},
    "combined_oti_current": {"family": "combined", "features": ["OTI", "OTI_ATI_DIFF", "CURRENT_AGG"], "description": "Rising oil temperature with increased current."},
    "combined_oti_voltage": {"family": "combined", "features": ["OTI", "OTI_ATI_DIFF", "VOLTAGE_AGG"], "description": "Rising oil temperature with voltage sag."},
    "combined_current_voltage": {"family": "combined", "features": ["CURRENT_AGG", "VOLTAGE_AGG"], "description": "Increased current with voltage sag."},
    "combined_all": {"family": "combined", "features": ["OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"], "description": "Rising oil temperature, increased current and voltage sag together."},
}


def build_scenarios() -> list[Scenario]:
    """Deterministic scenario matrix (§4.6): all 13 patterns at level 3.0 with
    duration 8, plus full level x duration sweeps for two core patterns."""

    scenarios: list[Scenario] = []
    counter = 1
    for pattern, meta in PATTERN_CATALOG.items():
        scenarios.append(
            Scenario(
                scenario_id=f"S{counter:03d}",
                family=meta["family"],
                pattern=pattern,
                affected_features=list(meta["features"]),
                level=3.0,
                duration=8,
                description=meta["description"],
            )
        )
        counter += 1
    for pattern in ("oti_sudden", "current_surge"):
        meta = PATTERN_CATALOG[pattern]
        for level in C.INJECTION_LEVELS:
            for duration in C.INJECTION_DURATIONS:
                if level == 3.0 and duration == 8:
                    continue  # already registered
                scenarios.append(
                    Scenario(
                        scenario_id=f"S{counter:03d}",
                        family=meta["family"],
                        pattern=pattern,
                        affected_features=list(meta["features"]),
                        level=float(level),
                        duration=int(duration),
                        description=meta["description"],
                    )
                )
                counter += 1
    return scenarios


def load_test_segment(segment_index: int | None = None) -> tuple[int, pd.DataFrame]:
    """Return (segment_index, scaled rows) for a long continuous test segment."""

    scaled = load_scaled_test()
    counts = scaled.groupby("segment_index").size().sort_values(ascending=False)
    if segment_index is None:
        segment_index = int(counts.index[0])
    rows = scaled.loc[scaled["segment_index"] == segment_index].copy()
    rows = rows.sort_values("ts").reset_index(drop=True)
    return segment_index, rows


def load_scaled_test() -> pd.DataFrame:
    from pathlib import Path

    path = C.scaled_split_path("test")
    frame = pd.read_csv(path)
    frame = frame.rename(columns={"DeviceTimeStamp": "ts"})
    frame["ts"] = pd.to_datetime(frame["ts"], format="ISO8601")
    minutes = frame["ts"].diff().dt.total_seconds().div(60.0)
    frame["segment_index"] = minutes.ne(float(C.SAMPLING_INTERVAL_MINUTES)).cumsum().astype(int)
    return frame


def select_injection_point(
    model,
    *,
    device,
    policy: EventPolicy,
    quiet_endpoints: int = 12,
) -> tuple[int | None, int | None, str]:
    """Choose a deterministic injection point where the clean counterpart is quiet.

    The test partition's seasonal shift places many endpoints above the frozen
    calibration threshold, so the naive choice (largest segment) can fall
    inside an already-open event, making detection attribution impossible.
    This search picks the first segment/row where the clean counterpart shows
    ``quiet_endpoints`` consecutive non-event endpoints and enough raw context
    exists for every scenario duration. Purely a location choice: it does not
    tune the model or the threshold.
    """

    from .scoring import score_split

    frame, _, _ = score_split(model, "test", device=device)
    _, annotated = run_event_logic(frame, policy, event_prefix="SEL", partition="test")
    states = annotated["event_state"].to_numpy()
    segments = annotated["segment_index"].to_numpy()

    run = 0
    for index in range(len(states)):
        run = run + 1 if states[index] == "normal" else 0
        if run < quiet_endpoints:
            continue
        segment = int(segments[index])
        position_in_segment = int((segments[: index + 1] == segment).sum()) - 1
        injection_start_row = position_in_segment + C.WINDOW_LENGTH
        _, rows = load_test_segment(segment)
        max_duration = max(C.INJECTION_DURATIONS)
        if injection_start_row + max_duration <= len(rows):
            return (
                segment,
                injection_start_row,
                (
                    f"first test-segment location with {quiet_endpoints} consecutive "
                    "clean non-event endpoints and sufficient raw context"
                ),
            )
    return None, None, "no quiet location found; falling back to the largest segment"


def run_injection_scenarios(
    model,
    *,
    device,
    policy: EventPolicy,
    segment_index: int | None = None,
    injection_start_row: int = 150,
    scenarios: list[Scenario] | None = None,
    auto_select_point: bool = True,
) -> dict[str, Any]:
    """Score clean vs injected copies and apply the frozen threshold (§4.6.8)."""

    from .scoring import reconstruction_errors

    scaler = load_scaler()
    means = np.asarray(scaler["mean"], dtype=float)
    stds = np.asarray(scaler["scale"], dtype=float)
    diff_scale_ratio = float(stds[C.FEATURE_COLUMNS.index("OTI")] / stds[C.FEATURE_COLUMNS.index("OTI_ATI_DIFF")])

    point_rationale = "explicitly provided location"
    if segment_index is None and auto_select_point:
        segment_index, injection_start_row, point_rationale = select_injection_point(
            model, device=device, policy=policy
        )
    if segment_index is None:
        segment_index, rows_probe = load_test_segment(None)
        injection_start_row = 150
        point_rationale = "fallback: largest segment, row 150"
    _, rows = load_test_segment(segment_index)
    values = rows[list(C.FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    timestamps = rows["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S").to_numpy()
    n_rows = len(rows)

    # Clean baseline for the same segment (windows rebuilt identically).
    clean_windows = _build_windows(values)
    clean_scores, clean_feature_errors, _ = reconstruction_errors(
        model, clean_windows, device=device
    )
    clean_endpoints = timestamps[C.WINDOW_LENGTH - 1 :]
    clean_frame = pd.DataFrame(
        {
            "endpoint_timestamp": clean_endpoints,
            "segment_index": segment_index,
            "anomaly_score": clean_scores,
        }
    )
    clean_events, clean_annotated = run_event_logic(
        clean_frame, policy, event_prefix="CLEAN", partition="test"
    )

    results: list[dict[str, Any]] = []
    scenarios = scenarios or build_scenarios()
    injection_start_ts = pd.Timestamp(timestamps[injection_start_row])

    for scenario in scenarios:
        if injection_start_row + scenario.duration > n_rows:
            continue
        injected_values = _apply_pattern(
            values, injection_start_row, scenario.duration, scenario, diff_scale_ratio
        )
        injected_windows = _build_windows(injected_values)
        injected_scores, injected_feature_errors, _ = reconstruction_errors(
            model, injected_windows, device=device
        )
        injected_frame = pd.DataFrame(
            {
                "endpoint_timestamp": clean_endpoints,
                "segment_index": segment_index,
                "anomaly_score": injected_scores,
            }
        )
        injected_events, injected_annotated = run_event_logic(
            injected_frame, policy, event_prefix="INJ", partition="test"
        )

        mask = np.arange(len(clean_endpoints)) >= (
            injection_start_row - C.WINDOW_LENGTH + 1
        )
        start_window_idx = injection_start_row - C.WINDOW_LENGTH + 1
        detection_idx = _first_confirmed_detection(
            injected_events, injection_start_ts, clean_endpoints
        )
        detected = detection_idx is not None
        detection_delay = None
        if detected:
            detection_delay = (
                pd.Timestamp(injected_events.iloc[detection_idx]["confirmation_timestamp"])
                - injection_start_ts
            ).total_seconds()
            detection_delay = float(detection_delay / 60.0)

        during = slice(start_window_idx, start_window_idx + scenario.duration)
        event_active_at_start = _event_active_at(injected_events, injection_start_ts)
        results.append(
            {
                "scenario_id": scenario.scenario_id,
                "family": scenario.family,
                "pattern": scenario.pattern,
                "affected_features": ",".join(scenario.affected_features),
                "level": scenario.level,
                "duration_endpoints": scenario.duration,
                "duration_minutes": scenario.duration * C.SAMPLING_INTERVAL_MINUTES,
                "segment_index": segment_index,
                "injection_start_timestamp": injection_start_ts.isoformat(),
                "seed": scenario.seed,
                "clean_mean_score_during": float(
                    clean_scores[during].mean()
                )
                if during.stop <= len(clean_scores)
                else float("nan"),
                "injected_mean_score_during": float(injected_scores[during].mean()),
                "clean_peak_score": float(clean_scores.max()),
                "injected_peak_score": float(injected_scores.max()),
                "score_uplift_during": float(
                    injected_scores[during].mean() - clean_scores[during].mean()
                ),
                "first_exceeding_endpoint": _first_exceeding_endpoint(
                    injected_annotated, injection_start_ts
                ),
                "first_confirmed_event": (
                    injected_events.iloc[detection_idx]["event_id"]
                    if detected
                    else None
                ),
                "first_confirmed_detection_time": (
                    injected_events.iloc[detection_idx]["confirmation_timestamp"]
                    if detected
                    else None
                ),
                "detection_status": "detected" if detected else "not_detected",
                "detection_delay_minutes": detection_delay,
                "event_active_at_injection_start": event_active_at_start,
                "clean_event_count": int(len(clean_events)),
                "injected_event_count": int(len(injected_events)),
                "event_began_before_injection": _event_began_before_injection(
                    injected_events, injection_start_ts
                ),
                "event_continued_after_injection": _event_continued_after(
                    injected_events, injection_start_ts, scenario.duration
                ),
                "injected_mean_feature_errors": {
                    feature: float(injected_feature_errors[:, index].mean())
                    for index, feature in enumerate(C.FEATURE_COLUMNS)
                },
                "clean_mean_feature_errors": {
                    feature: float(clean_feature_errors[:, index].mean())
                    for index, feature in enumerate(C.FEATURE_COLUMNS)
                },
            }
        )

    return {
        "segment_index": segment_index,
        "segment_rows": int(n_rows),
        "injection_start_row": int(injection_start_row),
        "injection_start_timestamp": injection_start_ts.isoformat(),
        "injection_point_rationale": point_rationale,
        "diff_scale_ratio": diff_scale_ratio,
        "clean_frame": clean_frame,
        "clean_events": clean_events,
        "injected_frames": {"scores": injected_scores},
        "results": results,
    }


def _build_windows(values: np.ndarray) -> np.ndarray:
    windows = [
        values[start : start + C.WINDOW_LENGTH]
        for start in range(0, len(values) - C.WINDOW_LENGTH + 1)
    ]
    return np.stack(windows)


def _first_confirmed_detection(
    events: pd.DataFrame, injection_start_ts: pd.Timestamp, endpoints: np.ndarray
) -> int | None:
    """First event whose confirmed activity begins during the injection window.

    Events that began *before* the injection are pre-existing anomaly
    candidates; they are flagged separately and never counted as detections of
    the injected change.
    """

    if events.empty:
        return None
    for index, event in events.iterrows():
        start = pd.Timestamp(event["event_start_timestamp"])
        if start >= injection_start_ts:
            return index
    return None


def _first_exceeding_endpoint(annotated: pd.DataFrame, injection_start_ts: pd.Timestamp) -> str | None:
    exceeds = annotated.loc[
        (annotated["exceeds_entry"]) & (pd.to_datetime(annotated["endpoint_timestamp"]) >= injection_start_ts),
        "endpoint_timestamp",
    ]
    return str(exceeds.iloc[0]) if len(exceeds) else None


def _event_active_at(events: pd.DataFrame, injection_start_ts: pd.Timestamp) -> bool:
    if events.empty:
        return False
    starts = pd.to_datetime(events["event_start_timestamp"])
    ends = pd.to_datetime(events["event_end_timestamp"])
    return bool(((starts <= injection_start_ts) & (ends >= injection_start_ts)).any())


def _event_began_before_injection(events: pd.DataFrame, injection_start_ts: pd.Timestamp) -> bool:
    if events.empty:
        return False
    return bool((pd.to_datetime(events["event_start_timestamp"]) < injection_start_ts).any())


def _event_continued_after(
    events: pd.DataFrame, injection_start_ts: pd.Timestamp, duration: int
) -> bool:
    if events.empty:
        return False
    injection_end = injection_start_ts + pd.Timedelta(minutes=duration * C.SAMPLING_INTERVAL_MINUTES)
    return bool((pd.to_datetime(events["event_end_timestamp"]) > injection_end).any())
