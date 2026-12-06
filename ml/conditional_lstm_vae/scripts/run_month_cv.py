"""Work 4 — run the leakage-controlled month-held-out CV and save all evidence.

Deviations from the production training budget (recorded in every manifest):
  batch_size=128 (production: 32), max_epochs=25 (production: 100),
  patience=6 (production: 12). Architecture, feature order, loss and optimizer
  are identical. The frozen production artifact is never touched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_DIR = SCRIPT_DIR.parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

from gridguard_lstm_vae import config as C  # noqa: E402
from gridguard_lstm_vae import data as D  # noqa: E402
from gridguard_lstm_vae.cv import build_fold, build_inner_fold, prepare_timeline, scale_windows  # noqa: E402
from gridguard_lstm_vae.model import architecture_from_config, build_model, resolve_device, save_checkpoint  # noqa: E402
from gridguard_lstm_vae.scoring import reconstruction_errors  # noqa: E402
from gridguard_lstm_vae.training import train_configuration  # noqa: E402

SELECTED = "C"  # frozen Phase 2 selection
ARCH = architecture_from_config(SELECTED)


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def score_and_save(model, windows, scaler, endpoints, out_csv: Path, labels: dict) -> None:
    scores, feature_errors, _ = reconstruction_errors(model, windows, device=labels["device"])
    frame = pd.DataFrame(
        {
            "endpoint_timestamp": endpoints,
            "overall_score": scores,
            **{f"feature_mse_{feature}": feature_errors[:, index]
               for index, feature in enumerate(C.FEATURE_COLUMNS)},
            **{key: value for key, value in labels.items() if key != "device"},
        }
    )
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out_csv, index=False, float_format="%.10g")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Month-held-out CV (Work 4).")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--out", type=Path, default=PROJECT_DIR / "experiments" / "post_impl_v1" / "cv")
    parser.add_argument("--max-epochs", type=int, default=25)
    parser.add_argument("--patience", type=int, default=6)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--learning-rate", type=float, default=0.001)
    parser.add_argument("--outer-seeds", type=int, nargs="+", default=[42, 43, 44])
    parser.add_argument("--inner-seed", type=int, default=42)
    parser.add_argument("--folds", type=str, nargs="*", default=None,
                        help="Optional subset of held-out months (default: all eligible).")
    parser.add_argument("--skip-inner", action="store_true", help="Debug: skip inner folds.")
    args = parser.parse_args(argv)

    C.ensure_output_dirs()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    device = resolve_device(args.device)
    timeline = prepare_timeline()
    months = sorted(timeline["month"].unique().tolist())
    folds = args.folds or months

    protocol = {
        "architecture": ARCH,
        "selected_configuration": SELECTED,
        "batch_size": args.batch_size,
        "max_epochs": args.max_epochs,
        "patience": args.patience,
        "learning_rate": args.learning_rate,
        "outer_seeds": args.outer_seeds,
        "inner_seed": args.inner_seed,
        "purge_readings": 96,
        "train_stride": 4,
        "eval_stride": 1,
        "val_fraction": 0.15,
        "beta": C.BETA,
        "optimizer": "Adam",
        "device": str(device),
        "protocol_deviations": [
            "CV models use batch_size=128 / max_epochs=25 / patience=6 (production frozen "
            "model used batch_size=32 / max_epochs=100 / patience=12). The frozen production "
            "artifact is unchanged; all CV conclusions are labelled retrospective.",
            "Inner calibration models use a single seed (outer evaluation uses three seeds) "
            "to bound compute; seed sensitivity is measured on the outer folds.",
        ],
    }
    (out / "protocol.json").write_text(json.dumps(protocol, indent=2), encoding="utf-8")

    master_manifest: dict[str, dict] = {}
    for heldout in folds:
        fold_dir = out / f"outer_{heldout}"
        if (fold_dir / "fold_manifest.json").exists():
            print(f"[skip] {heldout} already complete", flush=True)
            continue
        fold_start = time.perf_counter()
        fold = build_fold(timeline, heldout)
        if fold is None:
            master_manifest[heldout] = {"status": "INSUFFICIENT_EVIDENCE",
                                        "reason": "fewer than 50 held-out windows or <100 training windows"}
            print(f"[insufficient] {heldout}", flush=True)
            continue

        fold_dir.mkdir(parents=True, exist_ok=True)

        scaler_path = fold_dir / "scaler.json"
        scaler_path.write_text(json.dumps(fold.scaler, indent=2), encoding="utf-8")

        train_scaled = scale_windows(fold.train_windows, fold.scaler)
        val_scaled = scale_windows(fold.val_windows, fold.scaler)
        heldout_scaled = scale_windows(fold.heldout_windows, fold.scaler)

        manifest = fold.manifest()
        manifest["status"] = "OK"
        manifest["scaler_sha256"] = sha(scaler_path)
        manifest["seeds"] = {}

        for seed in args.outer_seeds:
            seed_dir = fold_dir / f"seed_{seed}"
            seed_dir.mkdir(parents=True, exist_ok=True)
            result = train_configuration(
                SELECTED, ARCH, train_scaled, val_scaled,
                device=device, batch_size=args.batch_size,
                learning_rate=args.learning_rate,
                max_epochs=args.max_epochs, patience=args.patience,
                seed=seed,
            )
            if result.status != "completed" or result.best_state_dict is None:
                manifest["seeds"][str(seed)] = {"status": "failed", "reason": result.failure_reason}
                continue
            model = build_model(ARCH)
            model.load_state_dict(result.best_state_dict)
            model.eval()
            ckpt = seed_dir / "model.pt"
            save_checkpoint(ckpt, model, {
                "fold": heldout, "seed": seed, "architecture": ARCH,
                "protocol": "post_impl_v1_cv",
            })
            result.history.to_csv(seed_dir / "training_history.csv", index=False)
            score_and_save(
                model, heldout_scaled, fold.scaler, fold.heldout_endpoints,
                seed_dir / "heldout_scores.csv",
                {"fold": heldout, "seed": seed, "device": device},
            )
            manifest["seeds"][str(seed)] = {
                "status": "completed",
                "best_epoch": result.best_epoch,
                "epochs_run": result.epochs_run,
                "best_val_total_loss": result.best_validation_metrics["total_loss"],
                "checkpoint_sha256": sha(ckpt),
            }
            print(f"[outer] {heldout} seed={seed} best_epoch={result.best_epoch} "
                  f"val={result.best_validation_metrics['total_loss']:.4f} "
                  f"({time.perf_counter()-fold_start:.0f}s elapsed)", flush=True)

        if not args.skip_inner:
            inner_manifest: dict[str, dict] = {}
            for inner_month in fold.train_months:
                inner = build_inner_fold(timeline, heldout, inner_month)
                if inner is None:
                    inner_manifest[inner_month] = {"status": "INSUFFICIENT_EVIDENCE",
                                                   "reason": "fewer than 30 inner windows or <100 training windows"}
                    continue
                inner_dir = fold_dir / "inner" / f"heldout_{inner_month}"
                inner_dir.mkdir(parents=True, exist_ok=True)
                (inner_dir / "scaler.json").write_text(json.dumps(inner.scaler, indent=2), encoding="utf-8")
                inner_train = scale_windows(inner.train_windows, inner.scaler)
                inner_val = scale_windows(inner.val_windows, inner.scaler)
                inner_held = scale_windows(inner.heldout_windows, inner.scaler)
                result = train_configuration(
                    SELECTED, ARCH, inner_train, inner_val,
                    device=device, batch_size=args.batch_size,
                    learning_rate=args.learning_rate,
                    max_epochs=args.max_epochs, patience=args.patience,
                    seed=args.inner_seed,
                )
                if result.status != "completed" or result.best_state_dict is None:
                    inner_manifest[inner_month] = {"status": "failed", "reason": result.failure_reason}
                    continue
                model = build_model(ARCH)
                model.load_state_dict(result.best_state_dict)
                model.eval()
                ckpt = inner_dir / "model.pt"
                save_checkpoint(ckpt, model, {
                    "outer_fold": heldout, "inner_holdout": inner_month,
                    "seed": args.inner_seed, "architecture": ARCH,
                    "protocol": "post_impl_v1_cv_inner",
                })
                score_and_save(
                    model, inner_held, inner.scaler, inner.heldout_endpoints,
                    inner_dir / "inner_oof_scores.csv",
                    {"outer_fold": heldout, "inner_holdout": inner_month, "seed": args.inner_seed,
                     "device": device},
                )
                inner_manifest[inner_month] = {
                    "status": "completed",
                    "best_epoch": result.best_epoch,
                    "train_windows": int(len(inner.train_windows)),
                    "inner_windows": int(len(inner.heldout_windows)),
                    "checkpoint_sha256": sha(ckpt),
                }
                print(f"[inner] {heldout} <- {inner_month} windows={len(inner.heldout_windows)} "
                      f"best_epoch={result.best_epoch}", flush=True)
            manifest["inner"] = inner_manifest

        manifest["wall_seconds"] = round(time.perf_counter() - fold_start, 1)
        (fold_dir / "fold_manifest.json").write_text(
            json.dumps(manifest, indent=2), encoding="utf-8"
        )
        master_manifest[heldout] = manifest
        (out / "cv_manifest.json").write_text(
            json.dumps({"protocol": protocol, "folds": master_manifest}, indent=2),
            encoding="utf-8",
        )
        print(f"[done] {heldout} in {manifest['wall_seconds']}s", flush=True)

    (out / "cv_manifest.json").write_text(
        json.dumps({"protocol": protocol, "folds": master_manifest}, indent=2),
        encoding="utf-8",
    )
    print("CV complete", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
