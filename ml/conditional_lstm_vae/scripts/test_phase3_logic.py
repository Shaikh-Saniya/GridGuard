"""Phase 3 logic unit tests: temporal events, thresholds, layer integration.

Run with:  python -m pytest ml/conditional_lstm_vae/scripts/test_phase3_logic.py -q
These tests use synthetic frames only; they never load the model or dataset.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae.events import (  # noqa: E402
    EndpointEventTracker,
    EventPolicy,
    run_event_logic,
)
from gridguard_lstm_vae.layer_integration import (  # noqa: E402
    combine_layer_outputs,
    combined_status,
    status_timeline,
)
from gridguard_lstm_vae.thresholds import (  # noqa: E402
    candidate_name,
    compute_threshold_candidates,
    evaluate_candidate,
    select_provisional_threshold,
)

ENTRY = 1.0
POLICY = EventPolicy(entry_threshold=ENTRY, exit_ratio=0.80, n_enter=9, n_exit=3)


def build_frame(scores, start="2020-02-05T16:00:00", segment=2, interval_minutes=15):
    timestamps = pd.date_range(start, periods=len(scores), freq=f"{interval_minutes}min")
    return pd.DataFrame(
        {
            "endpoint_timestamp": timestamps,
            "segment_index": segment,
            "final_segment_id": 285,
            "partition": "calibration",
            "anomaly_score": scores,
        }
    )


def with_gap(scores, gap_after, start="2020-02-05T16:00:00", segment=2):
    timestamps = []
    current = datetime.fromisoformat(start)
    for index in range(len(scores)):
        if index == gap_after:
            current += timedelta(minutes=30)  # double step = gap
        timestamps.append(current)
        current += timedelta(minutes=15)
    return pd.DataFrame(
        {
            "endpoint_timestamp": timestamps,
            "segment_index": segment,
            "final_segment_id": 285,
            "partition": "calibration",
            "anomaly_score": scores,
        }
    )


def test_persistence_confirms_after_n_enter():
    events, annotated = run_event_logic(build_frame([1.2] * 9), POLICY)
    assert len(events) == 1
    assert events.iloc[0]["confirmation_delay_minutes"] == 120.0  # 8 intervals x 15 min
    assert events.iloc[0]["anomalous_endpoints"] == 9
    assert (annotated["event_state"] == "event_exceedance").sum() == 9


def test_persistence_below_n_enter_confirms_nothing():
    events, _ = run_event_logic(build_frame([1.2] * 8), POLICY)
    assert len(events) == 0


def test_entry_threshold_is_strict_and_uses_approved_persistence_policy():
    tracker = EndpointEventTracker(POLICY)
    timestamps = pd.date_range("2020-02-05T16:00:00", periods=12, freq="15min")

    equality_results = [tracker.update(ts, ENTRY) for ts in timestamps[:3]]
    assert all(result["event_state"] == "normal" for result in equality_results)
    assert all(result["exceeds_entry"] is False for result in equality_results)

    exceedance_results = [
        tracker.update(ts, ENTRY + 0.01) for ts in timestamps[3:12]
    ]
    assert [result["event_state"] for result in exceedance_results[:8]] == [
        "pending_exceedance"
    ] * 8
    assert exceedance_results[-1]["event_state"] == "event_exceedance"
    assert exceedance_results[-1]["event_confirmed"]["n_enter"] == 9
    assert POLICY.exit_ratio == 0.80
    assert POLICY.n_exit == 3


def test_counter_resets_on_timestamp_gap():
    scores = [1.2] * 8 + [1.2] * 8
    events, _ = run_event_logic(with_gap(scores, gap_after=8), POLICY)
    assert len(events) == 0  # neither run reaches nine consecutive endpoints


def test_counter_resets_on_segment_boundary():
    frame_a = build_frame([1.2] * 8, segment=2)
    frame_b = build_frame([1.2] * 8, start="2020-02-20T00:00:00", segment=6)
    events, _ = run_event_logic(
        pd.concat([frame_a, frame_b], ignore_index=True), POLICY
    )
    assert len(events) == 0


def test_invalid_score_resets_counter():
    scores = [1.2] * 8 + [np.nan] + [1.2] * 8
    events, annotated = run_event_logic(build_frame(scores), POLICY)
    assert len(events) == 0
    assert (annotated["event_state"] == "invalid_score").sum() == 1


def test_hysteresis_keeps_event_open_until_n_exit():
    scores = [1.2] * 9 + [0.85] * 5 + [0.5] * 3 + [0.1]
    events, annotated = run_event_logic(build_frame(scores), POLICY)
    assert len(events) == 1
    event = events.iloc[0]
    assert event["end_status"] == "closed_by_exit_rule"
    assert event["anomalous_endpoints"] == 9
    # Event stays open through the hysteresis band (0.8 <= 0.85 <= 1.0).
    assert event["event_end_timestamp"] == annotated["endpoint_timestamp"].iloc[13].isoformat()
    # Close happens on the third consecutive below-exit endpoint.
    assert event["close_timestamp"] == annotated["endpoint_timestamp"].iloc[16].isoformat()


def test_re_exceedance_extends_event_and_resets_exit_counter():
    scores = [1.2] * 9 + [0.5] * 2 + [1.3] * 3 + [0.5] * 3
    events, _ = run_event_logic(build_frame(scores), POLICY)
    assert len(events) == 1  # exit run of 2 was interrupted; event continued
    assert events.iloc[0]["end_status"] == "closed_by_exit_rule"
    assert events.iloc[0]["anomalous_endpoints"] == 12


def test_event_censored_at_data_end():
    events, _ = run_event_logic(build_frame([1.2] * 12), POLICY)
    assert len(events) == 1
    assert events.iloc[0]["end_status"] == "censored_at_data_end"
    assert events.iloc[0]["close_timestamp"] is None


def test_active_event_never_crosses_segment_boundary():
    frame_a = build_frame([1.2] * 12, segment=2)
    frame_b = build_frame([1.2] * 5, start="2020-02-20T00:00:00", segment=6)
    events, _ = run_event_logic(
        pd.concat([frame_a, frame_b], ignore_index=True), POLICY
    )
    assert len(events) == 1
    assert events.iloc[0]["end_status"] == "closed_at_segment_boundary"
    assert events.iloc[0]["segment_index"] == 2


def test_threshold_candidates_match_definitions():
    rng = np.random.default_rng(42)
    scores = rng.gamma(shape=2.0, scale=0.4, size=500)
    candidates = compute_threshold_candidates(scores)
    assert len(candidates) == 6
    by_name = {candidate["method"]: candidate for candidate in candidates}
    assert by_name["percentile_95"]["threshold_value"] == pytest.approx(
        np.percentile(scores, 95)
    )
    assert by_name["percentile_97_5"]["threshold_value"] == pytest.approx(
        np.percentile(scores, 97.5)
    )
    assert by_name["percentile_99"]["threshold_value"] == pytest.approx(
        np.percentile(scores, 99)
    )
    median = float(np.median(scores))
    mad = float(np.median(np.abs(scores - median)))
    for k in (3.0, 3.5, 4.0):
        name = candidate_name("mad_k", k)
        expected = median + k * 1.4826 * mad
        assert by_name[name]["threshold_value"] == pytest.approx(expected)
        assert by_name[name]["parameters"]["mad_scale_factor"] == 1.4826


def test_evaluate_candidate_metrics():
    scores = np.concatenate([np.full(300, 0.5), np.full(12, 2.5)])
    frame = build_frame(scores)
    candidate = {"method": "percentile_95", "family": "empirical_percentile", "threshold_value": 1.0, "parameters": {}}
    result = evaluate_candidate(frame, candidate, endpoint_hours=len(scores) * 0.25)
    assert result["exceedance_endpoints"] == 12
    assert result["confirmed_events"] == 1
    assert result["segments_with_events"] == 1
    assert result["events_per_endpoint_hour"] == pytest.approx(1 / (len(scores) * 0.25))
    assert result["isolated_exceedance_runs"] == 0


def test_selection_rule_prefers_neutral_target():
    evaluations = [
        {
            "method": "a",
            "family": "empirical_percentile",
            "exceedance_rate_pct": 5.0,
            "confirmed_events": 3,
            "segments_with_events": 2,
            "threshold_value": 1.0,
        },
        {
            "method": "b",
            "family": "median_mad",
            "exceedance_rate_pct": 2.6,
            "confirmed_events": 2,
            "segments_with_events": 2,
            "threshold_value": 1.5,
        },
        {
            "method": "c",
            "family": "empirical_percentile",
            "exceedance_rate_pct": 1.0,
            "confirmed_events": 1,
            "segments_with_events": 1,
            "threshold_value": 2.0,
        },
    ]
    chosen, rationale = select_provisional_threshold(evaluations)
    assert chosen["method"] == "b"
    assert "2.5%" in rationale
    assert "provisional" in rationale


def test_event_logic_is_reproducible():
    rng = np.random.default_rng(3)
    scores = rng.gamma(2.0, 0.4, size=200)
    events_a, annotated_a = run_event_logic(build_frame(scores), POLICY)
    events_b, annotated_b = run_event_logic(build_frame(scores), POLICY)
    pd.testing.assert_frame_equal(events_a, events_b)
    pd.testing.assert_frame_equal(annotated_a, annotated_b)


def test_layer1_cannot_be_suppressed_or_delayed():
    layer1_alarms = [
        {"timestamp": "2020-03-01T10:00:00+00:00", "rule_id": "L1_CURRENT_HIGH", "alert_id": "A1"},
        {"timestamp": "2020-03-01T10:15:00+00:00", "rule_id": "L1_OTI_WARNING", "alert_id": "A2"},
    ]
    layer2_events = [
        {
            "event_id": "CAL-E001",
            "event_start_timestamp": "2020-03-01T09:00:00+00:00",
            "event_end_timestamp": "2020-03-01T12:00:00+00:00",
        }
    ]
    combined = combine_layer_outputs(layer1_alarms, layer2_events)
    assert combined["layer1_alarm_count"] == 2
    for original, record in zip(layer1_alarms, combined["layer1_alarms"]):
        assert record["timestamp"] == original["timestamp"]  # never delayed
        assert record["alert_id"] == original["alert_id"]  # never suppressed or replaced
        assert record["source"] == "layer1"
        assert record["suppressed_by_layer2"] is False
        assert record["delayed_by_layer2"] is False
    assert all(event["source"] == "layer2" for event in combined["layer2_events"])
    assert combined["layer2_event_count"] == 1


def test_combined_status_taxonomy():
    assert combined_status(True, False) == "layer1_only"
    assert combined_status(False, True) == "layer2_only"
    assert combined_status(True, True) == "both"
    assert combined_status(False, False) == "neither"


def test_status_timeline_maps_overlaps():
    timestamps = [
        datetime(2020, 3, 1, 9, 0),
        datetime(2020, 3, 1, 10, 0),
        datetime(2020, 3, 1, 13, 0),
    ]
    timeline = status_timeline(
        timestamps,
        layer1_alarm_timestamps={timestamps[1]},
        layer2_events=[
            {
                "event_start_timestamp": "2020-03-01T09:00:00",
                "event_end_timestamp": "2020-03-01T12:00:00",
            }
        ],
    )
    assert [entry["combined_status"] for entry in timeline] == [
        "layer2_only",
        "both",
        "neither",
    ]


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
