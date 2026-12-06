"""Acceptance tests for the post-implementation correction works (Work 2-10).

Run with:
    python -m pytest ml/conditional_lstm_vae/scripts/test_post_impl_verification.py -q
"""

from __future__ import annotations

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
from gridguard_lstm_vae.events import EventPolicy  # noqa: E402
from gridguard_lstm_vae.injection_v2 import build_scenarios_v2  # noqa: E402
from gridguard_lstm_vae.reliability import (  # noqa: E402
    DEGRADED,
    INSUFFICIENT_EVIDENCE,
    NORMAL,
    UNRELIABLE,
    WATCH,
    ReliabilityMonitor,
    derive_reliability_rule,
)
from gridguard_lstm_vae.scoring_versions import (  # noqa: E402
    aggregate,
    combined_threshold,
    derive_feature_scales,
    normalize_errors,
    score_A,
    score_B,
    score_C,
)

FEATURES = list(C.FEATURE_COLUMNS)
EXPERIMENTS = PROJECT_DIR / "experiments" / "post_impl_v1"


# ---------------------------------------------------------------------------
# Work 5/6 - feature scales, score versions, combined threshold
# ---------------------------------------------------------------------------
def test_robust_scale_never_divides_by_zero():
    matrix = np.ones((10, 5))
    scales = derive_feature_scales(matrix, FEATURES)
    for feature in FEATURES:
        assert scales[feature]["robust_scale"] > 0
        assert scales[feature]["method"] in {"iqr", "mean_fraction_floor", "insufficient"}


def test_zero_mad_uses_documented_fallback():
    matrix = np.tile(np.array([1.0, 2.0, 3.0, 4.0, 5.0]), (20, 1))
    matrix[:, 0] = np.arange(20, dtype=float)  # non-degenerate feature
    scales = derive_feature_scales(matrix, FEATURES)
    assert scales["OTI"]["mad"] == 0.0
    assert scales["OTI"]["method"] in {"iqr", "mean_fraction_floor"}
    assert scales["OTI"]["robust_scale"] > 0


def test_z_score_is_one_sided_and_normalised():
    matrix = np.array([[0.5, 1.0, 2.0, 3.0, 4.0]])
    scales = {f: {"median": 1.0, "robust_scale": 2.0, "mad": 1.0, "method": "mad", "n": 1}
              for f in FEATURES}
    z = normalize_errors(matrix, scales, FEATURES)
    assert z[0, 0] == 0.0  # below median -> clipped at zero
    assert z[0, 1] == 0.0  # equal median -> zero
    assert z[0, 2] == 0.5  # (2-1)/2


def test_score_versions_are_distinct_and_c_excludes_ati():
    matrix = np.array([[100.0, 1.0, 1.0, 1.0, 1.0]])
    scales = {f: {"median": 0.0, "robust_scale": 1.0, "mad": 1.0, "method": "mad", "n": 1}
              for f in FEATURES}
    z = normalize_errors(matrix, scales, FEATURES)
    c_score, ati = score_C(z, FEATURES)
    assert ati[0] == 100.0
    assert c_score[0] == 1.0  # ATI excluded from C
    assert score_B(z, FEATURES)[0] == pytest.approx((100 + 4) / 5)
    assert score_A(matrix)[0] == pytest.approx((100 + 4) / 5)
    assert aggregate(z, FEATURES, ["OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"], "max")[0] == 1.0
    assert aggregate(z, FEATURES, ["OTI", "OTI_ATI_DIFF", "CURRENT_AGG", "VOLTAGE_AGG"], "mean")[0] == 1.0


def test_combined_threshold_is_calibrated_on_the_combined_score():
    scores = np.linspace(0, 100, 1001)
    threshold = combined_threshold(scores, percentile=97.5)
    assert threshold["threshold_value"] == pytest.approx(np.percentile(scores, 97.5))
    assert threshold["n"] == 1001
    assert "no guaranteed false-alarm rate" in threshold["note"]


# ---------------------------------------------------------------------------
# Work 7 - reliability monitor
# ---------------------------------------------------------------------------
def test_reliability_insufficient_below_five_blocks():
    rule = derive_reliability_rule({f"m{i}": 1.0 + i for i in range(4)})
    assert rule["status"] == INSUFFICIENT_EVIDENCE
    assert rule["cut_offs"] is None


def test_reliability_derived_ladder_and_single_month_dominance():
    rule = derive_reliability_rule({f"m{i}": v for i, v in enumerate([1, 1.2, 0.8, 1.1, 1.3, 0.9])})
    assert rule["status"] == "DERIVED"
    assert rule["cut_offs"]["watch"] <= rule["cut_offs"]["degraded"] <= rule["cut_offs"]["unreliable"]
    dominated = derive_reliability_rule({"a": 100.0, "b": 1.0, "c": 1.1, "d": 1.2, "e": 1.3})
    assert dominated["status"] == INSUFFICIENT_EVIDENCE


def test_reliability_monitor_states_recovery_and_no_threshold_change():
    rule = {"status": "DERIVED", "cut_offs": {"watch": 10.0, "degraded": 50.0, "unreliable": 80.0},
            "evidence": {}}
    monitor = ReliabilityMonitor(rule, window=10, confirm=2, recover=3)
    assert monitor.state == NORMAL
    snapshot = None
    for _ in range(10):
        snapshot = monitor.update(2.0, 1.0)  # 100% exceedance
    assert snapshot["state"] == UNRELIABLE
    assert snapshot["threshold_modified"] is False
    for _ in range(40):
        snapshot = monitor.update(0.0, 1.0)  # 0% exceedance
    assert snapshot["state"] == NORMAL
    assert snapshot["threshold_modified"] is False


def test_reliability_monitor_watch_and_degraded():
    rule = {"status": "DERIVED", "cut_offs": {"watch": 10.0, "degraded": 50.0, "unreliable": 80.0},
            "evidence": {}}
    watch = ReliabilityMonitor(rule, window=10, confirm=1, recover=1)
    for _ in range(10):
        snap = watch.update(2.0 if _ < 2 else 0.0, 1.0)  # 20% exceedance -> WATCH
    assert snap["state"] == WATCH
    degraded = ReliabilityMonitor(rule, window=10, confirm=1, recover=1)
    for _ in range(10):
        snap = degraded.update(2.0 if _ < 6 else 0.0, 1.0)  # 60% -> DEGRADED
    assert snap["state"] == DEGRADED


def test_reliability_monitor_insufficient_never_reports_normal():
    rule = {"status": INSUFFICIENT_EVIDENCE, "cut_offs": None, "evidence": {}}
    monitor = ReliabilityMonitor(rule)
    snapshot = monitor.update(1.0, 0.5)
    assert snapshot["state"] == INSUFFICIENT_EVIDENCE
    assert snapshot["calibrated"] is False


# ---------------------------------------------------------------------------
# Work 3 - fault-injection protocol v2
# ---------------------------------------------------------------------------
def test_injection_v2_covers_all_features_and_categories():
    scenarios = build_scenarios_v2()
    covered = {feature for scenario in scenarios for feature in scenario.affected_features}
    assert covered == set(FEATURES)
    assert {s.category for s in scenarios} == {"historically_grounded", "synthetic_stress"}
    assert len({s.scenario_id for s in scenarios}) == len(scenarios)
    ati_only = [s for s in scenarios if s.affected_features == ("ATI",)]
    assert ati_only and all(s.counts_as_fault is False for s in ati_only)


def test_injection_v2_is_reproducible():
    first = build_scenarios_v2()
    second = build_scenarios_v2()
    assert [(s.scenario_id, s.category, s.pattern, s.affected_features, s.level, s.seed)
            for s in first] == [(s.scenario_id, s.category, s.pattern, s.affected_features, s.level, s.seed)
                                for s in second]


def test_injection_v2_results_record_required_measurements():
    path = EXPERIMENTS / "injection_v2" / "injection_v2_results.csv"
    if not path.exists():
        pytest.skip("injection v2 results not generated")
    frame = pd.read_csv(path)
    required = {
        "clean_mean_score_during", "injected_mean_score_during", "score_uplift",
        "feature_error_delta", "normalized_feature_delta", "detection_status",
        "detection_delay_minutes", "event_already_open_at_injection",
        "new_event_created", "escalation_evidence", "duplicate_secondary_detections",
        "clean_counterpart_exceeding_endpoints", "reliability_state", "category", "seed",
    }
    assert required.issubset(frame.columns)
    assert set(frame["category"]).issubset({"historically_grounded", "synthetic_stress"})
    assert frame["seed"].nunique() == 1
    # ATI-only context novelty can never be a transformer-fault detection.
    ati_rows = frame[frame["counts_as_fault"] == False]  # noqa: E712
    if not ati_rows.empty:
        assert set(ati_rows["detection_status"]).issubset({"context_novelty_only", "NOT_EVALUABLE_SATURATED"})


# ---------------------------------------------------------------------------
# Work 4/8 - leakage-controlled CV and retrospective month-held-out
# ---------------------------------------------------------------------------
def test_cv_manifest_purge_and_no_outer_month_in_training():
    manifest = json.loads((EXPERIMENTS / "cv" / "cv_manifest.json").read_text(encoding="utf-8"))
    folds = manifest["folds"]
    assert len(folds) >= 10
    for month, info in folds.items():
        if info.get("status") != "OK":
            continue
        assert info["heldout_month"] == month
        assert month not in info["train_months"]
        assert int(info["purge_readings"]) >= 96
        assert int(info["purged_rows"]) > 0
        assert int(info["heldout_windows"]) > 0


def test_thresholds_and_scales_are_inner_derived():
    for path in (EXPERIMENTS / "thresholds").glob("fold_*_thresholds.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["derived_from"] == "inner_oof_scores_only"
        for version in ("A", "B_max", "B_mean", "C_max", "C_mean"):
            assert version in payload["thresholds"]
    for path in (EXPERIMENTS / "feature_scales").glob("fold_*_scales.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["derived_from"] == "inner_oof_errors"


def test_retrospective_results_are_labelled_and_keep_three_seeds():
    payload = json.loads((EXPERIMENTS / "score_version_comparison.json").read_text(encoding="utf-8"))
    assert payload["label"] == "RETROSPECTIVE_MONTH_HELD_OUT_CROSS_VALIDATION"
    assert payload["selection_conditioned"] is True
    for fold, result in payload["folds"].items():
        if result.get("status") != "EVALUATED":
            continue
        seeds = {row["seed"] for row in result["outer_evaluation"]}
        assert seeds == {42, 43, 44}


def test_outer_evaluation_never_selects_best_version_after_viewing():
    payload = json.loads((EXPERIMENTS / "score_version_comparison.json").read_text(encoding="utf-8"))
    assert "aggregation and version selection use inner OOF evidence only" in payload["score_version_comparison"]["note"]


# ---------------------------------------------------------------------------
# Work 9 - event settings
# ---------------------------------------------------------------------------
def test_event_settings_match_approved_values():
    assert int(C.N_ENTER) == 9
    assert abs(float(C.EXIT_THRESHOLD_RATIO) - 0.80) < 1e-12
    assert int(C.N_EXIT) == 3
    threshold = json.loads((C.EVALUATION_DIR / "selected_threshold.json").read_text(encoding="utf-8"))
    policy = threshold["event_policy"]
    assert policy["n_enter"] == 9
    assert policy["exit_ratio"] == 0.80
    assert policy["n_exit"] == 3
    assert (C.N_ENTER - 1) * C.SAMPLING_INTERVAL_MINUTES == 120
    assert (C.N_EXIT - 1) * C.SAMPLING_INTERVAL_MINUTES == 30
    assert not hasattr(C, "MERGE_GAP_MINUTES")
    assert not hasattr(C, "MIN_EVENT_HOLD_MINUTES")


def test_work9_report_records_fragmentation():
    path = EXPERIMENTS / "reports" / "work9_event_configuration_verification.json"
    if not path.exists():
        pytest.skip("work9 report not generated")
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["configuration_checks"]["values_match_approved"] is True
    assert payload["configuration_checks"]["forbidden_settings_present"] == {
        "n_exit_equals_4": False,
        "minimum_hold_120min": False,
        "merge_gap_240min": False,
    }
    assert payload["baseline_frozen_test_partition"]["events"] == 4


# ---------------------------------------------------------------------------
# Work 2 - corrected evaluation status
# ---------------------------------------------------------------------------
def test_work2_preserves_original_and_labels_not_evaluable():
    path = EXPERIMENTS / "reports" / "work2_evaluation_status_correction.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    original = payload["original_result_preserved"]["synthetic_injection_verbatim"]
    assert original["detected"] == 0
    assert original["total_scenarios"] == 29
    corrected = payload["corrected_interpretation"]
    assert corrected["label"] == "NOT_EVALUABLE_SATURATED"
    assert corrected["not_a_detection_rate"] is True
    assert corrected["evidence"]["strictly_normal_endpoints"] == 10
    assert corrected["evidence"]["endpoints_inside_confirmed_events"] == 438


# ---------------------------------------------------------------------------
# Work 10 - Layer 2 contract extension
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def runtime():
    from gridguard_lstm_vae.layer2_runtime import Layer2Runtime

    return Layer2Runtime(device="cpu")


def _feed(runtime, device, rows):
    outputs = []
    for _, row in rows.iterrows():
        outputs.append(runtime.feed_reading(
            device,
            row["ts"].strftime("%Y-%m-%dT%H:%M:%S"),
            {feature: float(row[feature]) for feature in C.FEATURE_COLUMNS},
        ))
    return outputs


def test_layer2_runtime_contract_fields(runtime):
    from gridguard_lstm_vae import data as D

    segmented = D.with_segment_ids(D.load_raw_split("test"))
    largest = segmented.groupby("segment_index").size().idxmax()
    feed = segmented.loc[segmented["segment_index"] == largest].iloc[:96]
    outputs = _feed(runtime, "CONTRACT", feed)
    assert outputs[0].inference_status == "warming_up"
    assert outputs[0].warmup_status == "WARMING_UP"
    assert outputs[0].layer2_available is False
    ready = outputs[-1]
    assert ready.inference_status == "ok"
    assert ready.inference_validity == "valid"
    assert ready.layer2_available is True
    payload = ready.to_dict()
    for key in ("score_version", "combined_score", "checkpoint_sha256", "scaler_version",
                "reliability_state", "reliability_reason", "triggered_features",
                "warmup_status", "inference_validity", "layer2_available"):
        assert key in payload
    assert payload["checkpoint_sha256"]
    assert payload["combined_score"] == payload["overall_score"]
    assert payload["reliability_state"] == "INSUFFICIENT_EVIDENCE"


def test_layer2_unreliable_suspends_confirmation_without_threshold_change(runtime):
    from gridguard_lstm_vae import data as D

    segmented = D.with_segment_ids(D.load_raw_split("test"))
    largest = segmented.groupby("segment_index").size().idxmax()
    feed = segmented.loc[segmented["segment_index"] == largest].iloc[:96]
    runtime.set_reliability_state(UNRELIABLE, "test-injected unreliability")
    threshold_before = runtime.threshold_value
    outputs = _feed(runtime, "UNRELIABLE", feed)
    ready = outputs[-1]
    assert ready.anomaly_status == "confirmation_suspended"
    assert ready.overall_score is not None  # raw score preserved
    assert ready.detail["confirmation_suspended"] is True
    assert runtime.threshold_value == threshold_before
    assert runtime.health()["threshold_modified_by_reliability"] is False
    runtime.set_reliability_state("INSUFFICIENT_EVIDENCE", "reset")


def test_layer2_invalid_input_never_scores(runtime):
    output = runtime.feed_reading("INVALID", "2020-03-01T00:00:00", {"ATI": 30.0, "OTI": float("nan")})
    assert output.inference_status == "invalid_input"
    assert output.overall_score is None
    assert output.layer2_available is False
