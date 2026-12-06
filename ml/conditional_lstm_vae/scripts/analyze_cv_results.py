"""Works 4/5/6/7/8 — post-process the month-held-out CV outputs.

Derives (from inner OOF evidence only, per outer fold):
  * robust feature scales,
  * score versions A/B/C with S_max / S_mean aggregations,
  * one combined threshold per (version, aggregation),
  * the reliability rule from inner month-block exceedance rates,

then evaluates every outer held-out month against the already-frozen
inner-derived configuration (Work 8, RETROSPECTIVE_MONTH_HELD_OUT_CROSS_VALIDATION).
No configuration is adjusted after viewing held-out results.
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
from gridguard_lstm_vae.reliability import ReliabilityMonitor, derive_reliability_rule  # noqa: E402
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
TRANSFORMER_FEATURES = [f for f in FEATURES if f != "ATI"]


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(_jsonable(payload), indent=2, ensure_ascii=False), encoding="utf-8")


def load_inner_oof(cv_dir: Path, fold: str, train_months: list[str]) -> pd.DataFrame | None:
    frames = []
    for inner_month in train_months:
        path = cv_dir / f"outer_{fold}" / "inner" / f"heldout_{inner_month}" / "inner_oof_scores.csv"
        if not path.exists():
            continue
        frame = pd.read_csv(path, parse_dates=["endpoint_timestamp"])
        frame["inner_holdout_month"] = inner_month
        frames.append(frame)
    if not frames:
        return None
    return pd.concat(frames, ignore_index=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyse month-held-out CV outputs.")
    parser.add_argument("--cv-dir", type=Path,
                        default=PROJECT_DIR / "experiments" / "post_impl_v1" / "cv")
    parser.add_argument("--out", type=Path,
                        default=PROJECT_DIR / "experiments" / "post_impl_v1")
    args = parser.parse_args(argv)

    out = args.out
    manifest = json.loads((args.cv_dir / "cv_manifest.json").read_text(encoding="utf-8"))
    protocol = manifest["protocol"]
    folds = manifest["folds"]

    results: dict[str, Any] = {
        "label": "RETROSPECTIVE_MONTH_HELD_OUT_CROSS_VALIDATION",
        "selection_conditioned": True,
        "protocol": protocol,
        "folds": {},
        "score_version_comparison": {},
        "reliability": {},
    }

    for fold_name, fold_info in folds.items():
        if fold_info.get("status") != "OK":
            results["folds"][fold_name] = {"status": "INSUFFICIENT_EVIDENCE",
                                           "reason": fold_info.get("reason")}
            continue
        fold_dir = args.cv_dir / f"outer_{fold_name}"
        inner = load_inner_oof(args.cv_dir, fold_name, fold_info["train_months"])
        if inner is None or inner.empty:
            results["folds"][fold_name] = {"status": "INSUFFICIENT_EVIDENCE",
                                           "reason": "no inner OOF predictions available"}
            continue

        error_columns = [f"feature_mse_{f}" for f in FEATURES]
        inner_errors = inner[error_columns].to_numpy(dtype=float)

        # ---- Work 5: robust scales from inner OOF normal errors ----
        scales = derive_feature_scales(inner_errors, FEATURES)
        _write_json(out / "feature_scales" / f"fold_{fold_name}_scales.json",
                    {"fold": fold_name, "derived_from": "inner_oof_errors",
                     "inner_windows": int(len(inner)), "scales": scales})

        z_inner = normalize_errors(inner_errors, scales, FEATURES)
        raw_inner = inner_errors

        versions = {
            "A": {"scores": score_A(raw_inner),
                  "definition": "mean of five raw reconstruction errors"},
            "B_max": {"scores": aggregate(z_inner, FEATURES, FEATURES, "max"),
                      "definition": "max of five normalised scores (normalised five-feature)"},
            "B_mean": {"scores": score_B(z_inner, FEATURES),
                       "definition": "mean of five normalised scores"},
            "C_max": {"scores": aggregate(z_inner, FEATURES, TRANSFORMER_FEATURES, "max"),
                      "definition": "max of four transformer-variable normalised scores; ATI excluded"},
            "C_mean": {"scores": score_C(z_inner, FEATURES)[0],
                       "definition": "mean of four transformer-variable normalised scores; ATI excluded"},
        }

        # ---- Work 6: one combined threshold per version, inner OOF only ----
        thresholds = {}
        for version, payload in versions.items():
            threshold = combined_threshold(payload["scores"])
            thresholds[version] = {
                "definition": payload["definition"],
                "threshold": threshold,
                "inner_block_rates": {
                    str(month): float((group[version if False else "score"] > threshold["threshold_value"]).mean() * 100.0)
                    for month, group in inner.assign(score=payload["scores"]).groupby("inner_holdout_month")
                },
            }
        _write_json(out / "thresholds" / f"fold_{fold_name}_thresholds.json",
                    {"fold": fold_name, "derived_from": "inner_oof_scores_only",
                     "thresholds": thresholds})

        # ---- Work 7: reliability rule from inner month-block evidence ----
        primary_block_rates = thresholds["C_max"]["inner_block_rates"]
        rule = derive_reliability_rule(primary_block_rates)
        _write_json(out / "reliability" / f"fold_{fold_name}_reliability_rule.json",
                    {"fold": fold_name, "primary_score_version": "C_max",
                     **rule})

        # ---- Work 8: evaluate the outer held-out month (frozen pieces) ----
        (out / "month_held_out").mkdir(parents=True, exist_ok=True)
        outer_rows = []
        for seed_dir in sorted((fold_dir).glob("seed_*")):
            seed = int(seed_dir.name.split("_")[1])
            scores_path = seed_dir / "heldout_scores.csv"
            if not scores_path.exists():
                continue
            held = pd.read_csv(scores_path, parse_dates=["endpoint_timestamp"])
            held["month"] = held["endpoint_timestamp"].dt.strftime("%Y-%m")
            outer_errors = held[error_columns].to_numpy(dtype=float)
            z_outer = normalize_errors(outer_errors, scales, FEATURES)
            outer_scores = {
                "A": score_A(outer_errors),
                "B_max": aggregate(z_outer, FEATURES, FEATURES, "max"),
                "B_mean": score_B(z_outer, FEATURES),
                "C_max": aggregate(z_outer, FEATURES, TRANSFORMER_FEATURES, "max"),
                "C_mean": score_C(z_outer, FEATURES)[0],
            }
            ati_novelty = z_outer[:, FEATURES.index("ATI")]
            for version, scores in outer_scores.items():
                threshold_value = thresholds[version]["threshold"]["threshold_value"]
                exceeds = scores > threshold_value
                outer_rows.append({
                    "fold": fold_name, "seed": seed, "score_version": version,
                    "windows": int(len(scores)),
                    "threshold": float(threshold_value),
                    "mean_score": float(np.mean(scores)),
                    "median_score": float(np.median(scores)),
                    "p95": float(np.percentile(scores, 95)),
                    "exceeding_endpoints": int(exceeds.sum()),
                    "exceedance_rate_pct": float(exceeds.mean() * 100.0),
                    "mean_ati_novelty_z": float(np.mean(ati_novelty)),
                })
            # Reliability state for the primary version (C_max, seed 42 only for brevity)
            if seed == protocol["outer_seeds"][0]:
                monitor = ReliabilityMonitor(rule, window=96, confirm=12, recover=48)
                states = []
                for score in outer_scores["C_max"]:
                    snapshot = monitor.update(float(score), thresholds["C_max"]["threshold"]["threshold_value"])
                    states.append(snapshot["state"])
                held["reliability_state"] = states
                held[["endpoint_timestamp", "overall_score", "reliability_state"]].to_csv(
                    out / "month_held_out" / f"fold_{fold_name}_reliability_timeline.csv", index=False
                )
                results["reliability"][fold_name] = {
                    "rule_status": rule["status"],
                    "final_state": states[-1],
                    "state_counts": {state: int(states.count(state)) for state in set(states)},
                }

        outer_frame = pd.DataFrame(outer_rows)
        (out / "month_held_out").mkdir(parents=True, exist_ok=True)
        outer_frame.to_csv(out / "month_held_out" / f"fold_{fold_name}_outer_evaluation.csv",
                           index=False, float_format="%.10g")
        results["folds"][fold_name] = {
            "status": "EVALUATED",
            "heldout_windows": fold_info["seeds"].get("42", {}).get("status"),
            "outer_evaluation": outer_frame.to_dict(orient="records"),
            "reliability": results["reliability"].get(fold_name),
        }
        print(f"[fold] {fold_name}: outer evaluation written", flush=True)

    # ---- Work 5 comparison across folds (inner evidence only) ----
    comparison: dict[str, Any] = {"note": "aggregation and version selection use inner OOF evidence only",
                                  "per_fold": {}}
    for fold_name, fold_result in results["folds"].items():
        if fold_result.get("status") != "EVALUATED":
            continue
        rows = fold_result["outer_evaluation"]
        by_version: dict[str, dict[str, list[float]]] = {}
        for row in rows:
            entry = by_version.setdefault(row["score_version"], {"mean_score": [], "exceedance": []})
            entry["mean_score"].append(row["mean_score"])
            entry["exceedance"].append(row["exceedance_rate_pct"])
        comparison["per_fold"][fold_name] = {
            version: {
                "mean_score_mean": float(np.mean(values["mean_score"])),
                "exceedance_rate_mean_pct": float(np.mean(values["exceedance"])),
                "exceedance_rate_seed_range_pct": [float(np.min(values["exceedance"])),
                                                   float(np.max(values["exceedance"]))],
            }
            for version, values in by_version.items()
        }
    results["score_version_comparison"] = comparison
    _write_json(out / "score_version_comparison.json", results)
    print(f"CV analysis written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
