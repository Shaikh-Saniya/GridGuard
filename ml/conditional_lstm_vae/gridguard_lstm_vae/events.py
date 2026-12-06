"""Temporal anomaly-event confirmation for Layer 2 (Phase 3 §3.9).

State machine over scored window endpoints (not raw sensor readings):

* Entry threshold: an endpoint is an exceedance when ``score > T_enter``.
* Persistence: ``n_enter`` consecutive exceedances confirm an event.
* Hysteresis: an active event stays open while ``score >= T_exit``
  (``T_exit = exit_ratio * T_enter``); it closes after ``n_exit`` consecutive
  below-exit endpoints.
* Counter resets: timestamp gaps, segment boundaries, partition boundaries and
  invalid/missing scores never carry counters or events.
* Event grouping: consecutive confirmed activity forms one event; events never
  span a gap or a segment boundary.

This module is the single event-state implementation shared by the Phase 3
calibration replay and the Phase 5 runtime module.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import math
from typing import Any

import numpy as np
import pandas as pd

from . import config as C


@dataclass(frozen=True)
class EventPolicy:
    """Frozen temporal alert-confirmation policy."""

    entry_threshold: float
    exit_ratio: float = C.EXIT_THRESHOLD_RATIO
    n_enter: int = C.N_ENTER
    n_exit: int = C.N_EXIT
    sampling_interval_minutes: int = C.SAMPLING_INTERVAL_MINUTES

    @property
    def exit_threshold(self) -> float:
        return float(self.exit_ratio) * float(self.entry_threshold)

    def as_dict(self) -> dict[str, Any]:
        return {
            "entry_threshold": float(self.entry_threshold),
            "exit_ratio": float(self.exit_ratio),
            "exit_threshold": float(self.exit_threshold),
            "n_enter": int(self.n_enter),
            "n_exit": int(self.n_exit),
            "sampling_interval_minutes": int(self.sampling_interval_minutes),
        }


class EndpointEventTracker:
    """Incremental form of :func:`run_event_logic` for one device stream.

    Implements exactly the same rules (entry exceedance, ``n_enter``
    persistence, hysteresis with ``n_exit`` release, resets on timestamp gaps
    and invalid scores) so the Phase 5 runtime and the Phase 3 calibration
    replay share one event-state implementation. Equivalence with the batch
    implementation is verified by ``scripts/test_phase5_runtime.py``.
    """

    def __init__(
        self,
        policy: EventPolicy,
        *,
        event_prefix: str = "L2",
        model_version: str = "",
        threshold_config_version: str = "",
    ) -> None:
        self.policy = policy
        self.event_prefix = event_prefix
        self.model_version = model_version
        self.threshold_config_version = threshold_config_version
        self.reset()

    def reset(self) -> None:
        self.previous_ts: pd.Timestamp | None = None
        self.pending_count = 0
        self.pending_start_ts: pd.Timestamp | None = None
        self.active_event: dict[str, Any] | None = None
        self.exit_count = 0
        self.event_counter = 0
        self.confirmed_events: list[dict[str, Any]] = []

    def _confirm(self, confirmation_ts: pd.Timestamp) -> dict[str, Any]:
        self.event_counter += 1
        event = {
            "event_id": f"{self.event_prefix}-E{self.event_counter:03d}",
            "event_start_timestamp": self.pending_start_ts.isoformat(),
            "confirmation_timestamp": confirmation_ts.isoformat(),
            "entry_threshold": float(self.policy.entry_threshold),
            "exit_threshold": float(self.policy.exit_threshold),
            "n_enter": int(self.policy.n_enter),
            "n_exit": int(self.policy.n_exit),
            "model_version": self.model_version,
            "threshold_config_version": self.threshold_config_version,
        }
        self.active_event = {**event, "last_active_ts": confirmation_ts}
        self.confirmed_events.append(event)
        return event

    def _close(self, end_ts: pd.Timestamp, reason: str) -> dict[str, Any] | None:
        if self.active_event is None:
            return None
        event = {
            **self.active_event,
            "event_end_timestamp": end_ts.isoformat(),
            "end_status": reason,
        }
        self.active_event = None
        self.exit_count = 0
        return event

    def update(self, endpoint_timestamp: pd.Timestamp, score: float | None) -> dict[str, Any]:
        """Feed one scored endpoint; returns the per-endpoint decision."""

        timestamp = pd.Timestamp(endpoint_timestamp)
        valid = score is not None and math.isfinite(float(score))
        result: dict[str, Any] = {
            "endpoint_timestamp": timestamp.isoformat(),
            "score": float(score) if valid else None,
            "exceeds_entry": False,
            "event_state": "normal",
            "event_id": "",
            "event_confirmed": None,
            "event_closed": None,
        }

        # Reset rules: gap or invalid score (§3.9.D).
        if self.previous_ts is not None and (timestamp - self.previous_ts) != pd.Timedelta(
            minutes=self.policy.sampling_interval_minutes
        ):
            closed = self._close(self.previous_ts, "closed_at_timestamp_gap")
            if closed:
                result["event_closed"] = closed
            self.pending_count = 0
            self.pending_start_ts = None
            self.exit_count = 0
        if not valid:
            if self.active_event is not None:
                closed = self._close(timestamp, "closed_at_invalid_score")
                if closed:
                    result["event_closed"] = closed
            self.pending_count = 0
            self.pending_start_ts = None
            self.exit_count = 0
            self.previous_ts = None
            result["event_state"] = "invalid_score"
            return result

        self.previous_ts = timestamp
        exceeds = float(score) > self.policy.entry_threshold
        below_exit = float(score) < self.policy.exit_threshold
        result["exceeds_entry"] = exceeds

        if self.active_event is None:
            if exceeds:
                if self.pending_count == 0:
                    self.pending_start_ts = timestamp
                self.pending_count += 1
                if self.pending_count >= self.policy.n_enter:
                    event = self._confirm(timestamp)
                    result["event_state"] = "event_exceedance"
                    result["event_id"] = event["event_id"]
                    result["event_confirmed"] = event
                else:
                    result["event_state"] = "pending_exceedance"
            else:
                self.pending_count = 0
                self.pending_start_ts = None
                result["event_state"] = "normal"
            return result

        # Active event.
        self.active_event["last_active_ts"] = timestamp
        result["event_id"] = self.active_event["event_id"]
        if exceeds:
            self.exit_count = 0
            result["event_state"] = "event_exceedance"
        elif below_exit:
            self.exit_count += 1
            result["event_state"] = "exit_counting"
            if self.exit_count >= self.policy.n_exit:
                closed = self._close(timestamp, "closed_by_exit_rule")
                result["event_closed"] = closed
                self.pending_count = 0
                self.pending_start_ts = None
        else:
            self.exit_count = 0
            result["event_state"] = "event_hysteresis"
        return result


def _prepare_frame(frame: pd.DataFrame) -> pd.DataFrame:
    required = {"endpoint_timestamp", "segment_index", "anomaly_score"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"event frame missing columns: {sorted(missing)}")
    prepared = frame.reset_index(drop=True).copy()
    prepared["_source_order"] = np.arange(len(prepared))
    prepared["endpoint_timestamp"] = pd.to_datetime(prepared["endpoint_timestamp"])
    prepared = prepared.sort_values(
        ["segment_index", "endpoint_timestamp"], kind="mergesort"
    ).reset_index(drop=True)
    prepared["anomaly_score"] = pd.to_numeric(prepared["anomaly_score"], errors="coerce")
    return prepared


def _event_feature_summary(frame: pd.DataFrame, indices: np.ndarray) -> tuple[dict[str, float], str]:
    feature_columns = [
        column for column in frame.columns if column.startswith("feature_mse_")
    ]
    if not feature_columns:
        return {}, ""
    matrix = frame.loc[indices, feature_columns].to_numpy(dtype=float)
    means = matrix.mean(axis=0)
    summary = {
        column.replace("feature_mse_", ""): float(value)
        for column, value in zip(feature_columns, means)
    }
    dominant = max(summary, key=summary.get) if summary else ""
    return summary, dominant


def run_event_logic(
    frame: pd.DataFrame,
    policy: EventPolicy,
    *,
    event_prefix: str = "CAL",
    partition: str = "",
    model_version: str = "",
    threshold_config_version: str = "",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Run the temporal confirmation logic.

    Returns ``(events, annotated_endpoints)`` where ``events`` has one row per
    confirmed event and ``annotated_endpoints`` carries per-endpoint flags
    (``exceeds_entry``, ``below_exit``, ``event_id``, ``event_state``) in the
    original input order.
    """

    prepared = _prepare_frame(frame)
    scores = prepared["anomaly_score"].to_numpy(dtype=float)
    timestamps = prepared["endpoint_timestamp"].to_numpy()
    segments = prepared["segment_index"].to_numpy()
    interval = np.timedelta64(policy.sampling_interval_minutes * 60, "s")

    n = len(prepared)
    states = np.empty(n, dtype=object)
    event_ids = np.empty(n, dtype=object)
    exceeds = np.zeros(n, dtype=bool)
    below_exit = np.zeros(n, dtype=bool)

    events: list[dict[str, Any]] = []
    event_counter = 0

    current_segment: int | None = None
    previous_ts: np.datetime64 | None = None
    pending_count = 0
    pending_start_idx: int | None = None
    active: dict[str, Any] | None = None
    exit_count = 0

    def close_event(end_status: str, close_idx: int | None) -> None:
        nonlocal active, exit_count
        if active is None:
            return
        start_idx = int(active["start_idx"])
        confirm_idx = int(active["confirm_idx"])
        end_idx = int(active["last_active_idx"])
        indices = np.arange(start_idx, end_idx + 1)
        event_scores = scores[indices]
        exceedance_indices = indices[scores[indices] > policy.entry_threshold]
        feature_summary, dominant = _event_feature_summary(prepared, indices)
        start_ts = pd.Timestamp(timestamps[start_idx])
        end_ts = pd.Timestamp(timestamps[end_idx])
        close_ts = (
            pd.Timestamp(timestamps[close_idx]) if close_idx is not None else pd.NaT
        )
        events.append(
            {
                "event_id": f"{event_prefix}-E{event_counter:03d}",
                "partition": partition
                or (
                    str(prepared["partition"].iloc[start_idx])
                    if "partition" in prepared.columns
                    else ""
                ),
                "segment_index": int(segments[start_idx]),
                "final_segment_id": (
                    int(prepared["final_segment_id"].iloc[start_idx])
                    if "final_segment_id" in prepared.columns
                    else None
                ),
                "entry_threshold": float(policy.entry_threshold),
                "exit_threshold": float(policy.exit_threshold),
                "exit_ratio": float(policy.exit_ratio),
                "n_enter": int(policy.n_enter),
                "n_exit": int(policy.n_exit),
                "event_start_timestamp": start_ts.isoformat(),
                "confirmation_timestamp": pd.Timestamp(timestamps[confirm_idx]).isoformat(),
                "event_end_timestamp": end_ts.isoformat(),
                "close_timestamp": None if pd.isna(close_ts) else close_ts.isoformat(),
                "end_status": end_status,
                "anomalous_endpoints": int(len(exceedance_indices)),
                "active_endpoints": int(len(indices)),
                "event_duration_minutes": float(
                    (end_ts - start_ts).total_seconds() / 60.0
                ),
                "confirmation_delay_minutes": float(
                    (
                        pd.Timestamp(timestamps[confirm_idx]) - start_ts
                    ).total_seconds()
                    / 60.0
                ),
                "peak_anomaly_score": float(np.max(event_scores)),
                "mean_anomaly_score": float(np.mean(event_scores)),
                "event_mean_feature_mse": feature_summary,
                "dominant_feature": dominant,
                "model_version": model_version,
                "threshold_config_version": threshold_config_version,
            }
        )
        active = None
        exit_count = 0

    for index in range(n):
        score = scores[index]
        timestamp = timestamps[index]
        segment = int(segments[index])
        valid = bool(math.isfinite(score))

        # Counter reset rules (§3.9.D).
        reset_reason: str | None = None
        if current_segment is not None and segment != current_segment:
            reset_reason = "segment_boundary"
        elif previous_ts is not None and (timestamp - previous_ts) != interval:
            reset_reason = "timestamp_gap"
        if not valid:
            reset_reason = "invalid_score"

        if reset_reason is not None:
            if active is not None:
                close_event(f"closed_at_{reset_reason}", index)
            pending_count = 0
            pending_start_idx = None
            exit_count = 0
            if not valid:
                states[index] = "invalid_score"
                event_ids[index] = ""
                current_segment = None
                previous_ts = None
                continue

        current_segment = segment
        previous_ts = timestamp

        if valid:
            exceeds[index] = score > policy.entry_threshold
            below_exit[index] = score < policy.exit_threshold

        if active is None:
            if valid and exceeds[index]:
                if pending_count == 0:
                    pending_start_idx = index
                pending_count += 1
                states[index] = (
                    "pending_exceedance"
                    if pending_count < policy.n_enter
                    else "event_active"
                )
                if pending_count >= policy.n_enter:
                    event_counter += 1
                    active = {
                        "start_idx": pending_start_idx,
                        "confirm_idx": index,
                        "last_active_idx": index,
                    }
                    exit_count = 0
                else:
                    states[index] = "pending_exceedance"
            else:
                pending_count = 0
                pending_start_idx = None
                states[index] = "normal" if valid else "invalid_score"
            event_ids[index] = ""
            continue

        # Active event.
        if valid and exceeds[index]:
            exit_count = 0
            active["last_active_idx"] = index
            states[index] = "event_exceedance"
        elif valid and below_exit[index]:
            exit_count += 1
            states[index] = "exit_counting"
            if exit_count >= policy.n_exit:
                close_event("closed_by_exit_rule", index)
        else:
            # Hysteresis band: exit <= score <= entry keeps the event open.
            exit_count = 0
            active["last_active_idx"] = index
            states[index] = "event_hysteresis"
        event_ids[index] = ""

    if active is not None:
        close_event("censored_at_data_end", None)

    # Post-annotation: assign event ids to the endpoint span of each event.
    for event in events:
        start_ts = np.datetime64(event["event_start_timestamp"])
        end_ts = np.datetime64(event["event_end_timestamp"])
        mask = (timestamps >= start_ts) & (timestamps <= end_ts) & (
            segments == event["segment_index"]
        )
        for idx in np.flatnonzero(mask):
            event_ids[idx] = event["event_id"]
            states[idx] = (
                "event_exceedance" if scores[idx] > policy.entry_threshold else "event_hysteresis"
            )

    annotated = prepared.copy()
    annotated["exceeds_entry"] = exceeds
    annotated["below_exit"] = below_exit
    annotated["event_id"] = [str(value) for value in event_ids]
    annotated["event_state"] = [str(value) for value in states]
    annotated = annotated.sort_values("_source_order").drop(columns=["_source_order"])

    events_frame = pd.DataFrame(events)
    return events_frame, annotated
