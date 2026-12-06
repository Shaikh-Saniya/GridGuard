"""Version D injection evaluation - independent per-feature flags and events.

Uses the frozen production model and calibration-partition normal errors only
for the frozen-model feature scales and thresholds.  The existing
``injection_v2`` outputs are never overwritten; this runner writes to
``experiments/post_impl_v1/feature_scoring/injection``.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae.events import EventPolicy  # noqa: E402
from gridguard_lstm_vae.feature_scoring import (  # noqa: E402
    ALERT_FEATURES,
    FEATURE_SCORE_VERSION,
    THRESHOLD_POLICY,
    calibrate_feature_thresholds,
)
from gridguard_lstm_vae.injection_v2 import run_injection_v2  # noqa: E402
from gridguard_lstm_vae.model import load_model_from_checkpoint, resolve_device  # noqa: E402
from gridguard_lstm_vae.scoring_versions import (  # noqa: E402
    aggregate,
    combined_threshold,
    derive_feature_scales,
    normalize_errors,
)

FEATURES = list(C.FEATURE_COLUMNS)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Version D injection evaluation.")
    parser.add_argument("--device", default="cpu")
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_DIR / "experiments" / "post_impl_v1" / "feature_scoring" / "injection",
    )
    args = parser.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    device = resolve_device(args.device)
    model, _ = load_model_from_checkpoint(C.MODELS_DIR / "lstm_vae_best.pt", device)
    threshold_config = json.loads(
        (C.EVALUATION_DIR / "selected_threshold.json").read_text(encoding="utf-8")
    )
    policy = EventPolicy(
        entry_threshold=float(threshold_config["threshold_value"]),
        exit_ratio=float(threshold_config["event_policy"]["exit_ratio"]),
        n_enter=int(threshold_config["event_policy"]["n_enter"]),
        n_exit=int(threshold_config["event_policy"]["n_exit"]),
    )

    calibration = pd.read_csv(C.SCORES_DIR / "calibration_scores.csv")
    error_columns = [f"feature_mse_{feature}" for feature in FEATURES]
    calibration_errors = calibration[error_columns].to_numpy(dtype=float)
    scales = derive_feature_scales(calibration_errors, FEATURES)
    z_calibration = normalize_errors(calibration_errors, scales, FEATURES)
    feature_calibration = calibrate_feature_thresholds(z_calibration, FEATURES)
    if feature_calibration["status"] != "CALIBRATED":
        raise RuntimeError("frozen-model per-feature calibration failed")
    cmax_threshold = float(
        combined_threshold(aggregate(z_calibration, FEATURES, list(ALERT_FEATURES), "max"))[
            "threshold_value"
        ]
    )

    config = {
        "score_version": FEATURE_SCORE_VERSION,
        "threshold_policy": THRESHOLD_POLICY,
        "derived_from": "frozen model calibration-partition normal errors (held out for the frozen model)",
        "calibration_windows": int(len(calibration)),
        "scales": scales,
        "feature_calibration": feature_calibration,
        "cmax_baseline_threshold": cmax_threshold,
        "cmax_baseline_source": "frozen-model calibration C_max P97.5",
        "event_policy": {
            "n_enter": int(C.N_ENTER),
            "exit_ratio": float(C.EXIT_THRESHOLD_RATIO),
            "n_exit": int(C.N_EXIT),
        },
        "production_runtime_connected": False,
    }
    (args.out / "frozen_model_feature_config.json").write_text(
        json.dumps(_jsonable(config), indent=2, ensure_ascii=False), encoding="utf-8"
    )

    test_frame = pd.read_csv(C.SCORES_DIR / "test_scores.csv", parse_dates=["endpoint_timestamp"])
    output = run_injection_v2(
        model,
        device=device,
        policy=policy,
        feature_scales=scales,
        test_frame=test_frame,
        feature_thresholds=feature_calibration,
        cmax_threshold=cmax_threshold,
    )

    frame = pd.DataFrame(output["results"])
    frame.to_csv(
        args.out / "feature_injection_results.csv",
        index=False,
        float_format="%.10g",
    )

    fault_rows = frame[frame["counts_as_fault"] == True]  # noqa: E712
    evaluable_fault_rows = fault_rows[
        fault_rows["union_feature_detection_status"] != "NOT_EVALUABLE_SATURATED"
    ]
    summary = {
        "protocol": "Version D feature-wise injection evaluation",
        "score_version": FEATURE_SCORE_VERSION,
        "threshold_policy": THRESHOLD_POLICY,
        "model": "frozen production checkpoint",
        "scenarios": int(len(frame)),
        "placements": output["zone_endpoint_counts"],
        "categories": {
            str(key): int(value) for key, value in frame["category"].value_counts().items()
        },
        "by_union_feature_detection_status": {
            str(key): int(value)
            for key, value in frame["union_feature_detection_status"].value_counts().items()
        },
        "by_cmax_detection_status": {
            str(key): int(value)
            for key, value in frame["cmax_detection_status"].value_counts().items()
        },
        "fault_rows": int(len(fault_rows)),
        "evaluable_fault_rows": int(len(evaluable_fault_rows)),
        "expected_feature_flag_detected": int(
            evaluable_fault_rows["expected_feature_flag_detected"].sum()
        )
        if len(evaluable_fault_rows)
        else 0,
        "expected_feature_event_detected": int(
            evaluable_fault_rows["expected_feature_event_detected"].sum()
        )
        if len(evaluable_fault_rows)
        else 0,
        "expected_cmax_event_detected": int(
            evaluable_fault_rows["expected_cmax_event_detected"].sum()
        )
        if len(evaluable_fault_rows)
        else 0,
        "feature_flag_detection_rate_pct": (
            float(evaluable_fault_rows["expected_feature_flag_detected"].mean() * 100.0)
            if len(evaluable_fault_rows)
            else None
        ),
        "feature_event_detection_rate_pct": (
            float(evaluable_fault_rows["expected_feature_event_detected"].mean() * 100.0)
            if len(evaluable_fault_rows)
            else None
        ),
        "cmax_event_detection_rate_pct": (
            float(evaluable_fault_rows["expected_cmax_event_detected"].mean() * 100.0)
            if len(evaluable_fault_rows)
            else None
        ),
        "by_family": {},
        "interpretation": {
            "NOT_EVALUABLE_SATURATED": (
                "Injection inside an already-open event: new-event attribution is "
                "impossible; score/flag-level evidence is the valid signal."
            ),
            "new_event_detected": "A new confirmed feature/union event started at or after injection onset.",
            "not_detected": "No new event and no qualifying flag during the injection window.",
            "context_novelty_only": "ATI-only scenario; never counted as a transformer-fault detection.",
        },
        "seed": 42,
    }
    for family, group in frame.groupby("family"):
        evaluable = group[
            (group["counts_as_fault"] == True)  # noqa: E712
            & (group["union_feature_detection_status"] != "NOT_EVALUABLE_SATURATED")
        ]
        summary["by_family"][str(family)] = {
            "rows": int(len(group)),
            "evaluable_fault_rows": int(len(evaluable)),
            "mean_score_uplift": float(group["score_uplift"].mean()),
            "union_feature_new_events": int(group["union_feature_event_created"].sum()),
            "expected_feature_flag_detections": int(
                group["expected_feature_flag_detected"].sum()
            ),
            "expected_feature_event_detections": int(
                group["expected_feature_event_detected"].sum()
            ),
            "cmax_new_events": int(group["cmax_event_created"].sum()),
            "feature_flag_detection_rate_pct": (
                float(evaluable["expected_feature_flag_detected"].mean() * 100.0)
                if len(evaluable)
                else None
            ),
            "feature_event_detection_rate_pct": (
                float(evaluable["expected_feature_event_detected"].mean() * 100.0)
                if len(evaluable)
                else None
            ),
            "cmax_event_detection_rate_pct": (
                float(evaluable["expected_cmax_event_detected"].mean() * 100.0)
                if len(evaluable)
                else None
            ),
        }

    summary["by_expected_feature"] = {}
    for feature in ALERT_FEATURES:
        relevant = frame[
            frame["expected_alert_features"].apply(
                lambda values, feature=feature: feature in values
            )
        ]
        evaluable = relevant[
            relevant["union_feature_detection_status"] != "NOT_EVALUABLE_SATURATED"
        ]
        summary["by_expected_feature"][feature] = {
            "scenario_rows": int(len(relevant)),
            "evaluable_rows": int(len(evaluable)),
            "own_flag_detections": int(
                evaluable["feature_alert_flags_during"]
                .apply(lambda values, feature=feature: bool(values[feature]))
                .sum()
            )
            if len(evaluable)
            else 0,
            "own_event_detections": int(
                evaluable["feature_event_created"]
                .apply(lambda values, feature=feature: bool(values[feature]))
                .sum()
            )
            if len(evaluable)
            else 0,
            "own_flag_detection_rate_pct": (
                float(
                    evaluable["feature_alert_flags_during"]
                    .apply(lambda values, feature=feature: bool(values[feature]))
                    .mean()
                    * 100.0
                )
                if len(evaluable)
                else None
            ),
            "own_event_detection_rate_pct": (
                float(
                    evaluable["feature_event_created"]
                    .apply(lambda values, feature=feature: bool(values[feature]))
                    .mean()
                    * 100.0
                )
                if len(evaluable)
                else None
            ),
        }
    (args.out / "feature_injection_summary.json").write_text(
        json.dumps(_jsonable(summary), indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                key: summary[key]
                for key in (
                    "scenarios",
                    "fault_rows",
                    "evaluable_fault_rows",
                    "feature_flag_detection_rate_pct",
                    "feature_event_detection_rate_pct",
                    "cmax_event_detection_rate_pct",
                    "by_union_feature_detection_status",
                    "by_cmax_detection_status",
                )
            },
            indent=2,
        )
    )
    print(f"results: {args.out / 'feature_injection_results.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
