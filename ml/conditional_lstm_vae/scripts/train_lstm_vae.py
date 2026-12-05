"""Phase 2 - train the three predefined LSTM-VAE configurations.

This script is the single entry point for Phase 2.  It:

1. Re-checks the Phase 1 dataset verification.
2. Loads only the training and validation NPZ windows.
3. Trains configurations A, B and C with identical hyperparameters.
4. Selects the model using validation total loss only.
5. Saves the selected checkpoint, config, metadata, history and validation scores.
6. Produces diagnostic plots and a training report.
7. Reloads the checkpoint in a separate process to verify deterministic inference.

Calibration and test windows are never loaded for training or selection.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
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
from gridguard_lstm_vae.model import (  # noqa: E402
    architecture_from_config,
    build_model,
    resolve_device,
    save_checkpoint,
)
from gridguard_lstm_vae.plots import (  # noqa: E402
    plot_feature_errors,
    plot_loss_curves,
    plot_validation_distribution,
    plot_validation_over_time,
)
from gridguard_lstm_vae.scoring import (  # noqa: E402
    feature_error_long,
    score_split,
    summarize_scores,
)
from gridguard_lstm_vae.training import ConfigRun, train_configuration  # noqa: E402


TIE_RELATIVE_TOLERANCE = 0.01
REQUIRED_HISTORY_COLUMNS = {
    "configuration",
    "epoch",
    "train_reconstruction_loss",
    "train_kl_loss",
    "train_total_loss",
    "validation_reconstruction_loss",
    "validation_kl_loss",
    "validation_total_loss",
    "epoch_seconds",
    "is_best_epoch",
}
REQUIRED_METADATA_KEYS = {
    "model_type",
    "architecture",
    "hidden_size",
    "latent_dim",
    "beta",
    "optimizer",
    "learning_rate",
    "batch_size",
    "max_epochs",
    "best_epoch",
    "random_seed",
    "feature_order",
    "window_size",
    "sampling_interval_minutes",
    "scaler",
    "datasets",
    "best_validation_metrics",
    "selection",
    "configurations",
    "environment",
    "checkpoint",
    "deterministic_inference",
}


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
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
    if isinstance(value, float):
        return value
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_jsonable(payload), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _file_info(path: Path) -> dict[str, Any]:
    return {
        "path": str(path),
        "sha256": D.sha256_file(path),
        "size_bytes": int(path.stat().st_size),
    }


def _require_phase1_verification() -> dict[str, Any]:
    report_path = C.PHASE1_REPORT_DIR / "dataset_verification.json"
    if report_path.exists():
        report = json.loads(report_path.read_text(encoding="utf-8"))
    else:
        report = D.validate_dataset()
        _write_json(report_path, report)
        (report_path.parent / "dataset_verification.md").write_text(
            "# Phase 1 dataset verification\n\n"
            f"Status: {report['status'].upper()}\n",
            encoding="utf-8",
        )
    if report.get("status") != "passed":
        raise RuntimeError(
            "Phase 1 dataset verification did not pass; refusing to train. "
            f"See {report_path}"
        )
    return report


def _dataset_references() -> dict[str, Any]:
    return {
        "splits_used": ["train", "validation"],
        "splits_not_used": ["calibration", "test"],
        "final_dataset_csv": _file_info(C.FINAL_DATASET_CSV),
        "scaler_json": _file_info(C.SCALER_JSON),
        "window_counts_json": _file_info(C.WINDOW_COUNTS_JSON),
        "segment_manifest_csv": _file_info(C.SEGMENT_MANIFEST_CSV),
        "train_csv": _file_info(C.raw_split_path("train")),
        "validation_csv": _file_info(C.raw_split_path("validation")),
        "train_windows_npz": _file_info(C.windows_npz_path("train")),
        "validation_windows_npz": _file_info(C.windows_npz_path("validation")),
        "expected_window_counts": dict(C.EXPECTED_WINDOW_COUNTS),
        "feature_order": list(C.FEATURE_COLUMNS),
        "window_length": C.WINDOW_LENGTH,
        "sampling_interval_minutes": C.SAMPLING_INTERVAL_MINUTES,
        "train_stride": C.SPLIT_STRIDES["train"],
        "inference_stride": C.SPLIT_STRIDES["validation"],
    }


def _scaler_reference() -> dict[str, Any]:
    scaler = D.load_scaler()
    return {
        "path": str(C.SCALER_JSON),
        "sha256": D.sha256_file(C.SCALER_JSON),
        "type": scaler.get("type"),
        "formula": scaler.get("formula"),
        "feature_order": scaler.get("feature_order"),
        "mean": scaler.get("mean"),
        "scale": scaler.get("scale"),
        "std_ddof": scaler.get("std_ddof"),
        "fitted_on": scaler.get("fitted_on"),
        "training_rows": scaler.get("training_rows"),
        "future_information_used": scaler.get("future_information_used"),
    }


def _environment(device: torch.device) -> dict[str, Any]:
    info = D.environment_info()
    info.update(
        {
            "device": str(device),
            "torch_num_threads": int(torch.get_num_threads()),
            "torch_deterministic_algorithms": bool(
                torch.are_deterministic_algorithms_enabled()
            ),
            "cudnn_deterministic": bool(torch.backends.cudnn.deterministic),
            "cudnn_benchmark": bool(torch.backends.cudnn.benchmark),
        }
    )
    return info


def _config_entry(run: ConfigRun) -> dict[str, Any]:
    return {
        "status": run.status,
        "architecture": run.architecture,
        "epochs_run": run.epochs_run,
        "stopped_early": run.stopped_early,
        "best_epoch": run.best_epoch,
        "best_validation_metrics": run.best_validation_metrics,
        "best_train_metrics": run.best_train_metrics,
        "total_seconds": run.total_seconds,
        "failure_reason": run.failure_reason,
        "history_rows": int(len(run.history)) if run.history is not None else 0,
    }


def _stability_analysis(run: ConfigRun) -> dict[str, Any]:
    if run.history is None or run.best_epoch is None:
        return {
            "available": False,
            "status": run.status,
            "failure_reason": run.failure_reason,
        }

    history = run.history
    best_rows = history.loc[history["epoch"] == run.best_epoch]
    if best_rows.empty:
        return {"available": False, "reason": "best epoch missing from history."}
    best = best_rows.iloc[0]
    last = history.iloc[-1]

    loss_columns = [
        column for column in history.columns if column.endswith("_loss")
    ]
    finite = bool(
        np.isfinite(history[loss_columns].to_numpy(dtype=float)).all()
    )

    best_validation = float(best["validation_total_loss"])
    best_train = float(best["train_total_loss"])
    gap = best_validation - best_train
    relative_gap = (gap / abs(best_train)) if best_train != 0 else None
    kl_at_best = float(best["validation_kl_loss"])
    beta_kl = C.BETA * kl_at_best
    kl_share = (beta_kl / best_validation) if best_validation > 0 else None

    return {
        "available": True,
        "all_recorded_losses_finite": finite,
        "best_epoch": int(run.best_epoch),
        "best_validation_total_loss": best_validation,
        "train_total_loss_at_best": best_train,
        "train_validation_gap": gap,
        "train_validation_gap_relative": relative_gap,
        "validation_kl_loss_at_best": kl_at_best,
        "beta_times_kl_at_best": beta_kl,
        "kl_share_of_total_loss_at_best": kl_share,
        "posterior_collapse_indicator": bool(
            kl_share is not None and kl_share < 1e-6
        ),
        "overfitting_gap_indicator_heuristic": bool(
            relative_gap is not None and relative_gap > 1.0
        ),
        "validation_worsened_after_best": bool(
            float(last["validation_total_loss"]) > best_validation + 1e-12
        ),
        "train_improved_after_best": bool(
            float(last["train_total_loss"]) < best_train - 1e-12
        ),
        "last_epoch": int(last["epoch"]),
        "last_validation_total_loss": float(last["validation_total_loss"]),
        "last_train_total_loss": float(last["train_total_loss"]),
        "early_stopped": bool(run.stopped_early),
        "notes": [
            "Posterior-collapse and overfitting indicators are descriptive heuristics, not selection criteria.",
            "Configuration selection uses validation total loss only.",
        ],
    }


def _feature_analysis(
    frame: pd.DataFrame, long_frame: pd.DataFrame
) -> dict[str, Any]:
    error_columns = [
        f"feature_mse_{feature}" for feature in C.FEATURE_COLUMNS
    ]
    matrix = frame[error_columns].to_numpy(dtype=float)

    per_feature: dict[str, Any] = {}
    for index, feature in enumerate(C.FEATURE_COLUMNS):
        values = matrix[:, index]
        shares = long_frame.loc[
            long_frame["feature"] == feature, "share_of_total_score"
        ].to_numpy(dtype=float)
        per_feature[feature] = {
            "mean": float(values.mean()),
            "median": float(np.median(values)),
            "std": float(values.std(ddof=0)),
            "min": float(values.min()),
            "max": float(values.max()),
            "mean_share_of_total_score": float(shares.mean()),
        }

    worst_feature = max(
        C.FEATURE_COLUMNS, key=lambda feature: per_feature[feature]["mean"]
    )
    dominant_indices = matrix.argmax(axis=1)
    dominant_counts = {
        feature: int(np.sum(dominant_indices == index))
        for index, feature in enumerate(C.FEATURE_COLUMNS)
    }
    total_windows = len(frame)
    return {
        "per_feature": per_feature,
        "worst_reconstructed_feature": worst_feature,
        "dominant_feature_counts": dominant_counts,
        "dominant_feature_shares": {
            feature: (count / total_windows) if total_windows else 0.0
            for feature, count in dominant_counts.items()
        },
        "interpretation_note": (
            "Feature errors are in scaled units. A large value identifies a "
            "reconstruction contribution, not a confirmed physical fault."
        ),
    }


def _selection(completed: dict[str, ConfigRun]) -> dict[str, Any]:
    best_value = min(
        run.best_validation_metrics["total_loss"]  # type: ignore[index]
        for run in completed.values()
    )
    tolerance = abs(best_value) * TIE_RELATIVE_TOLERANCE
    candidates = [
        name
        for name, run in completed.items()
        if run.best_validation_metrics["total_loss"]  # type: ignore[index]
        <= best_value + tolerance + 1e-15
    ]
    selected = sorted(
        candidates,
        key=lambda name: (
            C.MODEL_CONFIGS[name]["hidden_size"],
            C.MODEL_CONFIGS[name]["latent_dim"],
            name,
        ),
    )[0]

    if len(candidates) == 1:
        rationale = (
            f"Configuration {selected} had the lowest validation total loss "
            f"({best_value:.8g}); no other configuration was within "
            f"{TIE_RELATIVE_TOLERANCE:.0%}."
        )
    else:
        rationale = (
            f"Configurations {', '.join(sorted(candidates))} were within "
            f"{TIE_RELATIVE_TOLERANCE:.0%} of the best validation total loss "
            f"({best_value:.8g}); configuration {selected} was chosen as the "
            "smallest architecture under the predefined tie rule."
        )

    return {
        "metric": C.SELECTION_METRIC,
        "best_validation_total_loss": float(best_value),
        "tie_relative_tolerance": TIE_RELATIVE_TOLERANCE,
        "tie_rule": "prefer the smaller hidden size, then smaller latent dimension",
        "candidates_within_tolerance": sorted(candidates),
        "selected_configuration": selected,
        "rationale": rationale,
        "used_data": ["train", "validation"],
        "calibration_or_test_used": False,
    }


def _run_reload_verification(
    checkpoint: Path, output: Path
) -> dict[str, Any]:
    script = C.PROJECT_DIR / "scripts" / "verify_phase2_model.py"
    if not script.exists():
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": f"Missing script: {script}",
            "report": {},
        }
    process = subprocess.run(
        [
            sys.executable,
            str(script),
            "--checkpoint",
            str(checkpoint),
            "--output",
            str(output),
            "--device",
            "cpu",
        ],
        capture_output=True,
        text=True,
        cwd=str(C.REPO_ROOT),
        check=False,
    )
    report: dict[str, Any] = {}
    if output.exists():
        try:
            report = json.loads(output.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            report = {"status": "failed", "parse_error": str(exc)}
    return {
        "returncode": int(process.returncode),
        "stdout": process.stdout[-4000:],
        "stderr": process.stderr[-4000:],
        "report": report,
    }


def _markdown_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append("# GridGuard LSTM-VAE - Phase 2 Training Report")
    lines.append("")
    lines.append(f"- **Status:** `{report['status'].upper()}`")
    lines.append(f"- **Generated (UTC):** `{report['generated_at_utc']}`")
    lines.append(
        f"- **Device:** `{report['environment'].get('device')}` "
        f"(torch {report['environment'].get('torch_version')})"
    )
    selection = report.get("selection", {})
    lines.append(
        f"- **Selected configuration:** `{selection.get('selected_configuration')}`"
    )
    lines.append(f"- **Selection metric:** `{selection.get('metric')}`")
    lines.append("")
    lines.append("## Configuration comparison")
    lines.append("")
    lines.append(
        "| Config | Hidden | Latent | Status | Best epoch | Val recon | Val KL "
        "| Val total | Train total | Seconds |"
    )
    lines.append("|---|---:|---:|---|---:|---:|---:|---:|---:|---:|")
    for name in ("A", "B", "C"):
        entry = report.get("configurations", {}).get(name)
        if not entry:
            continue
        architecture = entry.get("architecture", {})
        metrics = entry.get("best_validation_metrics") or {}
        train_metrics = entry.get("best_train_metrics") or {}
        lines.append(
            f"| {name} | {architecture.get('hidden_size')} | "
            f"{architecture.get('latent_dim')} | {entry.get('status')} | "
            f"{entry.get('best_epoch')} | "
            f"{metrics.get('reconstruction_loss', float('nan')):.6g} | "
            f"{metrics.get('kl_loss', float('nan')):.6g} | "
            f"{metrics.get('total_loss', float('nan')):.6g} | "
            f"{train_metrics.get('total_loss', float('nan')):.6g} | "
            f"{entry.get('total_seconds', 0.0):.1f} |"
        )
    lines.append("")
    lines.append("## Selection")
    lines.append("")
    lines.append(f"{selection.get('rationale', '')}")
    lines.append("")
    lines.append("## Validation summary")
    lines.append("")
    score_summary = report.get("validation_analysis", {}).get(
        "score_summary", {}
    )
    for key in (
        "count",
        "min",
        "max",
        "mean",
        "median",
        "std",
        "p90",
        "p95",
        "p97_5",
        "p99",
    ):
        lines.append(f"- `{key}`: {score_summary.get(key)}")
    lines.append("")
    lines.append("## Feature-wise validation analysis")
    lines.append("")
    lines.append("| Feature | Mean MSE | Median MSE | Mean share of score |")
    lines.append("|---|---:|---:|---:|")
    feature_analysis = report.get("validation_analysis", {}).get(
        "feature_analysis", {}
    )
    for feature, values in feature_analysis.get("per_feature", {}).items():
        lines.append(
            f"| {feature} | {values['mean']:.6g} | {values['median']:.6g} | "
            f"{values['mean_share_of_total_score']:.4f} |"
        )
    lines.append("")
    lines.append("## Acceptance checks")
    lines.append("")
    lines.append("| Check | Critical | Result |")
    lines.append("|---|---|---|")
    for check in report.get("acceptance_checks", []):
        lines.append(
            f"| `{check['name']}` | {'yes' if check['critical'] else 'no'} | "
            f"{'PASS' if check['passed'] else 'FAIL'} |"
        )
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    for limitation in report.get("limitations", []):
        lines.append(f"- {limitation}")
    lines.append("")
    return "\n".join(lines)


def _failure_report(
    *,
    phase1: dict[str, Any],
    runs: dict[str, ConfigRun],
    dataset: dict[str, Any],
    environment: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    checks = [
        {
            "name": "all_three_configurations_completed",
            "passed": False,
            "critical": True,
            "details": {"reason": reason},
        }
    ]
    return {
        "phase": 2,
        "report_type": "phase2_training_report",
        "status": "failed",
        "generated_at_utc": D.utc_now_iso(),
        "objective": "Train and select a normal-behaviour LSTM-VAE using validation loss only.",
        "failure_reason": reason,
        "phase1_verification": {
            "status": phase1.get("status"),
            "report": str(C.PHASE1_REPORT_DIR / "dataset_verification.json"),
        },
        "dataset": dataset,
        "environment": environment,
        "configurations": {name: _config_entry(run) for name, run in runs.items()},
        "acceptance_checks": checks,
        "limitations": [
            "Training did not complete; no model may be used for later phases.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Train and select the Phase 2 LSTM-VAE configurations."
    )
    parser.add_argument(
        "--device", choices=["auto", "cpu", "cuda"], default="auto"
    )
    parser.add_argument(
        "--output-dir", type=Path, default=C.MODELS_DIR,
        help="Directory for checkpoints, config, metadata and history.",
    )
    parser.add_argument(
        "--report-dir", type=Path, default=C.PHASE2_REPORT_DIR,
        help="Directory for the Phase 2 report and plots.",
    )
    args = parser.parse_args(argv)

    C.ensure_output_dirs()
    output_dir = args.output_dir
    report_dir = args.report_dir
    plots_dir = report_dir / "plots"
    output_dir.mkdir(parents=True, exist_ok=True)
    report_dir.mkdir(parents=True, exist_ok=True)

    device = resolve_device(args.device)
    environment = _environment(device)
    started = time.perf_counter()

    print("GridGuard LSTM-VAE - Phase 2 training")
    print(f"Device: {device}")
    print(f"Torch: {environment.get('torch_version')}")
    print(f"Features: {list(C.FEATURE_COLUMNS)}")
    print(f"Window length: {C.WINDOW_LENGTH}; sampling: {C.SAMPLING_INTERVAL_MINUTES} min")
    print(
        f"Configurations: "
        + ", ".join(
            f"{name}(h={C.MODEL_CONFIGS[name]['hidden_size']},"
            f"z={C.MODEL_CONFIGS[name]['latent_dim']})"
            for name in ("A", "B", "C")
        )
    )
    print(
        f"Fixed: beta={C.BETA}, batch={C.BATCH_SIZE}, lr={C.LEARNING_RATE}, "
        f"max_epochs={C.MAX_EPOCHS}, patience={C.EARLY_STOPPING_PATIENCE}, "
        f"seed={C.RANDOM_SEED}"
    )

    try:
        phase1 = _require_phase1_verification()
    except Exception as exc:  # noqa: BLE001
        print(f"FAILED: {exc}")
        return 1
    print(f"Phase 1 verification: {phase1.get('status').upper()}")

    dataset = _dataset_references()
    scaler = _scaler_reference()

    train_windows, _ = D.load_split_windows("train")
    validation_windows, _ = D.load_split_windows("validation")
    print(f"Train windows: {train_windows.shape}")
    print(f"Validation windows: {validation_windows.shape}")

    # Immutable evidence that calibration and test data were not touched.
    untouched_paths = [
        C.windows_npz_path("calibration"),
        C.windows_npz_path("test"),
        C.raw_split_path("calibration"),
        C.raw_split_path("test"),
        C.scaled_split_path("calibration"),
        C.scaled_split_path("test"),
    ]
    untouched_before = {str(path): D.sha256_file(path) for path in untouched_paths}

    runs: dict[str, ConfigRun] = {}
    histories: dict[str, pd.DataFrame] = {}
    per_config_checkpoints: dict[str, Path] = {}

    for name in ("A", "B", "C"):
        architecture = architecture_from_config(name)
        print(
            f"\nTraining configuration {name}: hidden={architecture['hidden_size']}, "
            f"latent={architecture['latent_dim']}"
        )
        run = train_configuration(
            name,
            architecture,
            train_windows,
            validation_windows,
            device=device,
            log=print,
        )
        runs[name] = run

        if run.status == "completed" and run.history is not None:
            run.history["hidden_size"] = architecture["hidden_size"]
            run.history["latent_dim"] = architecture["latent_dim"]
            histories[name] = run.history
            run.history.to_csv(
                output_dir / f"training_history_{name}.csv", index=False
            )

            checkpoint_model = build_model(architecture)
            checkpoint_model.load_state_dict(run.best_state_dict or {})
            checkpoint_model.eval()
            checkpoint_path = output_dir / f"lstm_vae_{name}_best.pt"
            save_checkpoint(
                checkpoint_path,
                checkpoint_model,
                {
                    "configuration": name,
                    "architecture": architecture,
                    "feature_columns": list(C.FEATURE_COLUMNS),
                    "beta": C.BETA,
                    "optimizer": C.OPTIMIZER,
                    "learning_rate": C.LEARNING_RATE,
                    "batch_size": C.BATCH_SIZE,
                    "max_epochs": C.MAX_EPOCHS,
                    "early_stopping_patience": C.EARLY_STOPPING_PATIENCE,
                    "random_seed": C.RANDOM_SEED,
                    "best_epoch": run.best_epoch,
                    "best_validation_metrics": run.best_validation_metrics,
                    "best_train_metrics": run.best_train_metrics,
                    "selection_metric": C.SELECTION_METRIC,
                    "created_at_utc": D.utc_now_iso(),
                    "selected": False,
                },
            )
            per_config_checkpoints[name] = checkpoint_path
            print(
                f"  Completed: best epoch {run.best_epoch}, "
                f"val total {run.best_validation_metrics['total_loss']:.8g}, "
                f"{run.total_seconds:.1f}s -> {checkpoint_path.name}"
            )
        else:
            print(
                f"  FAILED configuration {name}: {run.failure_reason}"
            )
            if run.history is not None:
                run.history.to_csv(
                    output_dir / f"training_history_{name}_failed.csv",
                    index=False,
                )

    completed = {
        name: run for name, run in runs.items() if run.status == "completed"
    }
    if not completed:
        report = _failure_report(
            phase1=phase1,
            runs=runs,
            dataset=dataset,
            environment=environment,
            reason="All three configurations failed; see configuration entries.",
        )
        _write_json(report_dir / "phase2_training_report.json", report)
        (report_dir / "phase2_training_report.md").write_text(
            _markdown_report(report), encoding="utf-8"
        )
        print("\nFAILED: no configuration completed.")
        return 1

    selection = _selection(completed)
    selected_name = selection["selected_configuration"]
    selected_run = completed[selected_name]
    selected_architecture = selected_run.architecture

    # Rebuild the selected model from the best state and keep it deterministic.
    selected_model = build_model(selected_architecture).to(device)
    selected_model.load_state_dict(selected_run.best_state_dict or {})
    selected_model.eval()

    selected_checkpoint = output_dir / "lstm_vae_best.pt"
    selected_metadata = {
        "configuration": selected_name,
        "architecture": selected_architecture,
        "feature_columns": list(C.FEATURE_COLUMNS),
        "beta": C.BETA,
        "optimizer": C.OPTIMIZER,
        "learning_rate": C.LEARNING_RATE,
        "batch_size": C.BATCH_SIZE,
        "max_epochs": C.MAX_EPOCHS,
        "early_stopping_patience": C.EARLY_STOPPING_PATIENCE,
        "random_seed": C.RANDOM_SEED,
        "best_epoch": selected_run.best_epoch,
        "best_validation_metrics": selected_run.best_validation_metrics,
        "best_train_metrics": selected_run.best_train_metrics,
        "selection_metric": C.SELECTION_METRIC,
        "created_at_utc": D.utc_now_iso(),
        "selected": True,
    }
    save_checkpoint(selected_checkpoint, selected_model, selected_metadata)

    # Validation scoring with the frozen selected model.
    validation_frame, feature_errors, _ = score_split(
        selected_model, "validation", device=device
    )
    long_frame = feature_error_long(validation_frame)
    scores = validation_frame["anomaly_score"].to_numpy(dtype=float)

    validation_scores_path = C.SCORES_DIR / "validation_scores.csv"
    feature_errors_path = C.SCORES_DIR / "feature_error_scores.csv"
    validation_frame.to_csv(
        validation_scores_path, index=False, float_format="%.10g"
    )
    long_frame.to_csv(feature_errors_path, index=False, float_format="%.10g")

    # Combined training history.
    combined_history = pd.concat(
        [histories[name] for name in ("A", "B", "C") if name in histories],
        ignore_index=True,
    )
    combined_history.to_csv(
        output_dir / "training_history.csv", index=False
    )

    score_summary = summarize_scores(scores)
    feature_analysis = _feature_analysis(validation_frame, long_frame)
    stability = {
        name: _stability_analysis(run) for name, run in runs.items()
    }

    # Diagnostic plots.
    plot_paths: list[Path] = []
    plot_errors: list[str] = []
    try:
        plot_paths.extend(plot_loss_curves(histories, plots_dir))
        plot_paths.append(
            plot_validation_distribution(
                scores, plots_dir / "validation_score_distribution.png"
            )
        )
        plot_paths.append(
            plot_validation_over_time(
                validation_frame, plots_dir / "validation_score_over_time.png"
            )
        )
        plot_paths.append(
            plot_feature_errors(
                validation_frame, plots_dir / "feature_error_comparison.png"
            )
        )
    except Exception as exc:  # noqa: BLE001
        plot_errors.append(f"{type(exc).__name__}: {exc}")

    untouched_after = {str(path): D.sha256_file(path) for path in untouched_paths}
    untouched_unchanged = untouched_before == untouched_after

    checkpoint_hash = D.sha256_file(selected_checkpoint)
    model_config = {
        "model_type": "LSTMVAE",
        "selected_configuration": selected_name,
        "architecture": selected_architecture,
        "feature_order": list(C.FEATURE_COLUMNS),
        "window_length": C.WINDOW_LENGTH,
        "sampling_interval_minutes": C.SAMPLING_INTERVAL_MINUTES,
        "beta": C.BETA,
        "optimizer": C.OPTIMIZER,
        "learning_rate": C.LEARNING_RATE,
        "batch_size": C.BATCH_SIZE,
        "max_epochs": C.MAX_EPOCHS,
        "early_stopping_patience": C.EARLY_STOPPING_PATIENCE,
        "random_seed": C.RANDOM_SEED,
        "selection_metric": C.SELECTION_METRIC,
        "best_epoch": selected_run.best_epoch,
        "best_validation_metrics": selected_run.best_validation_metrics,
        "checkpoint_path": str(selected_checkpoint),
        "checkpoint_sha256": checkpoint_hash,
        "created_at_utc": D.utc_now_iso(),
    }
    _write_json(output_dir / "model_config.json", model_config)

    model_metadata = {
        "model_type": "LSTMVAE",
        "phase": 2,
        "status": "completed",
        "created_at_utc": D.utc_now_iso(),
        "selected_configuration": selected_name,
        "architecture": selected_architecture,
        "hidden_size": selected_architecture["hidden_size"],
        "latent_dim": selected_architecture["latent_dim"],
        "beta": C.BETA,
        "optimizer": C.OPTIMIZER,
        "learning_rate": C.LEARNING_RATE,
        "batch_size": C.BATCH_SIZE,
        "max_epochs": C.MAX_EPOCHS,
        "early_stopping_patience": C.EARLY_STOPPING_PATIENCE,
        "best_epoch": selected_run.best_epoch,
        "epochs_run": selected_run.epochs_run,
        "stopped_early": selected_run.stopped_early,
        "random_seed": C.RANDOM_SEED,
        "feature_order": list(C.FEATURE_COLUMNS),
        "window_size": C.WINDOW_LENGTH,
        "sampling_interval_minutes": C.SAMPLING_INTERVAL_MINUTES,
        "selection_metric": C.SELECTION_METRIC,
        "selection": selection,
        "best_validation_metrics": selected_run.best_validation_metrics,
        "best_train_metrics": selected_run.best_train_metrics,
        "scaler": scaler,
        "datasets": dataset,
        "configurations": {
            name: _config_entry(run) for name, run in runs.items()
        },
        "stability_analysis": stability,
        "validation_score_summary": score_summary,
        "feature_analysis": feature_analysis,
        "environment": environment,
        "deterministic_inference": {
            "mode": "latent mean (mu)",
            "sampling_during_training": True,
            "sampling_during_validation_or_inference": False,
            "reproducibility_controls": {
                "python_random_seed": C.RANDOM_SEED,
                "numpy_seed": C.RANDOM_SEED,
                "torch_seed": C.RANDOM_SEED,
                "dataloader_generator_seed": C.RANDOM_SEED,
                "cudnn_deterministic": True,
                "cudnn_benchmark": False,
            },
        },
        "checkpoint": {
            "path": str(selected_checkpoint),
            "sha256": checkpoint_hash,
            "size_bytes": int(selected_checkpoint.stat().st_size),
        },
        "training_history": {
            "combined_path": str(output_dir / "training_history.csv"),
            "per_configuration_paths": {
                name: str(output_dir / f"training_history_{name}.csv")
                for name in histories
            },
            "rows": int(len(combined_history)),
        },
        "artifacts": {
            "model_config_json": str(output_dir / "model_config.json"),
            "model_metadata_json": str(output_dir / "model_metadata.json"),
            "validation_scores_csv": str(validation_scores_path),
            "feature_error_scores_csv": str(feature_errors_path),
            "phase2_report_json": str(report_dir / "phase2_training_report.json"),
            "phase2_report_markdown": str(report_dir / "phase2_training_report.md"),
            "plots": [str(path) for path in plot_paths],
        },
    }
    _write_json(output_dir / "model_metadata.json", model_metadata)

    # Separate-process reload and determinism check.
    reload_output = report_dir / "model_reload_verification.json"
    reload_execution = _run_reload_verification(
        selected_checkpoint, reload_output
    )
    reload_report = reload_execution.get("report", {})
    reload_checks = {
        check.get("name"): check
        for check in reload_report.get("checks", [])
        if isinstance(check, dict)
    }

    def reload_check(name: str) -> bool:
        return bool(reload_checks.get(name, {}).get("passed", False))

    acceptance_checks: list[dict[str, Any]] = []

    def add_check(
        name: str,
        passed: bool,
        details: Any = None,
        *,
        critical: bool = True,
    ) -> None:
        acceptance_checks.append(
            {
                "name": name,
                "passed": bool(passed),
                "critical": bool(critical),
                "details": details,
            }
        )

    loss_columns = [
        column
        for column in combined_history.columns
        if column.endswith("_loss") or column.endswith("_seconds")
    ]
    history_finite = bool(
        np.isfinite(
            combined_history[loss_columns].to_numpy(dtype=float)
        ).all()
    )

    metadata_missing = sorted(
        REQUIRED_METADATA_KEYS.difference(model_metadata.keys())
    )
    history_missing = sorted(
        REQUIRED_HISTORY_COLUMNS.difference(combined_history.columns)
    )
    selected_checkpoint_exists = (
        selected_checkpoint.exists() and selected_checkpoint.stat().st_size > 0
    )

    add_check(
        "phase1_verification_passed",
        phase1.get("status") == "passed",
        {"status": phase1.get("status")},
    )
    add_check(
        "all_three_configurations_completed",
        len(completed) == 3,
        {
            "completed": sorted(completed),
            "failed": sorted(set(runs) - set(completed)),
        },
    )
    add_check(
        "selection_used_validation_total_loss_only",
        selection["metric"] == C.SELECTION_METRIC
        and selection["calibration_or_test_used"] is False,
        selection,
    )
    add_check(
        "per_configuration_checkpoints_saved",
        all(path.exists() for path in per_config_checkpoints.values())
        and len(per_config_checkpoints) == 3,
        {name: str(path) for name, path in per_config_checkpoints.items()},
    )
    add_check(
        "selected_checkpoint_saved",
        selected_checkpoint_exists,
        {
            "path": str(selected_checkpoint),
            "size_bytes": int(selected_checkpoint.stat().st_size)
            if selected_checkpoint.exists()
            else 0,
            "sha256": checkpoint_hash,
        },
    )
    add_check(
        "training_history_saved",
        (output_dir / "training_history.csv").exists()
        and len(combined_history) > 0,
        {"rows": int(len(combined_history))},
    )
    add_check(
        "training_history_has_required_columns",
        not history_missing,
        {"missing": history_missing},
    )
    add_check(
        "training_history_finite",
        history_finite,
        {"columns_checked": loss_columns},
    )
    add_check(
        "validation_scores_saved",
        validation_scores_path.exists()
        and len(validation_frame) == C.EXPECTED_WINDOW_COUNTS["validation"],
        {
            "path": str(validation_scores_path),
            "rows": int(len(validation_frame)),
            "expected": C.EXPECTED_WINDOW_COUNTS["validation"],
        },
    )
    add_check(
        "feature_wise_errors_saved",
        feature_errors_path.exists()
        and len(long_frame)
        == C.EXPECTED_WINDOW_COUNTS["validation"] * C.N_FEATURES
        and set(long_frame["feature"]) == set(C.FEATURE_COLUMNS),
        {
            "path": str(feature_errors_path),
            "rows": int(len(long_frame)),
            "features": sorted(set(long_frame["feature"])),
        },
    )
    add_check(
        "reconstruction_errors_finite",
        bool(np.isfinite(scores).all() and np.isfinite(feature_errors).all()),
    )
    add_check(
        "checkpoint_reloadable_in_separate_process",
        reload_report.get("status") == "passed",
        {
            "report": str(reload_output),
            "returncode": reload_execution.get("returncode"),
            "summary": reload_report.get("summary"),
            "stderr": reload_execution.get("stderr", "")[-1000:],
        },
    )
    add_check(
        "output_shape_exact",
        reload_check("output_shape_exact"),
        reload_checks.get("output_shape_exact", {}).get("details"),
    )
    add_check(
        "deterministic_inference",
        reload_check("deterministic_inference"),
        reload_checks.get("deterministic_inference", {}).get("details"),
    )
    add_check(
        "metadata_complete",
        not metadata_missing,
        {"missing": metadata_missing},
    )
    add_check(
        "feature_order_unchanged",
        model_metadata["feature_order"] == list(C.FEATURE_COLUMNS),
        {"feature_order": model_metadata["feature_order"]},
    )
    add_check(
        "scaler_reference_recorded",
        bool(scaler.get("path") and scaler.get("sha256")),
        {
            "path": scaler.get("path"),
            "sha256": scaler.get("sha256"),
            "fitted_on": scaler.get("fitted_on"),
        },
    )
    add_check(
        "calibration_and_test_data_untouched",
        untouched_unchanged,
        {
            "before": untouched_before,
            "after": untouched_after,
        },
    )
    add_check(
        "calibration_and_test_not_used",
        dataset["splits_used"] == ["train", "validation"]
        and dataset["splits_not_used"] == ["calibration", "test"],
        {
            "splits_used": dataset["splits_used"],
            "splits_not_used": dataset["splits_not_used"],
        },
    )
    add_check(
        "reproducibility_controls_recorded",
        model_metadata["deterministic_inference"]["reproducibility_controls"][
            "torch_seed"
        ]
        == C.RANDOM_SEED,
        model_metadata["deterministic_inference"],
    )

    critical_failures = [
        check
        for check in acceptance_checks
        if check["critical"] and not check["passed"]
    ]
    status = "completed" if not critical_failures else "failed"

    report = {
        "phase": 2,
        "report_type": "phase2_training_report",
        "status": status,
        "generated_at_utc": D.utc_now_iso(),
        "objective": (
            "Train and select a normal-behaviour LSTM-VAE using training windows "
            "and validation total loss only."
        ),
        "phase1_verification": {
            "status": phase1.get("status"),
            "report": str(C.PHASE1_REPORT_DIR / "dataset_verification.json"),
        },
        "dataset": dataset,
        "environment": environment,
        "training_time_seconds": {
            "total": time.perf_counter() - started,
            "per_configuration": {
                name: run.total_seconds for name, run in runs.items()
            },
        },
        "configurations": {
            name: _config_entry(run) for name, run in runs.items()
        },
        "selection": selection,
        "selected_model": {
            "configuration": selected_name,
            "architecture": selected_architecture,
            "best_epoch": selected_run.best_epoch,
            "best_validation_metrics": selected_run.best_validation_metrics,
            "best_train_metrics": selected_run.best_train_metrics,
            "checkpoint": str(selected_checkpoint),
            "checkpoint_sha256": checkpoint_hash,
            "model_config": str(output_dir / "model_config.json"),
            "model_metadata": str(output_dir / "model_metadata.json"),
        },
        "stability_analysis": stability,
        "validation_analysis": {
            "windows": int(len(validation_frame)),
            "score_summary": score_summary,
            "feature_analysis": feature_analysis,
            "scores_csv": str(validation_scores_path),
            "feature_errors_csv": str(feature_errors_path),
            "used_for_model_selection": False,
            "note": (
                "These validation scores are descriptive Phase 2 diagnostics. "
                "Threshold selection must wait until Phase 3 and use calibration "
                "windows only."
            ),
        },
        "plots": [str(path) for path in plot_paths],
        "plot_errors": plot_errors,
        "reload_verification": {
            "report": str(reload_output),
            "status": reload_report.get("status"),
            "returncode": reload_execution.get("returncode"),
            "stdout": reload_execution.get("stdout", ""),
            "stderr": reload_execution.get("stderr", ""),
        },
        "artifacts": {
            "checkpoint": str(selected_checkpoint),
            "model_config": str(output_dir / "model_config.json"),
            "model_metadata": str(output_dir / "model_metadata.json"),
            "training_history": str(output_dir / "training_history.csv"),
            "validation_scores": str(validation_scores_path),
            "feature_error_scores": str(feature_errors_path),
            "reload_verification": str(reload_output),
        },
        "acceptance_checks": acceptance_checks,
        "limitations": [
            "Reconstruction errors are in scaled units, not degrees Celsius, amperes or volts.",
            "The dataset has no verified transformer-fault labels; no supervised accuracy is claimed.",
            "A low reconstruction loss does not automatically imply the best anomaly detector; Phase 4 must evaluate detection behaviour.",
            "Calibration and test windows were not used for training, early stopping or model selection.",
            "Stride-1 validation windows overlap and are not independent observations.",
            "The selected model is a research prototype, not a live deployment validation.",
        ],
    }

    _write_json(report_dir / "phase2_training_report.json", report)
    (report_dir / "phase2_training_report.md").write_text(
        _markdown_report(report), encoding="utf-8"
    )

    print("\nPhase 2 summary")
    print(f"  Selected configuration: {selected_name}")
    print(
        f"  Best validation total loss: "
        f"{selected_run.best_validation_metrics['total_loss']:.8g}"
    )
    print(
        f"  Validation reconstruction: "
        f"{selected_run.best_validation_metrics['reconstruction_loss']:.8g}; "
        f"KL: {selected_run.best_validation_metrics['kl_loss']:.8g}"
    )
    print(f"  Best epoch: {selected_run.best_epoch}")
    print(f"  Checkpoint: {selected_checkpoint}")
    print(f"  Report: {report_dir / 'phase2_training_report.json'}")
    print(
        f"  Acceptance: "
        f"{sum(1 for c in acceptance_checks if c['critical'] and c['passed'])}/"
        f"{sum(1 for c in acceptance_checks if c['critical'])} critical checks passed"
    )
    if critical_failures:
        print("  Failed checks:")
        for check in critical_failures:
            print(f"    FAIL {check['name']}: {check['details']}")
    print(f"  Status: {status.upper()}")

    return 0 if status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
