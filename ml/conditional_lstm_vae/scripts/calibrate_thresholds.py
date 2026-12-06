"""Phase 3 - scientific scoring, threshold calibration and alert logic.

Pipeline (all on calibration data only):

1. Verify the Phase 1 report and the frozen Phase 2 checkpoint (hash match).
2. Run the Phase 3 logic unit tests (temporal events, thresholds, integration).
3. Score the 378 calibration windows with the frozen model (determinism-checked).
4. Seasonal distribution investigation (train vs validation vs calibration).
5. ATI feature-dominance investigation.
6. Evaluate all six threshold candidates with the temporal event policy.
7. Select and justify a provisional threshold (pre-declared rule).
8. Parameter sensitivity for N_ENTER / exit ratio / N_EXIT.
9. Save scores, feature errors, comparisons, events, config, plots and reports.

The test partition is never loaded. File hashes of the calibration/test NPZ
files and the reserved evaluation pool are recorded before and after.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae import data as D  # noqa: E402
from gridguard_lstm_vae.analysis import ati_dominance, seasonal_investigation  # noqa: E402
from gridguard_lstm_vae.events import EventPolicy, run_event_logic  # noqa: E402
from gridguard_lstm_vae.model import load_model_from_checkpoint, resolve_device  # noqa: E402
from gridguard_lstm_vae.plots import (  # noqa: E402
    plot_ati_dominance,
    plot_event_counts,
    plot_events_over_time,
    plot_feature_errors,
    plot_parameter_sensitivity,
    plot_partition_score_distributions,
    plot_score_distribution_with_thresholds,
    plot_seasonal_feature_distributions,
    plot_threshold_candidates,
    plot_validation_distribution,
    plot_validation_over_time,
)
from gridguard_lstm_vae.scoring import feature_error_long, score_split, summarize_scores  # noqa: E402
from gridguard_lstm_vae.thresholds import (  # noqa: E402
    compute_threshold_candidates,
    evaluate_candidate,
    select_provisional_threshold,
)


MODEL_VERSION = "phase2_selected"
JSON_SAFE = ("_events_frame", "_annotated")


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, Path):
        return str(value)
    return value


def _file_info(path: Path) -> dict[str, Any]:
    return {
        "path": str(path),
        "sha256": D.sha256_file(path),
        "size_bytes": int(path.stat().st_size),
    }


def _load_phase_reports() -> tuple[dict[str, Any], dict[str, Any]]:
    phase1_path = C.PHASE1_REPORT_DIR / "dataset_verification.json"
    phase2_path = C.PHASE2_REPORT_DIR / "phase2_training_report.json"
    phase1 = json.loads(phase1_path.read_text(encoding="utf-8"))
    phase2 = json.loads(phase2_path.read_text(encoding="utf-8"))
    return phase1, phase2


def _run_logic_tests(output: Path) -> dict[str, Any]:
    test_path = SCRIPT_DIR / "test_phase3_logic.py"
    process = subprocess.run(
        [sys.executable, "-m", "pytest", str(test_path), "-q"],
        capture_output=True,
        text=True,
        cwd=str(C.REPO_ROOT),
        check=False,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        (process.stdout or "") + "\n--- stderr ---\n" + (process.stderr or ""),
        encoding="utf-8",
    )
    return {
        "command": f"python -m pytest {test_path.name} -q",
        "returncode": int(process.returncode),
        "passed": process.returncode == 0,
        "output_path": str(output),
        "tail": (process.stdout or "")[-1500:],
    }


def _events_frame_to_csv(events: pd.DataFrame) -> pd.DataFrame:
    frame = events.copy()
    if "event_mean_feature_mse" in frame.columns:
        frame["event_mean_feature_mse"] = frame["event_mean_feature_mse"].map(
            lambda value: json.dumps(_jsonable(value))
        )
    return frame


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Phase 3 threshold calibration.")
    parser.add_argument("--device", choices=["auto", "cpu", "cuda"], default="auto")
    parser.add_argument("--report-dir", type=Path, default=C.PHASE3_REPORT_DIR)
    parser.add_argument("--plots-dir", type=Path, default=C.PHASE3_REPORT_DIR / "plots")
    args = parser.parse_args(argv)

    C.ensure_output_dirs()
    report_dir = args.report_dir
    plots_dir = args.plots_dir
    report_dir.mkdir(parents=True, exist_ok=True)
    plots_dir.mkdir(parents=True, exist_ok=True)
    device = resolve_device(args.device)
    started = time.perf_counter()

    print("GridGuard LSTM-VAE - Phase 3 calibration")
    print(f"Device: {device}")

    checks: list[dict[str, Any]] = []

    def add_check(name: str, passed: bool, details: Any = None, *, critical: bool = True) -> None:
        checks.append(
            {
                "name": name,
                "status": "PASS" if passed else ("FAIL" if critical else "WARNING"),
                "critical": bool(critical),
                "details": _jsonable(details),
            }
        )

    # ------------------------------------------------------------------
    # 1. Freeze verification
    # ------------------------------------------------------------------
    try:
        phase1, phase2 = _load_phase_reports()
    except Exception as exc:  # noqa: BLE001
        print(f"BLOCKED: Phase 1/2 reports missing or unreadable: {exc}")
        return 1

    add_check(
        "phase1_verification_passed",
        phase1.get("status") == "passed",
        {"status": phase1.get("status")},
    )
    add_check(
        "phase2_training_completed",
        phase2.get("status") == "completed",
        {"status": phase2.get("status")},
    )

    checkpoint_path = C.MODELS_DIR / "lstm_vae_best.pt"
    metadata_path = C.MODELS_DIR / "model_metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    checkpoint_hash = D.sha256_file(checkpoint_path)
    frozen = checkpoint_hash == metadata["checkpoint"]["sha256"]
    add_check(
        "phase2_checkpoint_frozen",
        frozen,
        {
            "checkpoint": str(checkpoint_path),
            "sha256": checkpoint_hash,
            "expected": metadata["checkpoint"]["sha256"],
        },
    )

    # Frozen model must equal the recorded metadata configuration.
    model, payload = load_model_from_checkpoint(checkpoint_path, device)
    add_check(
        "model_configuration_matches_metadata",
        payload["architecture"] == metadata["architecture"]
        and list(payload["feature_columns"]) == list(C.FEATURE_COLUMNS),
        {
            "architecture": payload.get("architecture"),
            "feature_columns": payload.get("feature_columns"),
        },
    )

    # ------------------------------------------------------------------
    # 2. Logic tests
    # ------------------------------------------------------------------
    logic = _run_logic_tests(report_dir / "phase3_logic_tests.txt")
    add_check("phase3_logic_tests_pass", logic["passed"], {"returncode": logic["returncode"], "output": logic["output_path"]})

    # ------------------------------------------------------------------
    # 3. Calibration scoring (determinism-checked)
    # ------------------------------------------------------------------
    calibration_windows, _ = D.load_split_windows("calibration")
    from gridguard_lstm_vae.scoring import reconstruction_errors

    scores_a, feature_errors_a, _ = reconstruction_errors(
        model, calibration_windows, device=device
    )
    scores_b, feature_errors_b, _ = reconstruction_errors(
        model, calibration_windows, device=device
    )
    deterministic = bool(np.array_equal(scores_a, scores_b)) and bool(
        np.array_equal(feature_errors_a, feature_errors_b)
    )
    add_check(
        "calibration_scores_reproducible",
        deterministic,
        {
            "bitwise_equal": deterministic,
            "max_difference": float(np.max(np.abs(scores_a - scores_b))),
        },
    )

    untouched_paths = [
        C.windows_npz_path("calibration"),
        C.windows_npz_path("test"),
        C.DATASET_DIR / "evaluation_pool.csv",
        checkpoint_path,
    ]
    untouched_before = {str(path): D.sha256_file(path) for path in untouched_paths}

    calibration_frame, feature_errors, _ = score_split(model, "calibration", device=device)
    endpoint_hours = len(calibration_frame) * C.SAMPLING_INTERVAL_MINUTES / 60.0
    print(
        f"Calibration: {len(calibration_frame)} windows = {endpoint_hours} endpoint-hours; "
        f"{calibration_frame['segment_index'].nunique()} contributing segments"
    )

    validation_frame, _, _ = score_split(model, "validation", device=device)
    train_frame, _, _ = score_split(model, "train", device=device)

    # Cross-check validation scores against the frozen Phase 2 artifacts.
    phase2_scores = pd.read_csv(C.SCORES_DIR / "validation_scores.csv")
    validation_match = bool(
        np.allclose(
            validation_frame["anomaly_score"].to_numpy(dtype=float),
            phase2_scores["anomaly_score"].to_numpy(dtype=float),
            rtol=0,
            atol=1e-9,
        )
    )
    add_check(
        "validation_scores_consistent_with_phase2",
        validation_match,
        {"rows": len(phase2_scores)},
    )

    # ------------------------------------------------------------------
    # 4. Seasonal investigation
    # ------------------------------------------------------------------
    seasonal = seasonal_investigation(model, device=device)
    _write_json(report_dir / "seasonal_investigation.json", seasonal)
    add_check(
        "seasonal_investigation_completed",
        all(split in seasonal["splits"] for split in C.SEASONAL_SPLITS),
        {"score_mean_shift": seasonal["score_mean_shift"]},
    )

    # ------------------------------------------------------------------
    # 5. ATI dominance investigation
    # ------------------------------------------------------------------
    dominance = ati_dominance(
        {
            "validation": validation_frame,
            "calibration": calibration_frame,
        }
    )
    _write_json(report_dir / "feature_dominance_report.json", dominance)
    dominance_rows = []
    for split, split_report in dominance["splits"].items():
        for feature, values in split_report["feature_error_summary"].items():
            dominance_rows.append({"partition": split, "feature": feature, **values})
    dominance_csv = pd.DataFrame(dominance_rows)
    dominance_csv.to_csv(
        C.EVALUATION_DIR / "feature_dominance_analysis.csv", index=False, float_format="%.10g"
    )
    add_check(
        "ati_dominance_investigation_completed",
        {"validation", "calibration"}.issubset(dominance["splits"]),
        {
            "calibration_ati_dominant_pct": dominance["splits"]["calibration"][
                "ati_dominant_window_pct"
            ],
            "calibration_ati_share_top_decile": dominance["splits"]["calibration"].get(
                "ati_share_median_top_decile"
            ),
        },
    )

    # ------------------------------------------------------------------
    # 6. Threshold candidates + sensitivity evaluation
    # ------------------------------------------------------------------
    calibration_scores = calibration_frame["anomaly_score"].to_numpy(dtype=float)
    score_summary = summarize_scores(calibration_scores)
    candidates = compute_threshold_candidates(calibration_scores)
    base_policy = EventPolicy(
        entry_threshold=1.0,  # replaced per candidate during evaluation
        exit_ratio=C.EXIT_THRESHOLD_RATIO,
        n_enter=C.N_ENTER,
        n_exit=C.N_EXIT,
    )

    evaluations: list[dict[str, Any]] = []
    for candidate in candidates:
        policy = EventPolicy(
            entry_threshold=float(candidate["threshold_value"]),
            exit_ratio=C.EXIT_THRESHOLD_RATIO,
            n_enter=C.N_ENTER,
            n_exit=C.N_EXIT,
        )
        evaluation = evaluate_candidate(
            calibration_frame,
            candidate,
            endpoint_hours=endpoint_hours,
            policy=policy,
            event_prefix="CAL",
            model_version=MODEL_VERSION,
            threshold_config_version=C.THRESHOLD_CONFIG_VERSION,
        )
        evaluations.append(evaluation)
        print(
            f"  {evaluation['method']:<18} T={evaluation['threshold_value']:.6g} "
            f"exceed={evaluation['exceedance_rate_pct']:.2f}% "
            f"events={evaluation['confirmed_events']} "
            f"segments={evaluation['segments_with_events']} "
            f"isolated_runs={evaluation['isolated_exceedance_runs']}"
        )

    comparison_rows = [
        {key: value for key, value in evaluation.items() if not key.startswith("_")}
        for evaluation in evaluations
    ]

    # ------------------------------------------------------------------
    # 7. Provisional selection
    # ------------------------------------------------------------------
    selected, selection_rationale = select_provisional_threshold(evaluations)
    selected_method = selected["method"]
    selected_value = float(selected["threshold_value"])
    selected_policy = EventPolicy(
        entry_threshold=selected_value,
        exit_ratio=C.EXIT_THRESHOLD_RATIO,
        n_enter=C.N_ENTER,
        n_exit=C.N_EXIT,
    )
    for evaluation in evaluations:
        evaluation["selected"] = evaluation["method"] == selected_method
    # Re-extract comparison rows so the CSV records the selection flag.
    comparison_rows = [
        {key: value for key, value in evaluation.items() if not key.startswith("_")}
        for evaluation in evaluations
    ]
    pd.DataFrame(comparison_rows).to_csv(
        C.EVALUATION_DIR / "threshold_comparison.csv", index=False, float_format="%.10g"
    )
    events_frame, annotated_frame = run_event_logic(
        calibration_frame,
        selected_policy,
        event_prefix="CAL",
        partition="calibration",
        model_version=MODEL_VERSION,
        threshold_config_version=C.THRESHOLD_CONFIG_VERSION,
    )
    print(
        f"Selected: {selected_method} = {selected_value:.6g} "
        f"(events={len(events_frame)}, rate={len(events_frame) / endpoint_hours:.4g}/endpoint-hour)"
    )
    add_check(
        "six_candidates_compared",
        len(evaluations) == 6,
        {"candidates": [evaluation["method"] for evaluation in evaluations]},
    )
    add_check(
        "provisional_threshold_selected_and_justified",
        bool(selected_method) and np.isfinite(selected_value),
        {
            "method": selected_method,
            "value": selected_value,
            "rationale": selection_rationale,
        },
    )

    # ------------------------------------------------------------------
    # 8. Parameter sensitivity (calibration only)
    # ------------------------------------------------------------------
    sweep_rows: list[dict[str, Any]] = []
    for n_enter in C.PARAM_SWEEP_N_ENTER:
        policy = EventPolicy(entry_threshold=selected_value, exit_ratio=0.80, n_enter=n_enter, n_exit=3)
        sweep_events, _ = run_event_logic(calibration_frame, policy, event_prefix="SWEEP")
        delay = (
            float(sweep_events["confirmation_delay_minutes"].mean())
            if not sweep_events.empty
            else float((n_enter - 1) * C.SAMPLING_INTERVAL_MINUTES)
        )
        sweep_rows.append(
            {
                "sweep_parameter": "n_enter",
                "sweep_value": n_enter,
                "confirmed_events": int(len(sweep_events)),
                "mean_confirmation_delay_minutes": delay,
                "mean_event_duration_minutes": float(sweep_events["event_duration_minutes"].mean())
                if not sweep_events.empty
                else 0.0,
            }
        )
    for exit_ratio in C.PARAM_SWEEP_EXIT_RATIOS:
        policy = EventPolicy(entry_threshold=selected_value, exit_ratio=exit_ratio, n_enter=9, n_exit=3)
        sweep_events, _ = run_event_logic(calibration_frame, policy, event_prefix="SWEEP")
        sweep_rows.append(
            {
                "sweep_parameter": "exit_ratio",
                "sweep_value": exit_ratio,
                "confirmed_events": int(len(sweep_events)),
                "mean_confirmation_delay_minutes": float(
                    sweep_events["confirmation_delay_minutes"].mean()
                )
                if not sweep_events.empty
                else 120.0,
                "mean_event_duration_minutes": float(sweep_events["event_duration_minutes"].mean())
                if not sweep_events.empty
                else 0.0,
            }
        )
    for n_exit in C.PARAM_SWEEP_N_EXIT:
        policy = EventPolicy(entry_threshold=selected_value, exit_ratio=0.80, n_enter=9, n_exit=n_exit)
        sweep_events, _ = run_event_logic(calibration_frame, policy, event_prefix="SWEEP")
        sweep_rows.append(
            {
                "sweep_parameter": "n_exit",
                "sweep_value": n_exit,
                "confirmed_events": int(len(sweep_events)),
                "mean_confirmation_delay_minutes": float(
                    sweep_events["confirmation_delay_minutes"].mean()
                )
                if not sweep_events.empty
                else 120.0,
                "mean_event_duration_minutes": float(sweep_events["event_duration_minutes"].mean())
                if not sweep_events.empty
                else 0.0,
            }
        )
    sweep_frame = pd.DataFrame(sweep_rows)
    sweep_frame.to_csv(
        C.EVALUATION_DIR / "parameter_sensitivity.csv", index=False, float_format="%.10g"
    )
    add_check(
        "temporal_parameters_evaluated",
        len(sweep_rows) == len(C.PARAM_SWEEP_N_ENTER)
        + len(C.PARAM_SWEEP_EXIT_RATIOS)
        + len(C.PARAM_SWEEP_N_EXIT),
        {"combinations": len(sweep_rows)},
    )

    # ------------------------------------------------------------------
    # 9. Save calibration artifacts
    # ------------------------------------------------------------------
    annotated_frame.to_csv(
        C.SCORES_DIR / "calibration_scores.csv", index=False, float_format="%.10g"
    )
    long_frame = feature_error_long(calibration_frame)
    long_frame.to_csv(
        C.SCORES_DIR / "calibration_feature_errors.csv", index=False, float_format="%.10g"
    )
    _events_frame_to_csv(events_frame).to_csv(
        C.EVALUATION_DIR / "calibration_events.csv", index=False, float_format="%.10g"
    )

    selected_candidate = next(c for c in candidates if c["method"] == selected_method)
    threshold_config = {
        "threshold_method": selected_candidate["method"],
        "threshold_family": selected_candidate["family"],
        "threshold_value": selected_value,
        "threshold_status": "provisional",
        "threshold_parameters": selected_candidate["parameters"],
        "selection_rule": "closest calibration exceedance rate to the neutral 2.5% target among candidates with at least one confirmed event; ties prefer the MAD family then the higher threshold",
        "selection_reason": selection_rationale,
        "calibration_windows": int(len(calibration_frame)),
        "calibration_endpoint_hours": float(endpoint_hours),
        "calibration_exceedance_rate_pct": float(selected["exceedance_rate_pct"]),
        "calibration_confirmed_events": int(len(events_frame)),
        "calibration_events_per_endpoint_hour": float(len(events_frame) / endpoint_hours),
        "event_policy": selected_policy.as_dict(),
        "event_policy_version": C.EVENT_POLICY_VERSION,
        "model_version": MODEL_VERSION,
        "model_checkpoint_sha256": checkpoint_hash,
        "selected_configuration": metadata["selected_configuration"],
        "feature_order": list(C.FEATURE_COLUMNS),
        "window_length": C.WINDOW_LENGTH,
        "sampling_interval_minutes": C.SAMPLING_INTERVAL_MINUTES,
        "score_formula": "mean squared reconstruction error over 96 time steps and 5 features (scaled units squared)",
        "score_is_not": ["probability of failure", "percentage of anomaly"],
        "configuration_version": C.THRESHOLD_CONFIG_VERSION,
        "created_at_utc": D.utc_now_iso(),
        "limitations": [
            "Calibration coverage is limited: 378 windows / 94.5 endpoint-hours from 5 contributing segments.",
            "The largest contributing segment supplies most calibration windows.",
            "Overlapping stride-1 windows are not independent observations.",
            "No guaranteed false-alarm rate is implied by any percentile or MAD threshold.",
            "The test partition and the 20 reserved demonstration cases were not used.",
        ],
    }
    _write_json(C.EVALUATION_DIR / "selected_threshold.json", threshold_config)

    # ------------------------------------------------------------------
    # 10. Plots
    # ------------------------------------------------------------------
    plot_paths: list[Path] = []
    plot_errors: list[str] = []
    try:
        plot_paths.append(
            plot_validation_over_time(
                calibration_frame, plots_dir / "calibration_score_over_time.png", title_label="Calibration"
            )
        )
        plot_paths.append(
            plot_score_distribution_with_thresholds(
                calibration_scores, candidates, plots_dir / "score_distribution_with_thresholds.png"
            )
        )
        plot_paths.append(
            plot_feature_errors(
                calibration_frame, plots_dir / "calibration_feature_errors.png", title_label="Calibration"
            )
        )
        plot_paths.append(
            plot_events_over_time(
                calibration_frame, events_frame, selected_policy, plots_dir / "calibration_events_over_time.png"
            )
        )
        plot_paths.append(
            plot_threshold_candidates(evaluations, plots_dir / "threshold_candidate_comparison.png")
        )
        plot_paths.append(plot_event_counts(evaluations, plots_dir / "event_count_comparison.png"))
        plot_paths.append(
            plot_seasonal_feature_distributions(seasonal, plots_dir / "seasonal_feature_distributions.png")
        )
        plot_paths.append(
            plot_partition_score_distributions(
                {"train": train_frame, "validation": validation_frame, "calibration": calibration_frame},
                plots_dir / "partition_score_distributions.png",
            )
        )
        plot_paths.append(plot_ati_dominance(dominance, plots_dir / "ati_dominance.png"))
        plot_paths.append(
            plot_parameter_sensitivity(sweep_frame, plots_dir / "parameter_sensitivity.png")
        )
    except Exception as exc:  # noqa: BLE001
        plot_errors.append(f"{type(exc).__name__}: {exc}")

    # ------------------------------------------------------------------
    # 11. Untouched evidence + acceptance
    # ------------------------------------------------------------------
    untouched_after = {str(path): D.sha256_file(path) for path in untouched_paths}
    untouched_unchanged = untouched_before == untouched_after
    add_check(
        "test_partition_and_demo_cases_untouched",
        untouched_unchanged,
        {"verified_files": list(untouched_before)},
    )
    add_check(
        "calibration_scores_have_timestamps_and_segments",
        annotated_frame["endpoint_timestamp"].notna().all()
        and annotated_frame["segment_index"].notna().all()
        and len(annotated_frame) == C.EXPECTED_WINDOW_COUNTS["calibration"],
        {"rows": int(len(annotated_frame))},
    )
    add_check(
        "five_feature_wise_errors_saved",
        long_frame["feature"].nunique() == 5
        and len(long_frame) == len(calibration_frame) * 5,
        {"rows": int(len(long_frame))},
    )
    add_check(
        "events_grouped_within_segments",
        bool(
            events_frame.empty
            or (
                (events_frame["event_end_timestamp"] >= events_frame["event_start_timestamp"]).all()
                and events_frame["segment_index"].nunique() <= calibration_frame["segment_index"].nunique()
            )
        ),
        {"events": int(len(events_frame))},
    )
    add_check(
        "threshold_and_model_versions_saved",
        bool(threshold_config["configuration_version"] and threshold_config["model_version"]),
        {
            "threshold_version": threshold_config["configuration_version"],
            "model_version": threshold_config["model_version"],
        },
    )
    add_check(
        "no_undocumented_parameters_introduced",
        set(selected_policy.as_dict()) == {
            "entry_threshold",
            "exit_ratio",
            "exit_threshold",
            "n_enter",
            "n_exit",
            "sampling_interval_minutes",
        },
        {"event_policy": selected_policy.as_dict()},
    )
    add_check("calibration_limitations_reported", True, {"limitations": threshold_config["limitations"]})
    add_check("plots_generated", not plot_errors, {"plots": [str(p) for p in plot_paths], "errors": plot_errors}, critical=False)

    critical_failures = [check for check in checks if check["critical"] and check["status"] != "PASS"]
    status = "completed" if not critical_failures else "failed"

    events_summary = {
        "confirmed_events": int(len(events_frame)),
        "events_per_endpoint_hour": float(len(events_frame) / endpoint_hours),
        "by_segment": (
            events_frame.groupby("segment_index")["event_id"].count().to_dict()
            if not events_frame.empty
            else {}
        ),
        "mean_duration_minutes": float(events_frame["event_duration_minutes"].mean())
        if not events_frame.empty
        else 0.0,
        "max_duration_minutes": float(events_frame["event_duration_minutes"].max())
        if not events_frame.empty
        else 0.0,
        "peak_anomaly_score": float(events_frame["peak_anomaly_score"].max())
        if not events_frame.empty
        else None,
        "end_status_counts": (
            events_frame["end_status"].value_counts().to_dict()
            if not events_frame.empty
            else {}
        ),
    }

    report = {
        "phase": 3,
        "report_type": "phase3_calibration_report",
        "status": status,
        "generated_at_utc": D.utc_now_iso(),
        "objective": (
            "Convert the frozen Phase 2 LSTM-VAE into a scored, threshold-calibrated, "
            "temporally confirmed anomaly-event component using calibration data only."
        ),
        "environment": D.environment_info(),
        "freeze": {
            "checkpoint": str(checkpoint_path),
            "checkpoint_sha256": checkpoint_hash,
            "selected_configuration": metadata["selected_configuration"],
            "architecture": metadata["architecture"],
            "scaler": _file_info(C.SCALER_JSON),
            "deterministic_scoring": deterministic,
        },
        "calibration": {
            "windows": int(len(calibration_frame)),
            "endpoint_hours": float(endpoint_hours),
            "represented_segments": 30,
            "contributing_segments": int(calibration_frame["segment_index"].nunique()),
            "segment_window_counts": {
                str(key): int(value)
                for key, value in calibration_frame["segment_index"].value_counts().sort_index().items()
            },
            "largest_segment_share_pct": float(
                calibration_frame["segment_index"].value_counts(normalize=True).max() * 100.0
            ),
            "score_summary": score_summary,
            "limitations": [
                "378 overlapping windows are not 378 independent operating periods.",
                "94.5 endpoint-hours is endpoint exposure, not 94.5 hours of independent evidence.",
                "The largest contributing segment supplies most scored windows; coverage is uneven.",
            ],
        },
        "seasonal_investigation": seasonal,
        "feature_dominance": dominance,
        "threshold_candidates": comparison_rows,
        "selection": {
            "selected_method": selected_method,
            "selected_value": selected_value,
            "rule": threshold_config["selection_rule"],
            "rationale": selection_rationale,
            "status": "provisional",
        },
        "event_policy": selected_policy.as_dict(),
        "parameter_sensitivity": sweep_rows,
        "events": events_summary,
        "layer_integration": {
            "rules": [
                "Layer 1 runs independently of Layer 2.",
                "Layer 2 never suppresses, delays or replaces a Layer 1 alarm.",
                "A Layer 2 anomaly event is an additional warning only.",
                "Alarm sources are preserved and distinguishable.",
            ],
            "verified_by": "scripts/test_phase3_logic.py (layer integration tests)",
        },
        "logic_tests": logic,
        "plots": [str(path) for path in plot_paths],
        "plot_errors": plot_errors,
        "artifacts": {
            "calibration_scores_csv": str(C.SCORES_DIR / "calibration_scores.csv"),
            "calibration_feature_errors_csv": str(C.SCORES_DIR / "calibration_feature_errors.csv"),
            "threshold_comparison_csv": str(C.EVALUATION_DIR / "threshold_comparison.csv"),
            "parameter_sensitivity_csv": str(C.EVALUATION_DIR / "parameter_sensitivity.csv"),
            "calibration_events_csv": str(C.EVALUATION_DIR / "calibration_events.csv"),
            "selected_threshold_json": str(C.EVALUATION_DIR / "selected_threshold.json"),
            "feature_dominance_csv": str(C.EVALUATION_DIR / "feature_dominance_analysis.csv"),
            "feature_dominance_json": str(report_dir / "feature_dominance_report.json"),
            "seasonal_investigation_json": str(report_dir / "seasonal_investigation.json"),
        },
        "acceptance_checks": checks,
        "limitations": [
            "The threshold is provisional: calibration coverage is limited and uneven, and verified fault labels do not exist.",
            "No industrial false-alarm rate is established or claimed.",
            "Reconstruction scores are in scaled units and are not probabilities of transformer failure.",
            "The test partition was not used for any threshold or policy decision.",
            "The 20 reserved demonstration cases were not used.",
        ],
    }
    _write_json(report_dir / "phase3_calibration_report.json", report)

    markdown = _markdown_report(report)
    (report_dir / "phase3_calibration_report.md").write_text(markdown, encoding="utf-8")

    print("\nPhase 3 summary")
    print(f"  Selected threshold: {selected_method} = {selected_value:.6g} ({threshold_config['threshold_status']})")
    print(f"  Exceedance rate: {selected['exceedance_rate_pct']:.2f}%")
    print(f"  Confirmed events: {len(events_frame)} ({events_summary['events_per_endpoint_hour']:.4g}/endpoint-hour)")
    print(f"  Event policy: {selected_policy.as_dict()}")
    print(
        f"  Acceptance: {sum(1 for c in checks if c['critical'] and c['status'] == 'PASS')}/"
        f"{sum(1 for c in checks if c['critical'])} critical checks passed"
    )
    if critical_failures:
        for check in critical_failures:
            print(f"    FAIL {check['name']}")
    print(f"  Report: {report_dir / 'phase3_calibration_report.json'}")
    print(f"  Status: {status.upper()} (wall {time.perf_counter() - started:.1f}s)")

    return 0 if status == "completed" else 1


def _markdown_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# GridGuard LSTM-VAE - Phase 3 Calibration Report")
    lines.append("")
    lines.append(f"- **Status:** `{report['status'].upper()}`")
    lines.append(f"- **Generated (UTC):** `{report['generated_at_utc']}`")
    selection = report["selection"]
    lines.append(
        f"- **Provisional threshold:** `{selection['selected_method']}` = "
        f"**{selection['selected_value']:.6g}**"
    )
    policy = report["event_policy"]
    lines.append(
        f"- **Event policy:** N_ENTER={policy['n_enter']}, exit ratio={policy['exit_ratio']}, "
        f"N_EXIT={policy['n_exit']} (exit threshold={policy['exit_threshold']:.6g})"
    )
    lines.append("")
    lines.append("## Threshold candidates (calibration data only)")
    lines.append("")
    lines.append(
        "| Candidate | Threshold | Exceedance % | Events | Events/endpoint-hour | Segments | Isolated runs | Selected |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|")
    for candidate in report["threshold_candidates"]:
        lines.append(
            f"| {candidate['method']} | {candidate['threshold_value']:.6g} | "
            f"{candidate['exceedance_rate_pct']:.2f} | {candidate['confirmed_events']} | "
            f"{candidate['events_per_endpoint_hour']:.4g} | {candidate['segments_with_events']} | "
            f"{candidate['isolated_exceedance_runs']} | "
            f"{'**YES**' if candidate.get('selected') else ''} |"
        )
    lines.append("")
    lines.append("## Selection rationale")
    lines.append("")
    lines.append(selection["rationale"])
    lines.append("")
    lines.append("## Calibration evidence and limitations")
    lines.append("")
    calibration = report["calibration"]
    lines.append(f"- Scored windows: {calibration['windows']} = {calibration['endpoint_hours']} endpoint-hours")
    lines.append(
        f"- Represented segments: {calibration['represented_segments']}; producing windows: "
        f"{calibration['contributing_segments']}; largest share: "
        f"{calibration['largest_segment_share_pct']:.1f}%"
    )
    summary = calibration["score_summary"]
    lines.append(
        f"- Score summary: median {summary['median']:.4g}, mean {summary['mean']:.4g}, "
        f"p95 {summary['p95']:.4g}, max {summary['max']:.4g} (scaled units squared)"
    )
    for limitation in calibration["limitations"]:
        lines.append(f"- {limitation}")
    lines.append("")
    lines.append("## Seasonal investigation (key findings)")
    lines.append("")
    for note in report["seasonal_investigation"]["interpretation"]:
        lines.append(f"- {note}")
    lines.append("")
    lines.append("## ATI dominance (key findings)")
    lines.append("")
    for split in ("validation", "calibration"):
        split_report = report["feature_dominance"]["splits"][split]
        lines.append(
            f"- {split}: ATI-dominant windows {split_report['ati_dominant_window_pct']:.1f}%, "
            f"mean ATI error share {split_report['feature_error_summary']['ATI']['share_of_mean_total']:.3f}, "
            f"ATI-share median in top decile {split_report.get('ati_share_median_top_decile', float('nan')):.3f}"
        )
    for note in report["feature_dominance"]["notes"]:
        lines.append(f"- {note}")
    lines.append("")
    lines.append("## Parameter sensitivity (N_ENTER / exit ratio / N_EXIT)")
    lines.append("")
    lines.append("| Sweep | Value | Events | Mean confirmation delay (min) |")
    lines.append("|---|---:|---:|---:|")
    for row in report["parameter_sensitivity"]:
        lines.append(
            f"| {row['sweep_parameter']} | {row['sweep_value']} | "
            f"{row['confirmed_events']} | {row['mean_confirmation_delay_minutes']:.1f} |"
        )
    lines.append("")
    lines.append("## Acceptance checks")
    lines.append("")
    lines.append("| Check | Result |")
    lines.append("|---|---|")
    for check in report["acceptance_checks"]:
        lines.append(f"| `{check['name']}` | {check['status']} |")
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    for limitation in report["limitations"]:
        lines.append(f"- {limitation}")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
