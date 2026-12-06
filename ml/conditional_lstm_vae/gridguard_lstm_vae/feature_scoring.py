"""Version D - independent per-feature anomaly scoring and event logic.

This module is a separate, versioned scoring path.  It does not replace the
frozen combined ``C_max`` baseline and it is not the default production runtime
path.

Design
------
* The four transformer-fault channels are scored independently:
  ``OTI``, ``OTI_ATI_DIFF``, ``CURRENT_AGG`` and ``VOLTAGE_AGG``.
* ``ATI`` is context novelty only and never contributes a transformer-fault
  alert.
* Each feature has its own threshold, calibrated from inner out-of-fold normal
  reconstruction errors only.
* Each feature has its own temporal event state machine using the existing
  frozen policy values ``N_ENTER=9``, ``EXIT_RATIO=0.80`` and ``N_EXIT=3``.
* A crossing on one feature is never masked by another feature's score.  The
  union event is the OR of the independent feature events.

The primary threshold policy is pre-registered: a family-wise 2.5% target is
split across the four alert channels (Bonferroni), so each feature uses the
99.375th percentile of its own inner OOF normal score distribution.  This is a
design choice, not a threshold selected from outer-month results.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from . import config as C
from .events import EndpointEventTracker, EventPolicy, run_event_logic
from .scoring_versions import MAD_TO_SIGMA, SCALE_FLOOR

FEATURE_SCORE_VERSION = "D_featurewise_v1"
CONTEXT_FEATURE = "ATI"
ALERT_FEATURES: tuple[str, ...] = tuple(
    feature for feature in C.FEATURE_COLUMNS if feature != CONTEXT_FEATURE
)
FAMILY_WISE_TARGET_PCT = 2.5
FEATURE_THRESHOLD_PERCENTILE = 100.0 - FAMILY_WISE_TARGET_PCT / len(ALERT_FEATURES)
THRESHOLD_FAMILY = "per_feature_empirical_percentile"
THRESHOLD_POLICY = "bonferroni_familywise_2_5pct"


def _feature_threshold_map(
    thresholds: Mapping[str, Any],
    *,
    included: Sequence[str] = ALERT_FEATURES,
) -> dict[str, float]:
    """Accept either a calibration payload or a feature -> value/dict mapping."""

    payload: Mapping[str, Any] = thresholds
    if isinstance(payload, Mapping) and "thresholds" in payload:
        payload = payload["thresholds"]  # type: ignore[assignment]
    result: dict[str, float] = {}
    for feature in included:
        if feature not in payload:
            raise KeyError(f"missing feature threshold for {feature}")
        value = payload[feature]
        if isinstance(value, Mapping):
            value = value["threshold_value"]
        result[feature] = float(value)
    return result


def feature_threshold_values(
    thresholds: Mapping[str, Any],
    *,
    included: Sequence[str] = ALERT_FEATURES,
) -> dict[str, float]:
    """Public accessor for the calibrated per-feature threshold values."""

    return _feature_threshold_map(thresholds, included=included)


def _robust_scale(values: np.ndarray) -> tuple[float, float, float, str]:
    """Return ``(median, mad, robust_scale, method)`` with documented fallback."""

    finite = values[np.isfinite(values)]
    if finite.size == 0:
        return 0.0, 0.0, SCALE_FLOOR, "insufficient"
    median = float(np.median(finite))
    mad = float(np.median(np.abs(finite - median)))
    method = "mad"
    robust_scale = mad * MAD_TO_SIGMA
    if robust_scale <= SCALE_FLOOR:
        q25, q75 = np.percentile(finite, [25, 75])
        robust_scale = float((q75 - q25) / 1.349)
        method = "iqr"
    if robust_scale <= SCALE_FLOOR:
        robust_scale = max(float(np.mean(finite)) * 0.1, SCALE_FLOOR)
        method = "mean_fraction_floor"
    return median, mad, float(max(robust_scale, SCALE_FLOOR)), method


def calibrate_feature_thresholds(
    z_matrix: np.ndarray,
    feature_names: Sequence[str],
    *,
    included: Sequence[str] = ALERT_FEATURES,
    percentile: float = FEATURE_THRESHOLD_PERCENTILE,
) -> dict[str, Any]:
    """Calibrate one independent threshold per alert feature.

    The input must be normal inner-OOF normalised feature scores
    ``Z_f = max(0, (E_f - median_f) / robust_scale_f)``.  No outer-month data
    may be supplied here.
    """

    if not 0.0 < float(percentile) < 100.0:
        raise ValueError("percentile must be strictly between 0 and 100")
    matrix = np.asarray(z_matrix, dtype=float)
    if matrix.ndim != 2:
        raise ValueError("z_matrix must be two-dimensional")
    if matrix.shape[1] != len(feature_names):
        raise ValueError("z_matrix columns do not match feature_names")

    thresholds: dict[str, Any] = {}
    for feature in included:
        if feature not in feature_names:
            raise KeyError(f"feature {feature} is not in feature_names")
        index = list(feature_names).index(feature)
        values = matrix[:, index]
        finite = values[np.isfinite(values)]
        median, mad, robust_scale, scale_method = _robust_scale(values)
        if finite.size == 0:
            thresholds[feature] = {
                "status": "INSUFFICIENT_EVIDENCE",
                "threshold_value": None,
                "threshold_raw": None,
                "percentile": float(percentile),
                "median": median,
                "mad": mad,
                "robust_scale": robust_scale,
                "scale_method": scale_method,
                "n": 0,
                "fallback_used": False,
            }
            continue

        threshold_value = float(np.percentile(finite, percentile))
        method = f"percentile_{str(float(percentile)).replace('.', '_')}"
        fallback_used = False
        if not math.isfinite(threshold_value) or threshold_value <= 0.0:
            threshold_value = float(median + 3.0 * robust_scale)
            method = "median_plus_3x_robust_scale_fallback"
            fallback_used = True
        thresholds[feature] = {
            "status": "CALIBRATED",
            "threshold_value": float(threshold_value),
            "threshold_raw": float(median + threshold_value * robust_scale),
            "percentile": float(percentile),
            "median": median,
            "mad": mad,
            "robust_scale": robust_scale,
            "scale_method": scale_method,
            "method": method,
            "n": int(finite.size),
            "fallback_used": fallback_used,
        }

    status = (
        "CALIBRATED"
        if thresholds and all(item["status"] == "CALIBRATED" for item in thresholds.values())
        else "INSUFFICIENT_EVIDENCE"
    )
    return {
        "score_version": FEATURE_SCORE_VERSION,
        "status": status,
        "derived_from": "inner_oof_normal_feature_errors_only",
        "threshold_family": THRESHOLD_FAMILY,
        "threshold_policy": THRESHOLD_POLICY,
        "familywise_target_pct": FAMILY_WISE_TARGET_PCT,
        "per_feature_percentile": float(percentile),
        "included_features": list(included),
        "context_feature": CONTEXT_FEATURE,
        "thresholds": thresholds,
        "note": (
            "Each feature threshold is independent. The union of feature flags "
            "is not a calibrated probability and no guaranteed false-alarm rate "
            "is implied by an empirical percentile."
        ),
    }


def feature_flag_matrix(
    z_matrix: np.ndarray,
    feature_names: Sequence[str],
    thresholds: Mapping[str, Any],
    *,
    included: Sequence[str] = ALERT_FEATURES,
) -> np.ndarray:
    """Return an independent boolean flag for each alert feature."""

    matrix = np.asarray(z_matrix, dtype=float)
    if matrix.ndim != 2:
        raise ValueError("z_matrix must be two-dimensional")
    values = _feature_threshold_map(thresholds, included=included)
    flags = np.zeros((matrix.shape[0], len(included)), dtype=bool)
    for position, feature in enumerate(included):
        index = list(feature_names).index(feature)
        threshold = values[feature]
        column = matrix[:, index]
        flags[:, position] = np.isfinite(column) & (column > threshold)
    return flags


def feature_flag_frame(
    z_matrix: np.ndarray,
    feature_names: Sequence[str],
    thresholds: Mapping[str, Any],
    *,
    included: Sequence[str] = ALERT_FEATURES,
) -> pd.DataFrame:
    flags = feature_flag_matrix(z_matrix, feature_names, thresholds, included=included)
    frame = pd.DataFrame(flags, columns=[f"feature_flag_{feature}" for feature in included])
    frame["any_feature_flag"] = flags.any(axis=1)
    frame["triggered_features"] = [
        "|".join(feature for feature, value in zip(included, row) if value)
        for row in flags
    ]
    return frame


def _empty_events_frame() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "event_id",
            "feature",
            "segment_index",
            "event_start_timestamp",
            "confirmation_timestamp",
            "event_end_timestamp",
            "entry_threshold",
            "exit_threshold",
            "exit_ratio",
            "n_enter",
            "n_exit",
            "anomalous_endpoints",
            "active_endpoints",
            "event_duration_minutes",
            "confirmation_delay_minutes",
            "peak_anomaly_score",
            "mean_anomaly_score",
        ]
    )


def _build_union_events(
    annotated: pd.DataFrame,
    feature_events: pd.DataFrame,
    *,
    event_prefix: str,
    interval_minutes: int,
    exit_ratio: float,
    n_enter: int,
    n_exit: int,
    model_version: str,
    threshold_config_version: str,
) -> pd.DataFrame:
    """Merge overlapping independent feature events into union episodes."""

    if annotated.empty:
        return _empty_events_frame()

    ordered = annotated.sort_values(
        ["segment_index", "endpoint_timestamp"], kind="mergesort"
    ).reset_index(drop=True)
    interval = pd.Timedelta(minutes=interval_minutes)

    groups: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    previous_ts: pd.Timestamp | None = None
    for position, row in ordered.iterrows():
        timestamp = pd.Timestamp(row["endpoint_timestamp"])
        segment = int(row["segment_index"])
        has_event = bool(row.get("any_feature_event", False))
        if has_event:
            contiguous = (
                current is not None
                and current["segment"] == segment
                and previous_ts is not None
                and (timestamp - previous_ts) == interval
            )
            if not contiguous:
                current = {"segment": segment, "positions": []}
                groups.append(current)
            current["positions"].append(int(position))
        else:
            current = None
        previous_ts = timestamp

    rows: list[dict[str, Any]] = []
    for number, group in enumerate(groups, start=1):
        positions = group["positions"]
        subset = ordered.loc[positions]
        segment = int(group["segment"])
        start_ts = pd.Timestamp(subset["endpoint_timestamp"].iloc[0])
        end_ts = pd.Timestamp(subset["endpoint_timestamp"].iloc[-1])
        confirmation_ts = start_ts
        features: list[str] = []
        feature_event_ids: list[str] = []

        if not feature_events.empty:
            starts = pd.to_datetime(feature_events["event_start_timestamp"])
            ends = pd.to_datetime(feature_events["event_end_timestamp"])
            overlapping = feature_events.loc[
                (feature_events["segment_index"].astype(int) == segment)
                & (starts <= end_ts)
                & (ends >= start_ts)
            ]
            if not overlapping.empty:
                start_ts = min(start_ts, pd.Timestamp(overlapping["event_start_timestamp"].min()))
                end_ts = max(end_ts, pd.Timestamp(overlapping["event_end_timestamp"].max()))
                confirmation_ts = pd.Timestamp(overlapping["confirmation_timestamp"].min())
                features = sorted({str(value) for value in overlapping["feature"]})
                feature_event_ids = sorted({str(value) for value in overlapping["event_id"]})

        peak_by_feature: dict[str, float] = {}
        for feature in ALERT_FEATURES:
            column = f"feature_z_{feature}"
            if column in subset.columns:
                peak_by_feature[feature] = float(np.nanmax(subset[column].to_numpy(dtype=float)))
        dominant_feature = (
            max(peak_by_feature, key=peak_by_feature.get) if peak_by_feature else ""
        )
        partition = (
            str(subset["partition"].iloc[0])
            if "partition" in subset.columns and len(subset)
            else ""
        )
        rows.append(
            {
                "event_id": f"{event_prefix}-U{number:03d}",
                "feature": "|".join(features),
                "features": "|".join(features),
                "feature_event_ids": "|".join(feature_event_ids),
                "partition": partition,
                "segment_index": segment,
                "event_start_timestamp": start_ts.isoformat(),
                "confirmation_timestamp": confirmation_ts.isoformat(),
                "event_end_timestamp": end_ts.isoformat(),
                "entry_threshold": None,
                "exit_threshold": None,
                "exit_ratio": float(exit_ratio),
                "n_enter": int(n_enter),
                "n_exit": int(n_exit),
                "anomalous_endpoints": int(subset["any_feature_flag"].sum()),
                "active_endpoints": len(subset),
                "event_duration_minutes": float((end_ts - start_ts).total_seconds() / 60.0),
                "confirmation_delay_minutes": float(
                    (confirmation_ts - start_ts).total_seconds() / 60.0
                ),
                "peak_feature_z": peak_by_feature,
                "dominant_feature": dominant_feature,
                "model_version": model_version,
                "threshold_config_version": threshold_config_version,
            }
        )
    if not rows:
        return _empty_events_frame()
    return pd.DataFrame(rows)


def run_feature_event_logic(
    frame: pd.DataFrame,
    z_matrix: np.ndarray,
    feature_names: Sequence[str],
    thresholds: Mapping[str, Any],
    *,
    included: Sequence[str] = ALERT_FEATURES,
    exit_ratio: float = C.EXIT_THRESHOLD_RATIO,
    n_enter: int = C.N_ENTER,
    n_exit: int = C.N_EXIT,
    sampling_interval_minutes: int = C.SAMPLING_INTERVAL_MINUTES,
    event_prefix: str = "D",
    model_version: str = "",
    threshold_config_version: str = FEATURE_SCORE_VERSION,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run one independent event state machine per feature and a union view.

    Returns ``(union_events, feature_events, annotated_endpoints)``.
    ``annotated_endpoints`` preserves the input row order and contains one flag,
    event id and state column per feature plus union columns.
    """

    required = {"endpoint_timestamp", "segment_index"}
    missing = required.difference(frame.columns)
    if missing:
        raise ValueError(f"feature event frame missing columns: {sorted(missing)}")
    matrix = np.asarray(z_matrix, dtype=float)
    if matrix.shape != (len(frame), len(feature_names)):
        raise ValueError(
            f"z_matrix shape {matrix.shape} != ({len(frame)}, {len(feature_names)})"
        )
    entry_thresholds = _feature_threshold_map(thresholds, included=included)

    base = frame.reset_index(drop=True).copy()
    base["_row_id"] = np.arange(len(base))
    feature_event_frames: list[pd.DataFrame] = []
    annotations: dict[str, pd.DataFrame] = {}

    for feature in included:
        index = list(feature_names).index(feature)
        channel = base[
            [
                column
                for column in (
                    "_row_id",
                    "endpoint_timestamp",
                    "segment_index",
                    "partition",
                    "final_segment_id",
                )
                if column in base.columns
            ]
        ].copy()
        channel["anomaly_score"] = matrix[:, index]
        policy = EventPolicy(
            entry_threshold=entry_thresholds[feature],
            exit_ratio=float(exit_ratio),
            n_enter=int(n_enter),
            n_exit=int(n_exit),
            sampling_interval_minutes=int(sampling_interval_minutes),
        )
        events, annotated = run_event_logic(
            channel,
            policy,
            event_prefix=f"{event_prefix}-{feature}",
            model_version=model_version,
            threshold_config_version=threshold_config_version,
        )
        annotated = annotated.sort_values("_row_id").reset_index(drop=True)
        if len(annotated) != len(base):
            raise RuntimeError(f"{feature}: event annotation row count mismatch")
        annotations[feature] = annotated
        if not events.empty:
            events = events.copy()
            events["feature"] = feature
            feature_event_frames.append(events)

    if feature_event_frames:
        feature_events = pd.concat(feature_event_frames, ignore_index=True)
    else:
        feature_events = _empty_events_frame()

    annotated_out = base.drop(columns=["_row_id"]).copy()
    for feature in included:
        index = list(feature_names).index(feature)
        annotation = annotations[feature]
        annotated_out[f"feature_z_{feature}"] = matrix[:, index]
        annotated_out[f"feature_flag_{feature}"] = annotation["exceeds_entry"].to_numpy(dtype=bool)
        annotated_out[f"feature_event_id_{feature}"] = (
            annotation["event_id"].fillna("").astype(str).to_numpy()
        )
        annotated_out[f"feature_state_{feature}"] = (
            annotation["event_state"].fillna("").astype(str).to_numpy()
        )

    flag_columns = [f"feature_flag_{feature}" for feature in included]
    event_columns = [f"feature_event_id_{feature}" for feature in included]
    annotated_out["any_feature_flag"] = annotated_out[flag_columns].any(axis=1)
    annotated_out["triggered_features"] = [
        "|".join(
            feature
            for feature in included
            if bool(row[f"feature_flag_{feature}"])
        )
        for _, row in annotated_out.iterrows()
    ]
    annotated_out["any_feature_event"] = annotated_out[event_columns].apply(
        lambda row: any(str(value) != "" for value in row), axis=1
    )
    annotated_out["union_event_ids"] = annotated_out[event_columns].apply(
        lambda row: "|".join(sorted({str(value) for value in row if str(value) != ""})),
        axis=1,
    )
    annotated_out["union_event_active"] = annotated_out["union_event_ids"].str.len() > 0

    union_events = _build_union_events(
        annotated_out,
        feature_events,
        event_prefix=event_prefix,
        interval_minutes=int(sampling_interval_minutes),
        exit_ratio=float(exit_ratio),
        n_enter=int(n_enter),
        n_exit=int(n_exit),
        model_version=model_version,
        threshold_config_version=threshold_config_version,
    )
    return union_events, feature_events, annotated_out


@dataclass
class FeatureEventTracker:
    """Incremental independent feature event tracker (non-production adapter).

    This is the streaming counterpart of :func:`run_feature_event_logic`.  It
    keeps one :class:`EndpointEventTracker` per alert feature so a confirmed
    event on one feature is never hidden by another feature's score.
    """

    thresholds: Mapping[str, Any]
    included: Sequence[str] = ALERT_FEATURES
    exit_ratio: float = C.EXIT_THRESHOLD_RATIO
    n_enter: int = C.N_ENTER
    n_exit: int = C.N_EXIT
    sampling_interval_minutes: int = C.SAMPLING_INTERVAL_MINUTES
    event_prefix: str = "D"
    model_version: str = ""
    threshold_config_version: str = FEATURE_SCORE_VERSION

    def __post_init__(self) -> None:
        entry_thresholds = _feature_threshold_map(self.thresholds, included=self.included)
        self.trackers: dict[str, EndpointEventTracker] = {}
        for feature in self.included:
            policy = EventPolicy(
                entry_threshold=entry_thresholds[feature],
                exit_ratio=float(self.exit_ratio),
                n_enter=int(self.n_enter),
                n_exit=int(self.n_exit),
                sampling_interval_minutes=int(self.sampling_interval_minutes),
            )
            self.trackers[feature] = EndpointEventTracker(
                policy,
                event_prefix=f"{self.event_prefix}-{feature}",
                model_version=self.model_version,
                threshold_config_version=self.threshold_config_version,
            )

    def reset(self) -> None:
        for tracker in self.trackers.values():
            tracker.reset()

    def update(
        self,
        endpoint_timestamp: pd.Timestamp,
        z_values: Mapping[str, float | None],
    ) -> dict[str, Any]:
        decisions = {
            feature: tracker.update(endpoint_timestamp, z_values.get(feature))
            for feature, tracker in self.trackers.items()
        }
        flags = {
            feature: bool(decision["exceeds_entry"])
            for feature, decision in decisions.items()
        }
        event_ids = {
            feature: str(decision["event_id"] or "")
            for feature, decision in decisions.items()
        }
        states = {
            feature: str(decision["event_state"])
            for feature, decision in decisions.items()
        }
        confirmed = [
            decision["event_confirmed"]
            for decision in decisions.values()
            if decision.get("event_confirmed")
        ]
        closed = [
            decision["event_closed"]
            for decision in decisions.values()
            if decision.get("event_closed")
        ]
        union_event_ids = sorted({value for value in event_ids.values() if value})
        return {
            "endpoint_timestamp": pd.Timestamp(endpoint_timestamp).isoformat(),
            "feature_flags": flags,
            "feature_event_ids": event_ids,
            "feature_event_states": states,
            "triggered_features": [feature for feature, value in flags.items() if value],
            "any_feature_flag": any(flags.values()),
            "any_feature_event": bool(union_event_ids),
            "union_event_ids": union_event_ids,
            "event_confirmed": confirmed,
            "event_closed": closed,
        }
