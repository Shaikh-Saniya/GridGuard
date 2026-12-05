"""Reload the selected Phase 2 checkpoint in a fresh Python process.

This is intentionally a separate script: it proves that ``lstm_vae_best.pt``
can be reloaded without the training process still being alive, that the
output shape is exactly ``(n_windows, 96, 5)``, that inference is finite, and
that repeated deterministic inference (latent mean) produces the same result.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import torch

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae import data as D  # noqa: E402
from gridguard_lstm_vae.model import (  # noqa: E402
    load_model_from_checkpoint,
    resolve_device,
)
from gridguard_lstm_vae.scoring import reconstruction_errors  # noqa: E402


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reload and verify the selected Phase 2 LSTM-VAE checkpoint."
    )
    parser.add_argument(
        "--checkpoint",
        type=Path,
        default=C.MODELS_DIR / "lstm_vae_best.pt",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=C.PHASE2_REPORT_DIR / "model_reload_verification.json",
    )
    parser.add_argument("--split", default="validation")
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--device", choices=["cpu", "cuda", "auto"], default="cpu")
    args = parser.parse_args(argv)

    C.ensure_output_dirs()
    checks: list[dict[str, Any]] = []

    def add(
        name: str, passed: bool, details: Any = None, *, critical: bool = True
    ) -> None:
        checks.append(
            {
                "name": name,
                "passed": bool(passed),
                "critical": bool(critical),
                "details": _jsonable(details),
            }
        )

    report: dict[str, Any] = {
        "report_type": "phase2_model_reload_verification",
        "generated_at_utc": D.utc_now_iso(),
        "checkpoint": str(args.checkpoint),
        "split": args.split,
        "environment": D.environment_info(),
    }

    if not args.checkpoint.exists():
        add("checkpoint_exists", False, {"path": str(args.checkpoint)})
        report.update({"status": "failed", "checks": checks})
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"FAILED - checkpoint missing: {args.checkpoint}")
        return 1

    add(
        "checkpoint_exists",
        True,
        {"path": str(args.checkpoint), "sha256": D.sha256_file(args.checkpoint)},
    )

    device = resolve_device(args.device)
    report["device"] = str(device)

    try:
        model, payload = load_model_from_checkpoint(args.checkpoint, device)
    except Exception as exc:  # noqa: BLE001 - reported as a failed check
        add("checkpoint_reloadable", False, {"error": f"{type(exc).__name__}: {exc}"})
        report.update({"status": "failed", "checks": checks})
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"FAILED - checkpoint could not be reloaded: {exc}")
        return 1

    add("checkpoint_reloadable", True)
    report["checkpoint_metadata"] = {
        key: payload.get(key)
        for key in (
            "configuration",
            "architecture",
            "feature_columns",
            "beta",
            "best_epoch",
            "selection_metric",
            "created_at_utc",
        )
    }

    required_keys = {
        "state_dict",
        "architecture",
        "feature_columns",
        "beta",
        "best_epoch",
        "selection_metric",
    }
    missing_keys = sorted(required_keys.difference(payload.keys()))
    add("checkpoint_metadata_complete", not missing_keys, {"missing": missing_keys})
    add(
        "feature_order_matches",
        tuple(payload.get("feature_columns", ())) == C.FEATURE_COLUMNS,
        {"checkpoint": payload.get("feature_columns"), "expected": list(C.FEATURE_COLUMNS)},
    )

    config_path = C.MODELS_DIR / "model_config.json"
    if config_path.exists():
        try:
            model_config = json.loads(config_path.read_text(encoding="utf-8"))
            checkpoint_architecture = payload.get("architecture", {})
            matches = all(
                int(checkpoint_architecture.get(key, -1)) == int(value)
                for key, value in model_config.get("architecture", {}).items()
            )
            add(
                "model_config_matches_checkpoint",
                matches,
                {
                    "checkpoint_architecture": checkpoint_architecture,
                    "model_config_architecture": model_config.get("architecture"),
                },
            )
        except Exception as exc:  # noqa: BLE001
            add(
                "model_config_matches_checkpoint",
                False,
                {"error": f"{type(exc).__name__}: {exc}"},
                critical=False,
            )
    else:
        add(
            "model_config_matches_checkpoint",
            False,
            {"reason": "model_config.json not found"},
            critical=False,
        )

    try:
        windows, timestamps = D.load_split_windows(args.split)
    except Exception as exc:  # noqa: BLE001
        add("input_loaded", False, {"error": f"{type(exc).__name__}: {exc}"})
        report.update({"status": "failed", "checks": checks})
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
        )
        print(f"FAILED - input could not be loaded: {exc}")
        return 1

    expected_shape = (len(windows), C.WINDOW_LENGTH, C.N_FEATURES)
    add("input_loaded", True, {"shape": list(windows.shape)})
    add(
        "input_matches_specification",
        windows.shape == expected_shape
        and bool(np.isfinite(windows).all()),
        {"shape": list(windows.shape)},
    )

    scores_first, errors_first, reconstructed_first = reconstruction_errors(
        model, windows, device=device, batch_size=args.batch_size
    )
    scores_second, errors_second, reconstructed_second = reconstruction_errors(
        model, windows, device=device, batch_size=args.batch_size
    )

    add(
        "output_shape_exact",
        reconstructed_first.shape == expected_shape,
        {"shape": list(reconstructed_first.shape), "expected": list(expected_shape)},
    )
    add(
        "reconstruction_finite",
        bool(np.isfinite(reconstructed_first).all()),
    )
    add(
        "scores_finite",
        bool(np.isfinite(scores_first).all() and np.isfinite(errors_first).all()),
    )
    add(
        "feature_errors_have_five_columns",
        errors_first.shape == (len(windows), C.N_FEATURES),
        {"shape": list(errors_first.shape)},
    )

    max_difference = float(
        np.max(np.abs(reconstructed_first - reconstructed_second))
    )
    exact_equal = bool(np.array_equal(reconstructed_first, reconstructed_second))
    add(
        "deterministic_inference",
        max_difference <= 1e-6,
        {
            "max_abs_difference": max_difference,
            "bitwise_equal": exact_equal,
            "tolerance": 1e-6,
            "mode": "latent mean (mu), no sampling, model.eval(), no grad",
        },
    )
    add(
        "scores_reproducible",
        bool(
            np.array_equal(scores_first, scores_second)
            and np.array_equal(errors_first, errors_second)
        ),
        {
            "max_score_difference": float(
                np.max(np.abs(scores_first - scores_second))
            )
        },
    )

    report.update(
        {
            "windows": int(len(windows)),
            "score_summary": {
                "min": float(scores_first.min()),
                "max": float(scores_first.max()),
                "mean": float(scores_first.mean()),
                "median": float(np.median(scores_first)),
            },
            "checks": checks,
        }
    )

    failed = [check for check in checks if check["critical"] and not check["passed"]]
    report["summary"] = {
        "critical_checks": sum(1 for check in checks if check["critical"]),
        "critical_failed": len(failed),
        "failed_check_names": [check["name"] for check in failed],
    }
    report["status"] = "passed" if not failed else "failed"

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print(
        f"{report['status'].upper()} - reloaded {args.checkpoint.name} on "
        f"{device}, shape={reconstructed_first.shape}, "
        f"max repeat difference={max_difference:.3e}"
    )
    print(f"Report: {args.output}")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
