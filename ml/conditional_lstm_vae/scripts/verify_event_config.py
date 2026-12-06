"""Work 9 - verify approved event settings and check event fragmentation.

Confirms the approved configuration against the frozen threshold artifact and
the shared event module, then measures event fragmentation and repeated event
creation on:
  * the frozen test partition with the frozen P97.5 threshold (baseline), and
  * every retrospective month-held-out fold for the primary score version
    (C_max) using only the fold's frozen inner-derived threshold/scales.

No merge policy exists and none is invented. Re-openings within 240 minutes are
reported as fragmentation evidence, not merged.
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
from gridguard_lstm_vae.events import EventPolicy, run_event_logic  # noqa: E402
from gridguard_lstm_vae.scoring_versions import aggregate, normalize_errors  # noqa: E402

FEATURES = list(C.FEATURE_COLUMNS)
TRANSFORMER = [f for f in FEATURES if f != "ATI"]


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def _segments_from_cadence(timestamps: pd.Series, interval_minutes: int) -> np.ndarray:
    """Assign segment ids, starting a new segment at any cadence break."""

    ts = pd.to_datetime(timestamps).reset_index(drop=True)
    segment = np.zeros(len(ts), dtype=int)
    current = 0
    for i in range(1, len(ts)):
        if ts.iloc[i] - ts.iloc[i - 1] != pd.Timedelta(minutes=interval_minutes):
            current += 1
        segment[i] = current
    return segment


def _fragmentation(frame: pd.DataFrame, policy: EventPolicy, prefix: str) -> dict[str, Any]:
    ordered = frame.sort_values(["segment_index", "endpoint_timestamp"]).reset_index(drop=True)
    events, _ = run_event_logic(ordered, policy, event_prefix=prefix, partition="evaluation")
    exposure_hours = len(ordered) * policy.sampling_interval_minutes / 60.0
    result: dict[str, Any] = {
        "endpoints": int(len(ordered)),
        "exposure_hours": float(exposure_hours),
        "events": int(len(events)),
        "events_per_24h": float(len(events) / exposure_hours * 24.0) if exposure_hours else None,
    }
    if events.empty:
        result.update(
            {
                "mean_duration_minutes": None,
                "median_duration_minutes": None,
                "reopenings_within_240min": 0,
                "reopening_fraction": 0.0,
                "events_per_segment": {},
            }
        )
        return result
    durations = pd.to_numeric(events["event_duration_minutes"], errors="coerce")
    starts = pd.to_datetime(events["event_start_timestamp"])
    ends = pd.to_datetime(events["event_end_timestamp"])
    reopenings = 0
    for i in range(1, len(events)):
        if starts.iloc[i] - ends.iloc[i - 1] <= pd.Timedelta(minutes=240):
            reopenings += 1
    result.update(
        {
            "mean_duration_minutes": float(durations.mean()),
            "median_duration_minutes": float(durations.median()),
            "reopenings_within_240min": int(reopenings),
            "reopening_fraction": float(reopenings / max(1, len(events) - 1)),
            "events_per_segment": {
                str(k): int(v) for k, v in events.groupby("segment_index").size().items()
            },
        }
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify event settings and fragmentation.")
    parser.add_argument("--experiments", type=Path,
                        default=PROJECT_DIR / "experiments" / "post_impl_v1")
    args = parser.parse_args(argv)
    exp = args.experiments

    threshold_config = json.loads((C.EVALUATION_DIR / "selected_threshold.json").read_text(encoding="utf-8"))
    frozen_policy = threshold_config["event_policy"]

    checks = {
        "config_constants": {
            "N_ENTER": int(C.N_ENTER),
            "EXIT_THRESHOLD_RATIO": float(C.EXIT_THRESHOLD_RATIO),
            "N_EXIT": int(C.N_EXIT),
        },
        "frozen_artifact": {
            "n_enter": int(frozen_policy["n_enter"]),
            "exit_ratio": float(frozen_policy["exit_ratio"]),
            "n_exit": int(frozen_policy["n_exit"]),
            "sampling_interval_minutes": int(frozen_policy["sampling_interval_minutes"]),
        },
        "approved_expected": {"n_enter": 9, "exit_ratio": 0.80, "n_exit": 3},
        "span_minutes": {
            "n_enter_span_from_first_to_ninth": (int(C.N_ENTER) - 1) * int(C.SAMPLING_INTERVAL_MINUTES),
            "n_exit_span_from_first_to_third": (int(C.N_EXIT) - 1) * int(C.SAMPLING_INTERVAL_MINUTES),
        },
        "forbidden_settings_present": {
            "n_exit_equals_4": int(C.N_EXIT) == 4,
            "minimum_hold_120min": hasattr(C, "MIN_EVENT_HOLD_MINUTES"),
            "merge_gap_240min": hasattr(C, "MERGE_GAP_MINUTES"),
        },
    }
    matches = (
        checks["config_constants"]["N_ENTER"] == 9
        and abs(checks["config_constants"]["EXIT_THRESHOLD_RATIO"] - 0.80) < 1e-12
        and checks["config_constants"]["N_EXIT"] == 3
        and checks["frozen_artifact"]["n_enter"] == 9
        and abs(checks["frozen_artifact"]["exit_ratio"] - 0.80) < 1e-12
        and checks["frozen_artifact"]["n_exit"] == 3
    )
    checks["values_match_approved"] = bool(matches)

    # ---- baseline frozen test partition ----
    test = pd.read_csv(C.SCORES_DIR / "test_scores.csv", parse_dates=["endpoint_timestamp"])
    baseline_policy = EventPolicy(
        entry_threshold=float(threshold_config["threshold_value"]),
        exit_ratio=float(frozen_policy["exit_ratio"]),
        n_enter=int(frozen_policy["n_enter"]),
        n_exit=int(frozen_policy["n_exit"]),
    )
    baseline = _fragmentation(
        test[["endpoint_timestamp", "segment_index", "anomaly_score"]].rename(
            columns={"anomaly_score": "anomaly_score"}
        ),
        baseline_policy,
        "CFG-TEST",
    )

    # ---- retrospective month-held-out folds (C_max primary) ----
    folds: dict[str, Any] = {}
    manifest = json.loads((exp / "cv" / "cv_manifest.json").read_text(encoding="utf-8"))
    for fold_name, info in manifest["folds"].items():
        if info.get("status") != "OK":
            folds[fold_name] = {"status": "INSUFFICIENT_EVIDENCE", "reason": info.get("reason")}
            continue
        scales_path = exp / "feature_scales" / f"fold_{fold_name}_scales.json"
        thresholds_path = exp / "thresholds" / f"fold_{fold_name}_thresholds.json"
        if not scales_path.exists() or not thresholds_path.exists():
            folds[fold_name] = {"status": "INSUFFICIENT_EVIDENCE", "reason": "missing frozen scales/threshold"}
            continue
        scales = json.loads(scales_path.read_text(encoding="utf-8"))["scales"]
        threshold = float(
            json.loads(thresholds_path.read_text(encoding="utf-8"))["thresholds"]["C_max"]["threshold"]["threshold_value"]
        )
        fold_policy = EventPolicy(entry_threshold=threshold, exit_ratio=float(C.EXIT_THRESHOLD_RATIO),
                                  n_enter=int(C.N_ENTER), n_exit=int(C.N_EXIT))
        per_seed = {}
        for seed_dir in sorted((exp / "cv" / f"outer_{fold_name}").glob("seed_*")):
            seed = seed_dir.name.split("_")[1]
            scores = pd.read_csv(seed_dir / "heldout_scores.csv", parse_dates=["endpoint_timestamp"])
            errors = scores[[f"feature_mse_{f}" for f in FEATURES]].to_numpy(dtype=float)
            z = normalize_errors(errors, scales, FEATURES)
            combined = aggregate(z, FEATURES, TRANSFORMER, "max")
            frame = pd.DataFrame({
                "endpoint_timestamp": scores["endpoint_timestamp"],
                "segment_index": _segments_from_cadence(scores["endpoint_timestamp"], C.SAMPLING_INTERVAL_MINUTES),
                "anomaly_score": combined,
            })
            per_seed[seed] = _fragmentation(frame, fold_policy, f"CFG-{fold_name}-{seed}")
        folds[fold_name] = {"status": "EVALUATED", "threshold": threshold, "per_seed": per_seed}

    report = {
        "report_type": "work9_event_configuration_verification",
        "generated_at_utc": pd.Timestamp.now(tz="UTC").isoformat(),
        "configuration_checks": checks,
        "baseline_frozen_test_partition": baseline,
        "retrospective_month_held_out_folds": folds,
        "notes": [
            "No merge-gap policy exists; re-openings within 240 minutes are reported, not merged.",
            "Fragmentation is reported for the frozen baseline and for the retrospective C_max month-held-out folds.",
            "The calibration and runtime event-state logic share one implementation (gridguard_lstm_vae.events).",
        ],
    }
    out = exp / "reports" / "work9_event_configuration_verification.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(_jsonable(report), indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(_jsonable({"values_match_approved": matches, "baseline": baseline,
                                "fold_count": len(folds)}), indent=2))
    print(f"report: {out}")
    return 0 if matches else 1


if __name__ == "__main__":
    raise SystemExit(main())
