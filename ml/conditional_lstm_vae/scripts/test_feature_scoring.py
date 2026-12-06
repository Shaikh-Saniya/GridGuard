"""Unit, integration and regression tests for Version D feature-wise scoring.

Run with:
    python -m pytest ml/conditional_lstm_vae/scripts/test_feature_scoring.py -q
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae.feature_scoring import (  # noqa: E402
    ALERT_FEATURES,
    FEATURE_SCORE_VERSION,
    FeatureEventTracker,
    calibrate_feature_thresholds,
    feature_flag_matrix,
    feature_threshold_values,
    run_feature_event_logic,
)
from gridguard_lstm_vae.scoring_versions import aggregate, score_C  # noqa: E402

FEATURES = list(C.FEATURE_COLUMNS)
EXPERIMENTS = PROJECT_DIR / "experiments" / "post_impl_v1"
THRESHOLDS = {
    "OTI": 1.0,
    "OTI_ATI_DIFF": 1.0,
    "CURRENT_AGG": 1.0,
    "VOLTAGE_AGG": 1.0,
}


def _z(rows: int = 1) -> np.ndarray:
    return np.zeros((rows, len(FEATURES)), dtype=float)


def test_calibration_uses_independent_feature_distributions():
    rng = np.random.default_rng(7)
    z = _z(2000)
    z[:, FEATURES.index("OTI")] = rng.uniform(0, 1, 2000)
    z[:, FEATURES.index("CURRENT_AGG")] = rng.uniform(0, 10, 2000)
    calibration = calibrate_feature_thresholds(z, FEATURES)
    assert calibration["status"] == "CALIBRATED"
    assert calibration["per_feature_percentile"] == pytest.approx(99.375)
    assert set(calibration["thresholds"]) == set(ALERT_FEATURES)
    assert "ATI" not in calibration["thresholds"]
    values = feature_threshold_values(calibration)
    assert values["CURRENT_AGG"] > values["OTI"]
    assert all(item["n"] == 2000 for item in calibration["thresholds"].values())


def test_one_feature_crossing_is_not_hidden_by_another_feature():
    z = _z(2)
    z[0, FEATURES.index("OTI")] = 100.0
    z[1, FEATURES.index("CURRENT_AGG")] = 100.0
    flags = feature_flag_matrix(z, FEATURES, THRESHOLDS)
    assert flags.shape == (2, len(ALERT_FEATURES))
    assert flags[0, ALERT_FEATURES.index("OTI")]
    assert not flags[0, ALERT_FEATURES.index("CURRENT_AGG")]
    assert flags[1, ALERT_FEATURES.index("CURRENT_AGG")]
    assert not flags[1, ALERT_FEATURES.index("OTI")]


def test_ati_is_context_only_and_never_an_alert_channel():
    z = _z(1)
    z[0, FEATURES.index("ATI")] = 1e6
    calibration = calibrate_feature_thresholds(z, FEATURES)
    assert "ATI" not in calibration["thresholds"]
    flags = feature_flag_matrix(z, FEATURES, calibration)
    assert not flags.any()

    timestamps = pd.date_range("2020-01-01", periods=12, freq="15min")
    frame = pd.DataFrame({"endpoint_timestamp": timestamps, "segment_index": 0})
    z = _z(12)
    z[:, FEATURES.index("ATI")] = 100.0
    union_events, feature_events, annotated = run_feature_event_logic(
        frame, z, FEATURES, THRESHOLDS, event_prefix="ATI"
    )
    assert union_events.empty
    assert feature_events.empty
    assert not annotated["any_feature_flag"].any()


def test_insufficient_evidence_is_reported_honestly():
    z = _z(10)
    z[:, :] = np.nan
    calibration = calibrate_feature_thresholds(z, FEATURES)
    assert calibration["status"] == "INSUFFICIENT_EVIDENCE"
    for feature in ALERT_FEATURES:
        assert calibration["thresholds"][feature]["status"] == "INSUFFICIENT_EVIDENCE"
        assert calibration["thresholds"][feature]["threshold_value"] is None


def test_incremental_tracker_keeps_feature_events_independent():
    tracker = FeatureEventTracker(
        THRESHOLDS,
        n_enter=3,
        n_exit=2,
        exit_ratio=0.80,
        event_prefix="T",
    )
    timestamps = pd.date_range("2020-01-01", periods=8, freq="15min")
    decisions = []
    for position, timestamp in enumerate(timestamps):
        oti = 2.0 if position < 5 else 0.0
        current = 0.0
        decisions.append(
            tracker.update(
                timestamp,
                {"OTI": oti, "OTI_ATI_DIFF": 0.0, "CURRENT_AGG": current, "VOLTAGE_AGG": 0.0},
            )
        )
    assert decisions[2]["feature_event_ids"]["OTI"]
    assert decisions[2]["any_feature_event"] is True
    assert decisions[2]["feature_event_ids"]["CURRENT_AGG"] == ""
    assert decisions[4]["event_closed"] == []
    assert decisions[6]["event_closed"], "OTI event should close after two below-exit endpoints"
    assert decisions[7]["any_feature_event"] is False
    assert tracker.trackers["OTI"].confirmed_events
    assert not tracker.trackers["CURRENT_AGG"].confirmed_events


def test_batch_and_incremental_feature_event_logic_agree():
    timestamps = pd.date_range("2020-01-01", periods=80, freq="15min")
    frame = pd.DataFrame({"endpoint_timestamp": timestamps, "segment_index": 0})
    z = _z(80)
    z[20:30, FEATURES.index("OTI")] = 5.0
    z[50:60, FEATURES.index("CURRENT_AGG")] = 5.0

    union_events, feature_events, annotated = run_feature_event_logic(
        frame, z, FEATURES, THRESHOLDS, event_prefix="B"
    )
    assert len(union_events) == 2
    assert set(feature_events["feature"]) == {"OTI", "CURRENT_AGG"}
    assert annotated["any_feature_flag"].sum() == 20

    tracker = FeatureEventTracker(THRESHOLDS, event_prefix="B")
    for position, timestamp in enumerate(timestamps):
        tracker.update(
            timestamp,
            {feature: float(z[position, FEATURES.index(feature)]) for feature in ALERT_FEATURES},
        )
    tracker_events = sum(len(item.confirmed_events) for item in tracker.trackers.values())
    assert tracker_events == len(feature_events)


def test_frozen_event_policy_is_unchanged():
    assert C.N_ENTER == 9
    assert C.EXIT_THRESHOLD_RATIO == pytest.approx(0.80)
    assert C.N_EXIT == 3


def test_new_score_version_is_not_the_production_default():
    from gridguard_lstm_vae.layer2_runtime import DEFAULT_SCORE_VERSION, Layer2Runtime

    assert DEFAULT_SCORE_VERSION == "A_original_five_feature_mean"
    assert FEATURE_SCORE_VERSION != DEFAULT_SCORE_VERSION
    signature = inspect.signature(Layer2Runtime.__init__)
    assert signature.parameters["score_version"].default == DEFAULT_SCORE_VERSION


def test_cmax_baseline_formula_is_preserved():
    z = np.zeros((1, len(FEATURES)))
    z[0, FEATURES.index("OTI")] = 3.0
    z[0, FEATURES.index("CURRENT_AGG")] = 7.0
    z[0, FEATURES.index("ATI")] = 100.0
    cmax = aggregate(z, FEATURES, list(ALERT_FEATURES), "max")
    assert cmax[0] == pytest.approx(7.0)
    c_score, ati = score_C(z, FEATURES)
    assert ati[0] == pytest.approx(100.0)
    assert c_score[0] == pytest.approx((3.0 + 7.0) / 4.0)


def test_frozen_threshold_and_cmax_artifacts_are_still_present():
    frozen = json.loads((C.EVALUATION_DIR / "selected_threshold.json").read_text(encoding="utf-8"))
    assert frozen["threshold_value"] == pytest.approx(1.2131887987199024)
    cmax_path = EXPERIMENTS / "thresholds" / "fold_2020-04_thresholds.json"
    if cmax_path.exists():
        payload = json.loads(cmax_path.read_text(encoding="utf-8"))
        assert payload["thresholds"]["C_max"]["threshold"]["threshold_value"] > 0


def test_feature_scoring_artifacts_are_labelled_and_inner_derived():
    summary_path = EXPERIMENTS / "feature_scoring" / "feature_scoring_summary.json"
    if not summary_path.exists():
        pytest.skip("feature scoring artifacts not generated")
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["label"] == "RETROSPECTIVE_MONTH_HELD_OUT_CROSS_VALIDATION"
    assert summary["independent_validation"] is False
    assert summary["selection_conditioned"] is True
    assert summary["production_runtime_connected"] is False
    assert summary["score_version"] == FEATURE_SCORE_VERSION
    assert summary["event_policy"] == {"n_enter": 9, "exit_ratio": 0.8, "n_exit": 3}
    for path in (EXPERIMENTS / "feature_scoring" / "folds").glob("fold_*_config.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["outer_month_used_for_calibration"] is False
        assert payload["derived_from"] == "inner_oof_normal_feature_errors_only"


def test_feature_injection_results_record_independent_channels():
    path = EXPERIMENTS / "feature_scoring" / "injection" / "feature_injection_results.csv"
    if not path.exists():
        pytest.skip("feature injection results not generated")
    frame = pd.read_csv(path)
    required = {
        "feature_thresholds",
        "feature_alert_flags_during",
        "feature_event_created",
        "feature_event_detection_status",
        "union_feature_detection_status",
        "cmax_detection_status",
        "expected_feature_flag_detected",
        "expected_feature_event_detected",
    }
    assert required.issubset(frame.columns)
    ati = frame[frame["counts_as_fault"] == False]  # noqa: E712
    if not ati.empty:
        assert set(ati["union_feature_detection_status"]).issubset(
            {"context_novelty_only", "NOT_EVALUABLE_SATURATED"}
        )
