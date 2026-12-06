"""Work 3 — fault-injection protocol v2 (separate from the frozen Phase 4 run).

Key properties:
* Paired clean/injected windows on copies; the original dataset is untouched.
* Placement zones classified from the FROZEN event layer on the test
  partition: ``before_open``, ``during_event``, ``after_close`` and
  ``cooldown``. Genuinely-quiet placements are marked NOT_EVALUABLE when the
  partition has no quiet region (the frozen test partition has only 10
  normal endpoints).
* All five model inputs are covered. ATI-only injections are labelled
  ``context_novelty`` and never counted as transformer-fault detections.
* Two scenario categories: ``historically_grounded`` (values/patterns within
  observed training ranges) and ``synthetic_stress`` (values beyond observed
  ranges or deliberately unusual context combinations). Synthetic stress
  scenarios are NOT proven physical faults.
* Scoring response is reported separately from event creation: an increased
  score inside an already-open event is not a new-event detection.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
import pandas as pd

from . import config as C
from .events import EventPolicy, run_event_logic
from .feature_scoring import (
    ALERT_FEATURES,
    FEATURE_SCORE_VERSION,
    feature_flag_matrix,
    feature_threshold_values,
    run_feature_event_logic,
)
from .injection import _apply_pattern, load_test_segment

CONTEXT_FEATURE = "ATI"


@dataclass(frozen=True)
class ScenarioV2:
    scenario_id: str
    category: str          # historically_grounded | synthetic_stress
    family: str            # temperature | current | voltage | combined | context_novelty
    pattern: str
    affected_features: tuple[str, ...]
    level: float
    duration: int
    description: str
    seed: int = 42
    counts_as_fault: bool = True   # False for ATI-only context novelty


def _pattern_applier(scenario: ScenarioV2, diff_ratio: float) -> Callable[[np.ndarray, int, int], np.ndarray]:
    def apply(values: np.ndarray, start: int, duration: int) -> np.ndarray:
        # Reuse the Phase 4 pattern appliers via an adapter Scenario.
        from .injection import Scenario

        adapter = Scenario(
            scenario_id=scenario.scenario_id,
            family=scenario.family,
            pattern=scenario.pattern,
            affected_features=list(scenario.affected_features),
            level=scenario.level,
            duration=duration,
            description=scenario.description,
            seed=scenario.seed,
        )
        return _apply_pattern(values, start, duration, adapter, diff_ratio)
    return apply


def build_scenarios_v2() -> list[ScenarioV2]:
    """All five inputs; grounded vs synthetic stress; context-inconsistent combos."""

    scenarios: list[ScenarioV2] = []
    index = 1

    def add(category, family, pattern, features, level, duration, description, counts_as_fault=True):
        nonlocal index
        scenarios.append(ScenarioV2(
            scenario_id=f"V2-{index:03d}", category=category, family=family,
            pattern=pattern, affected_features=tuple(features),
            level=level, duration=duration, description=description,
            counts_as_fault=counts_as_fault,
        ))
        index += 1

    # ---- Historically grounded (within observed seasonal ranges) ----
    add("historically_grounded", "temperature", "oti_sudden", ["OTI", "OTI_ATI_DIFF"], 2.0, 8,
        "OTI step to ~42.3 degC (96th percentile of training OTI); DIFF recalculated.")
    add("historically_grounded", "current", "current_sustained", ["CURRENT_AGG"], 2.0, 8,
        "CURRENT sustained at ~164.5 A (between the July mean and max; grounded).")
    add("historically_grounded", "voltage", "voltage_sustained", ["VOLTAGE_AGG"], 1.0, 8,
        "VOLTAGE sustained at ~244.0 V (observed October mean range; grounded).")
    add("historically_grounded", "temperature", "oti_gradual", ["OTI", "OTI_ATI_DIFF"], 2.0, 8,
        "Gradual OTI ramp over the scenario duration; DIFF recalculated.")
    add("historically_grounded", "combined", "combined_oti_current", ["OTI", "OTI_ATI_DIFF", "CURRENT_AGG"], 2.0, 8,
        "Grounded joint pattern: rising OTI with high current (observed July-August co-motion).")
    add("historically_grounded", "combined", "combined_oti_voltage", ["OTI", "OTI_ATI_DIFF", "VOLTAGE_AGG"], 2.0, 8,
        "Grounded joint pattern: rising OTI with a simultaneous voltage excursion.")
    # ---- Synthetic stress (outside historical ranges / unusual combinations) ----
    add("synthetic_stress", "temperature", "oti_sudden", ["OTI", "OTI_ATI_DIFF"], 4.0, 8,
        "OTI step to ~53.3 degC (beyond the training p99.9; stress).")
    add("synthetic_stress", "current", "current_sustained", ["CURRENT_AGG"], 4.0, 8,
        "CURRENT sustained at ~239 A (above the training maximum 223 A; stress).")
    add("synthetic_stress", "voltage", "voltage_sustained", ["VOLTAGE_AGG"], 4.0, 8,
        "VOLTAGE sustained at ~203.6 V (at/below the September minimum; stress).")
    add("synthetic_stress", "context_novelty", "ati_sudden", ["ATI"], -4.0, 8,
        "ATI-only step to ~12.7 degC (context novelty; NOT a transformer-fault channel).",
        counts_as_fault=False)
    add("synthetic_stress", "context_inconsistent", "oti_high_low_load", ["OTI", "OTI_ATI_DIFF", "CURRENT_AGG"], 4.0, 8,
        "Context-inconsistent: OTI raised to ~53 degC while CURRENT forced to ~-42 A context "
        "(deliberately unusual joint combination; stress).")
    add("synthetic_stress", "combined", "combined_all", ["OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"], 4.0, 8,
        "Combined stress: OTI up, CURRENT up beyond max, VOLTAGE down beyond seasonal minima.")
    return scenarios


def classify_placement_zones(test_frame: pd.DataFrame, events: pd.DataFrame, policy) -> dict[str, list[int]]:
    """Classify test-window positions into placement zones (frozen event layer)."""

    n = len(test_frame)
    endpoints = pd.to_datetime(test_frame["endpoint_timestamp"])
    zones: dict[str, list[int]] = {"before_open": [], "during_event": [],
                                   "after_close": [], "cooldown": [], "normal": []}
    cooldown_span = pd.Timedelta(minutes=policy.n_exit * policy.sampling_interval_minutes)
    event_spans = [(pd.Timestamp(e["event_start_timestamp"]), pd.Timestamp(e["event_end_timestamp"]))
                   for _, e in events.iterrows()] if not events.empty else []
    first_open = min((s for s, _ in event_spans), default=None)
    for position in range(n):
        ts = endpoints.iloc[position]
        if event_spans and ts < first_open:
            zones["before_open"].append(position)
            continue
        inside = any(s <= ts <= e for s, e in event_spans)
        if inside:
            zones["during_event"].append(position)
            continue
        after_any = [e for s, e in event_spans if ts > e]
        if after_any and ts - max(after_any) <= cooldown_span:
            zones["cooldown"].append(position)
            continue
        if after_any:
            zones["after_close"].append(position)
            continue
        zones["normal"].append(position)
    return zones


def run_injection_v2(
    model,
    *,
    device,
    policy: EventPolicy,
    feature_scales: dict[str, Any],
    segment_index: int | None = None,
    test_frame: pd.DataFrame,
    cooldown: int = 12,
    feature_thresholds: dict[str, Any] | None = None,
    cmax_threshold: float | None = None,
) -> dict[str, Any]:
    """Run protocol v2 on the frozen production model (original data untouched).

    Placement zones are resolved across the WHOLE test partition: each zone is
    placed on a segment that actually contains endpoints of that zone (with
    sufficient preceding context and room for the longest duration).
    """

    from .scoring import reconstruction_errors
    from .scoring_versions import normalize_errors

    from gridguard_lstm_vae.data import load_scaler

    from .injection import load_test_segment

    scaler = load_scaler()
    stds = np.asarray(scaler["scale"], dtype=float)
    diff_ratio = float(stds[C.FEATURE_COLUMNS.index("OTI")] / stds[C.FEATURE_COLUMNS.index("OTI_ATI_DIFF")])

    # ---- zone classification over the whole test partition ----
    sorted_frame = test_frame.sort_values(["segment_index", "endpoint_timestamp"]).reset_index(drop=True)
    global_events, _ = run_event_logic(sorted_frame, policy, event_prefix="V2Z", partition="test")
    zones = classify_placement_zones(sorted_frame, global_events, policy)

    # Map window position -> (segment_index, raw start row) per segment.
    segment_rows: dict[int, pd.DataFrame] = {}
    segment_window_counts: dict[int, int] = {}
    zone_placements: dict[str, tuple[int, int] | None] = {}
    for zone in ("before_open", "during_event", "after_close", "cooldown", "normal"):
        chosen = None
        for position in zones.get(zone, []):
            segment = int(sorted_frame.iloc[position]["segment_index"])
            if segment not in segment_rows:
                _, seg_rows = load_test_segment(segment)
                segment_rows[segment] = seg_rows
            n_rows = len(segment_rows[segment])
            position_in_segment = int((sorted_frame.iloc[: position + 1]["segment_index"] == segment).sum()) - 1
            start_row = position_in_segment + C.WINDOW_LENGTH - 1
            if start_row >= C.WINDOW_LENGTH - 1 and start_row + 8 < n_rows:
                chosen = (segment, start_row)
                break
        zone_placements[zone] = chosen

    results: list[dict[str, Any]] = []
    zone_summary: dict[str, dict[str, Any]] = {}
    clean_cache: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, list[str], pd.DataFrame, pd.DataFrame]] = {}

    for zone in ("before_open", "during_event", "after_close", "cooldown", "normal"):
        placement = zone_placements.get(zone)
        if placement is None:
            zone_summary[zone] = {
                "status": "NOT_EVALUABLE",
                "reason": (
                    "no test segment provides this placement with sufficient context; "
                    "the frozen test partition has only 10 normal endpoints"
                    if zone == "normal"
                    else "zone has no usable placement with full window context"
                ),
            }
            continue
        segment_index, start_row = placement
        if segment_index not in clean_cache:
            _, rows = load_test_segment(segment_index)
            values = rows[list(C.FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
            timestamps = rows["ts"].dt.strftime("%Y-%m-%dT%H:%M:%S").to_numpy()
            n_rows = len(rows)
            clean_windows = np.stack([values[s : s + C.WINDOW_LENGTH]
                                      for s in range(0, n_rows - C.WINDOW_LENGTH + 1)])
            clean_scores, clean_feature_errors, _ = reconstruction_errors(
                model, clean_windows, device=device
            )
            clean_endpoints = timestamps[C.WINDOW_LENGTH - 1 :]
            clean_frame = pd.DataFrame({"endpoint_timestamp": clean_endpoints,
                                        "segment_index": segment_index,
                                        "anomaly_score": clean_scores})
            clean_events, _ = run_event_logic(clean_frame, policy, event_prefix="V2C", partition="test")
            clean_cache[segment_index] = (values, timestamps, clean_scores, clean_feature_errors,
                                          clean_endpoints, clean_events)
        values, timestamps, clean_scores, clean_feature_errors, clean_endpoints, clean_events = clean_cache[segment_index]
        n_rows = len(values)

        for scenario in build_scenarios_v2():
            if start_row + scenario.duration > n_rows:
                continue
            applier = _pattern_applier(scenario, diff_ratio)
            injected_values = applier(values, start_row, scenario.duration)
            injected_windows = np.stack([injected_values[s : s + C.WINDOW_LENGTH]
                                         for s in range(0, n_rows - C.WINDOW_LENGTH + 1)])
            injected_scores, injected_feature_errors, _ = reconstruction_errors(
                model, injected_windows, device=device
            )
            injected_frame = pd.DataFrame({"endpoint_timestamp": clean_endpoints,
                                           "segment_index": segment_index,
                                           "anomaly_score": injected_scores})
            injected_events, _ = run_event_logic(injected_frame, policy, event_prefix="V2I", partition="test")

            injection_start_ts = pd.Timestamp(timestamps[start_row])
            during = slice(start_row - C.WINDOW_LENGTH + 1,
                           start_row - C.WINDOW_LENGTH + 1 + scenario.duration)

            new_events = []
            if not injected_events.empty:
                starts = pd.to_datetime(injected_events["event_start_timestamp"])
                new_events = injected_events.loc[starts >= injection_start_ts]

            running_peak = float(clean_scores[max(0, during.start) : during.start + 1].max()) if during.start >= 0 else float(clean_scores.max())
            margin = 0.10 * policy.entry_threshold
            event_spans = [(pd.Timestamp(e_["event_start_timestamp"]), pd.Timestamp(e_["event_end_timestamp"]))
                           for _, e_ in injected_events.iterrows()]
            escalated = bool(
                injected_scores[during].max() > running_peak + margin
                and any(s <= injection_start_ts <= e for s, e in event_spans)
            )

            normalized_clean = normalize_errors(clean_feature_errors, feature_scales, list(C.FEATURE_COLUMNS))
            normalized_injected = normalize_errors(injected_feature_errors, feature_scales, list(C.FEATURE_COLUMNS))
            error_delta = injected_feature_errors[during].mean(axis=0) - clean_feature_errors[during].mean(axis=0)
            normalized_delta = normalized_injected[during].mean(axis=0) - normalized_clean[during].mean(axis=0)

            # Per-score-version response (Work 5 comparison evidence).
            transformer_idx = [i for i, f in enumerate(C.FEATURE_COLUMNS) if f != "ATI"]
            def _versions(errors: np.ndarray, z: np.ndarray) -> dict[str, np.ndarray]:
                return {
                    "A": errors.mean(axis=1),
                    "B_max": z.max(axis=1),
                    "B_mean": z.mean(axis=1),
                    "C_max": z[:, transformer_idx].max(axis=1),
                    "C_mean": z[:, transformer_idx].mean(axis=1),
                }
            clean_versions = _versions(clean_feature_errors, normalized_clean)
            injected_versions = _versions(injected_feature_errors, normalized_injected)
            version_uplift = {
                version: float(injected_versions[version][during].mean() - clean_versions[version][during].mean())
                for version in clean_versions
            }

            # ---- Version D: independent per-feature flags and events ----
            featurewise: dict[str, Any] = {}
            if feature_thresholds is not None:
                from .scoring_versions import aggregate

                feature_names = list(C.FEATURE_COLUMNS)
                threshold_values = feature_threshold_values(feature_thresholds)
                alert_positions = {
                    feature: position for position, feature in enumerate(ALERT_FEATURES)
                }
                feature_indices = {
                    feature: feature_names.index(feature) for feature in ALERT_FEATURES
                }
                clean_flags = feature_flag_matrix(normalized_clean, feature_names, feature_thresholds)
                injected_flags = feature_flag_matrix(normalized_injected, feature_names, feature_thresholds)

                feature_alert_flags = {
                    feature: bool(injected_flags[during, alert_positions[feature]].any())
                    for feature in ALERT_FEATURES
                }
                feature_alert_endpoints = {
                    feature: int(injected_flags[during, alert_positions[feature]].sum())
                    for feature in ALERT_FEATURES
                }
                clean_feature_alert_endpoints = {
                    feature: int(clean_flags[during, alert_positions[feature]].sum())
                    for feature in ALERT_FEATURES
                }
                feature_mean_z = {
                    feature: float(normalized_injected[during, feature_indices[feature]].mean())
                    for feature in ALERT_FEATURES
                }
                feature_max_z = {
                    feature: float(normalized_injected[during, feature_indices[feature]].max())
                    for feature in ALERT_FEATURES
                }

                feature_frame = pd.DataFrame(
                    {
                        "endpoint_timestamp": clean_endpoints,
                        "segment_index": segment_index,
                    }
                )
                union_events, feature_events, _ = run_feature_event_logic(
                    feature_frame,
                    normalized_injected,
                    feature_names,
                    feature_thresholds,
                    event_prefix="V2D",
                    model_version="frozen_production_checkpoint",
                    threshold_config_version=FEATURE_SCORE_VERSION,
                )

                def _new_events(events: pd.DataFrame) -> pd.DataFrame:
                    if events.empty:
                        return events
                    starts = pd.to_datetime(events["event_start_timestamp"])
                    return events.loc[starts >= injection_start_ts]

                expected_features = [
                    feature for feature in scenario.affected_features
                    if feature in ALERT_FEATURES
                ]
                feature_event_created: dict[str, bool] = {}
                feature_event_detection_status: dict[str, str] = {}
                feature_detection_delay_minutes: dict[str, float | None] = {}
                feature_event_ids: dict[str, str | None] = {}
                for feature in ALERT_FEATURES:
                    subset = (
                        feature_events.loc[feature_events["feature"] == feature]
                        if not feature_events.empty
                        else feature_events
                    )
                    new_feature_events = _new_events(subset)
                    created = bool(len(new_feature_events) > 0)
                    feature_event_created[feature] = created
                    if not scenario.counts_as_fault:
                        status = "context_novelty_only"
                    elif feature not in expected_features:
                        status = "not_expected_for_scenario"
                    elif zone == "during_event":
                        status = "NOT_EVALUABLE_SATURATED"
                    elif created:
                        status = "new_event_detected"
                    else:
                        status = "not_detected"
                    feature_event_detection_status[feature] = status
                    if created:
                        delays = (
                            pd.to_datetime(new_feature_events["confirmation_timestamp"])
                            - injection_start_ts
                        ).dt.total_seconds() / 60.0
                        feature_detection_delay_minutes[feature] = float(delays.min())
                        feature_event_ids[feature] = str(new_feature_events.iloc[0]["event_id"])
                    else:
                        feature_detection_delay_minutes[feature] = None
                        feature_event_ids[feature] = None

                new_union_events = _new_events(union_events)
                union_created = bool(len(new_union_events) > 0)
                if not scenario.counts_as_fault:
                    union_status = "context_novelty_only"
                elif zone == "during_event":
                    union_status = "NOT_EVALUABLE_SATURATED"
                elif union_created:
                    union_status = "new_event_detected"
                else:
                    union_status = "not_detected"
                union_delay = (
                    float(
                        (
                            pd.to_datetime(new_union_events["confirmation_timestamp"]).min()
                            - injection_start_ts
                        ).total_seconds()
                        / 60.0
                    )
                    if union_created
                    else None
                )

                cmax_clean = aggregate(normalized_clean, feature_names, list(ALERT_FEATURES), "max")
                cmax_injected = aggregate(normalized_injected, feature_names, list(ALERT_FEATURES), "max")
                cmax_event_created = False
                cmax_detection_status = "not_evaluated"
                cmax_detection_delay = None
                cmax_event_id = None
                if cmax_threshold is not None:
                    cmax_frame = pd.DataFrame(
                        {
                            "endpoint_timestamp": clean_endpoints,
                            "segment_index": segment_index,
                            "anomaly_score": cmax_injected,
                        }
                    )
                    cmax_events, _ = run_event_logic(
                        cmax_frame,
                        EventPolicy(entry_threshold=float(cmax_threshold)),
                        event_prefix="V2D-Cmax",
                        model_version="frozen_production_checkpoint",
                        threshold_config_version="C_max_inner_p97_5",
                    )
                    new_cmax_events = _new_events(cmax_events)
                    cmax_event_created = bool(len(new_cmax_events) > 0)
                    if not scenario.counts_as_fault:
                        cmax_detection_status = "context_novelty_only"
                    elif zone == "during_event":
                        cmax_detection_status = "NOT_EVALUABLE_SATURATED"
                    elif cmax_event_created:
                        cmax_detection_status = "new_event_detected"
                    else:
                        cmax_detection_status = "not_detected"
                    if cmax_event_created:
                        cmax_detection_delay = float(
                            (
                                pd.to_datetime(new_cmax_events["confirmation_timestamp"]).min()
                                - injection_start_ts
                            ).total_seconds()
                            / 60.0
                        )
                        cmax_event_id = str(new_cmax_events.iloc[0]["event_id"])

                featurewise = {
                    "feature_thresholds": {feature: float(value) for feature, value in threshold_values.items()},
                    "feature_alert_flags_during": feature_alert_flags,
                    "feature_alert_endpoints_during": feature_alert_endpoints,
                    "clean_feature_alert_endpoints_during": clean_feature_alert_endpoints,
                    "feature_mean_z_during": feature_mean_z,
                    "feature_max_z_during": feature_max_z,
                    "feature_event_created": feature_event_created,
                    "feature_event_detection_status": feature_event_detection_status,
                    "feature_detection_delay_minutes": feature_detection_delay_minutes,
                    "feature_event_ids": feature_event_ids,
                    "expected_alert_features": expected_features,
                    "expected_feature_flag_detected": bool(
                        any(feature_alert_flags[feature] for feature in expected_features)
                    ),
                    "expected_feature_event_detected": bool(
                        any(feature_event_created[feature] for feature in expected_features)
                    ),
                    "union_feature_event_created": union_created,
                    "union_feature_detection_status": union_status,
                    "union_detection_delay_minutes": union_delay,
                    "union_event_id": (
                        str(new_union_events.iloc[0]["event_id"]) if union_created else None
                    ),
                    "cmax_threshold": float(cmax_threshold) if cmax_threshold is not None else None,
                    "cmax_injected_exceeding_endpoints_during": (
                        int((cmax_injected[during] > float(cmax_threshold)).sum())
                        if cmax_threshold is not None
                        else None
                    ),
                    "cmax_clean_counterpart_exceeding_endpoints": (
                        int((cmax_clean[during] > float(cmax_threshold)).sum())
                        if cmax_threshold is not None
                        else None
                    ),
                    "cmax_event_created": cmax_event_created,
                    "cmax_detection_status": cmax_detection_status,
                    "cmax_detection_delay_minutes": cmax_detection_delay,
                    "cmax_event_id": cmax_event_id,
                    "expected_cmax_event_detected": bool(
                        cmax_event_created and bool(expected_features)
                    ),
                }

            results.append({
                "scenario_id": scenario.scenario_id,
                "category": scenario.category,
                "family": scenario.family,
                "pattern": scenario.pattern,
                "affected_features": ",".join(scenario.affected_features),
                "counts_as_fault": scenario.counts_as_fault,
                "level": scenario.level,
                "duration_endpoints": scenario.duration,
                "placement_zone": zone,
                "segment_index": segment_index,
                "seed": scenario.seed,
                "injection_start_timestamp": injection_start_ts.isoformat(),
                "reliability_state": "reported by the runtime reliability monitor (Work 7/10)",
                "clean_mean_score_during": float(clean_scores[during].mean()),
                "injected_mean_score_during": float(injected_scores[during].mean()),
                "score_uplift": float(injected_scores[during].mean() - clean_scores[during].mean()),
                "score_uplift_by_version": {version: value for version, value in version_uplift.items()},
                "feature_error_delta": {feature: float(delta) for feature, delta in zip(C.FEATURE_COLUMNS, error_delta)},
                "normalized_feature_delta": {feature: float(delta) for feature, delta in zip(C.FEATURE_COLUMNS, normalized_delta)},
                "event_already_open_at_injection": any(s <= injection_start_ts <= e for s, e in event_spans),
                "new_event_created": bool(len(new_events) > 0),
                "new_event_id": new_events.iloc[0]["event_id"] if len(new_events) else None,
                "escalation_evidence": escalated,
                "duplicate_secondary_detections": int(max(0, len(new_events) - 1)),
                "clean_counterpart_exceeding_endpoints": int((clean_scores[during] > policy.entry_threshold).sum()),
                "detection_status": (
                    # ATI-only injections are context novelty and can never be
                    # counted as transformer-fault detections, even if the
                    # combined score happens to open an event.
                    "context_novelty_only" if not scenario.counts_as_fault
                    else ("new_event_detected" if len(new_events)
                          else ("NOT_EVALUABLE_SATURATED" if zone == "during_event"
                                else "not_detected"))
                ),
                "detection_delay_minutes": (
                    float((pd.Timestamp(new_events.iloc[0]["confirmation_timestamp"]) - injection_start_ts).total_seconds() / 60.0)
                    if len(new_events) else None
                ),
                **featurewise,
            })

        zone_summary[zone] = {
            "status": "EVALUATED",
            "segment_index": segment_index,
            "start_row": start_row,
            "injection_start": timestamps[start_row],
            "scenarios": len(build_scenarios_v2()),
            "clean_events_on_segment": int(len(clean_events)),
        }

    zone_placements_out: dict[str, Any] = {}
    for zone in ("before_open", "during_event", "after_close", "cooldown", "normal"):
        placement = zone_placements.get(zone)
        zone_placements_out[zone] = (
            {"segment": placement[0], "start_row": placement[1]}
            if placement is not None
            else {"status": "NOT_EVALUABLE"}
        )
    return {
        "zone_endpoint_counts": {zone: len(positions) for zone, positions in zones.items()},
        "zone_placements": zone_placements_out,
        "zone_summary": zone_summary,
        "clean_events": {seg: int(len(cache[5])) for seg, cache in clean_cache.items()},
        "results": results,
    }
