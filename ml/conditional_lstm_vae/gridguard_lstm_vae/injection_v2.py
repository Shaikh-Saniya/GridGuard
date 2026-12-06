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
                "feature_error_delta": {feature: float(delta) for feature, delta in zip(C.FEATURE_COLUMNS, error_delta)},
                "normalized_feature_delta": {feature: float(delta) for feature, delta in zip(C.FEATURE_COLUMNS, normalized_delta)},
                "event_already_open_at_injection": any(s <= injection_start_ts <= e for s, e in event_spans),
                "new_event_created": bool(len(new_events) > 0),
                "new_event_id": new_events.iloc[0]["event_id"] if len(new_events) else None,
                "escalation_evidence": escalated,
                "duplicate_secondary_detections": int(max(0, len(new_events) - 1)),
                "clean_counterpart_exceeding_endpoints": int((clean_scores[during] > policy.entry_threshold).sum()),
                "detection_status": (
                    "new_event_detected" if len(new_events)
                    else ("context_novelty_only" if not scenario.counts_as_fault
                          else ("NOT_EVALUABLE_SATURATED" if zone == "during_event"
                                else "not_detected"))
                ),
                "detection_delay_minutes": (
                    float((pd.Timestamp(new_events.iloc[0]["confirmation_timestamp"]) - injection_start_ts).total_seconds() / 60.0)
                    if len(new_events) else None
                ),
            })

        zone_summary[zone] = {
            "status": "EVALUATED",
            "segment_index": segment_index,
            "start_row": start_row,
            "injection_start": timestamps[start_row],
            "scenarios": len(build_scenarios_v2()),
            "clean_events_on_segment": int(len(clean_events)),
        }

    return {
        "zone_endpoint_counts": {zone: len(positions) for zone, positions in zones.items()},
        "zone_placements": {
            zone: ({"segment": seg, "start_row": row} if seg is not None else {"status": "NOT_EVALUABLE"})
            for zone, (seg, row) in ((z, zone_placements.get(z, (None, None))) for z in
                                     ("before_open", "during_event", "after_close", "cooldown", "normal"))
        },
        "zone_summary": zone_summary,
        "clean_events": {seg: int(len(cache[5])) for seg, cache in clean_cache.items()},
        "results": results,
    }
