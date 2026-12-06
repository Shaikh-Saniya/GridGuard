"""Version D evaluation - independent per-feature thresholds on month-held-out CV.

Calibration uses only each fold's inner out-of-fold normal reconstruction errors.
Outer held-out months are evaluated with the already-frozen inner-derived
configuration.  No threshold is changed after viewing an outer month.

The script writes to ``experiments/post_impl_v1/feature_scoring`` and never
modifies the frozen production artifacts or the existing C_max artifacts.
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
from gridguard_lstm_vae.feature_scoring import (  # noqa: E402
    ALERT_FEATURES,
    FEATURE_SCORE_VERSION,
    THRESHOLD_POLICY,
    calibrate_feature_thresholds,
    feature_threshold_values,
    run_feature_event_logic,
)
from gridguard_lstm_vae.scoring_versions import (  # noqa: E402
    aggregate,
    combined_threshold,
    derive_feature_scales,
    normalize_errors,
)

FEATURES = list(C.FEATURE_COLUMNS)
LABEL = "RETROSPECTIVE_MONTH_HELD_OUT_CROSS_VALIDATION"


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
    if isinstance(value, np.ndarray):
        return value.tolist()
    return value


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_jsonable(payload), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def load_inner_oof(cv_dir: Path, fold: str, train_months: list[str]) -> pd.DataFrame | None:
    frames: list[pd.DataFrame] = []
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


def infer_segments(timestamps: pd.Series) -> np.ndarray:
    ts = pd.to_datetime(timestamps).reset_index(drop=True)
    segments = np.zeros(len(ts), dtype=int)
    current = 0
    for position in range(1, len(ts)):
        if ts.iloc[position] - ts.iloc[position - 1] != pd.Timedelta(
            minutes=C.SAMPLING_INTERVAL_MINUTES
        ):
            current += 1
        segments[position] = current
    return segments


def _event_span_stats(events: pd.DataFrame) -> dict[str, Any]:
    if events.empty:
        return {
            "events": 0,
            "mean_duration_minutes": 0.0,
            "max_duration_minutes": 0.0,
            "mean_confirmation_delay_minutes": None,
        }
    durations = pd.to_numeric(events["event_duration_minutes"], errors="coerce").dropna()
    delays = pd.to_numeric(events["confirmation_delay_minutes"], errors="coerce").dropna()
    return {
        "events": int(len(events)),
        "mean_duration_minutes": float(durations.mean()) if len(durations) else 0.0,
        "max_duration_minutes": float(durations.max()) if len(durations) else 0.0,
        "mean_confirmation_delay_minutes": float(delays.mean()) if len(delays) else None,
    }


def evaluate_seed(
    fold: str,
    seed: int,
    timestamps: pd.Series,
    z_outer: np.ndarray,
    calibration: dict[str, Any],
    cmax_threshold: float,
) -> dict[str, Any]:
    thresholds = feature_threshold_values(calibration)
    segments = infer_segments(timestamps)
    frame = pd.DataFrame(
        {
            "endpoint_timestamp": pd.to_datetime(timestamps).to_numpy(),
            "segment_index": segments,
        }
    )
    union_events, feature_events, annotated = run_feature_event_logic(
        frame,
        z_outer,
        FEATURES,
        calibration,
        event_prefix=f"F{fold}-{seed}",
        model_version="cv_fold_model",
        threshold_config_version=FEATURE_SCORE_VERSION,
    )

    cmax_scores = aggregate(z_outer, FEATURES, list(ALERT_FEATURES), "max")
    cmax_frame = frame.copy()
    cmax_frame["anomaly_score"] = cmax_scores
    cmax_policy = EventPolicy(
        entry_threshold=float(cmax_threshold),
        exit_ratio=C.EXIT_THRESHOLD_RATIO,
        n_enter=C.N_ENTER,
        n_exit=C.N_EXIT,
        sampling_interval_minutes=C.SAMPLING_INTERVAL_MINUTES,
    )
    cmax_events, _ = run_event_logic(
        cmax_frame,
        cmax_policy,
        event_prefix=f"Cmax{fold}-{seed}",
        model_version="cv_fold_model",
        threshold_config_version="C_max_inner_p97_5",
    )

    feature_rates = {
        feature: float(
            (z_outer[:, FEATURES.index(feature)] > thresholds[feature]).mean() * 100.0
        )
        for feature in ALERT_FEATURES
    }
    feature_endpoints = {
        feature: int(
            (z_outer[:, FEATURES.index(feature)] > thresholds[feature]).sum()
        )
        for feature in ALERT_FEATURES
    }
    feature_event_counts = {
        feature: int((feature_events["feature"] == feature).sum())
        if not feature_events.empty
        else 0
        for feature in ALERT_FEATURES
    }
    feature_triggered_endpoints = {
        feature: int((annotated[f"feature_flag_{feature}"]).sum())
        for feature in ALERT_FEATURES
    }
    union_span = _event_span_stats(union_events)
    cmax_span = _event_span_stats(cmax_events)
    endpoint_hours = float(len(timestamps) * C.SAMPLING_INTERVAL_MINUTES / 60.0)
    return {
        "fold": fold,
        "seed": int(seed),
        "windows": int(len(timestamps)),
        "segments": int(len(np.unique(segments))),
        "endpoint_hours": endpoint_hours,
        "feature_exceedance_rate_pct": feature_rates,
        "feature_exceeding_endpoints": feature_endpoints,
        "feature_triggered_endpoints": feature_triggered_endpoints,
        "feature_event_counts": feature_event_counts,
        "union_exceedance_rate_pct": float(annotated["any_feature_flag"].mean() * 100.0),
        "union_exceeding_endpoints": int(annotated["any_feature_flag"].sum()),
        "union_event_count": int(len(union_events)),
        "union_events_per_24h": float(len(union_events) / (endpoint_hours / 24.0))
        if endpoint_hours
        else 0.0,
        "union_event_mean_duration_minutes": union_span["mean_duration_minutes"],
        "union_event_max_duration_minutes": union_span["max_duration_minutes"],
        "union_event_mean_confirmation_delay_minutes": union_span[
            "mean_confirmation_delay_minutes"
        ],
        "cmax_threshold": float(cmax_threshold),
        "cmax_exceedance_rate_pct": float((cmax_scores > float(cmax_threshold)).mean() * 100.0),
        "cmax_exceeding_endpoints": int((cmax_scores > float(cmax_threshold)).sum()),
        "cmax_event_count": int(len(cmax_events)),
        "cmax_events_per_24h": float(len(cmax_events) / (endpoint_hours / 24.0))
        if endpoint_hours
        else 0.0,
        "cmax_event_mean_duration_minutes": cmax_span["mean_duration_minutes"],
        "cmax_event_max_duration_minutes": cmax_span["max_duration_minutes"],
        "normal_reference_assumption": (
            "The held-out month has no verified fault labels and is treated as a "
            "normal reference period. Event counts are normal-period false alarms."
        ),
    }


def _aggregate_rows(rows: pd.DataFrame) -> dict[str, Any]:
    if rows.empty:
        return {"status": "INSUFFICIENT_EVIDENCE"}
    rates_column = rows["feature_exceedance_rate_pct"]
    event_column = rows["feature_event_counts"]
    feature_means = {
        feature: float(rates_column.apply(lambda item, key=feature: item[key]).mean())
        for feature in ALERT_FEATURES
    }
    feature_max = {
        feature: float(rates_column.apply(lambda item, key=feature: item[key]).max())
        for feature in ALERT_FEATURES
    }
    feature_event_totals = {
        feature: int(event_column.apply(lambda item, key=feature: item[key]).sum())
        for feature in ALERT_FEATURES
    }
    return {
        "evaluated_fold_seed_rows": int(len(rows)),
        "union_mean_exceedance_rate_pct": float(rows["union_exceedance_rate_pct"].mean()),
        "union_max_exceedance_rate_pct": float(rows["union_exceedance_rate_pct"].max()),
        "union_total_events": int(rows["union_event_count"].sum()),
        "union_mean_events_per_24h": float(rows["union_events_per_24h"].mean()),
        "cmax_mean_exceedance_rate_pct": float(rows["cmax_exceedance_rate_pct"].mean()),
        "cmax_max_exceedance_rate_pct": float(rows["cmax_exceedance_rate_pct"].max()),
        "cmax_total_events": int(rows["cmax_event_count"].sum()),
        "cmax_mean_events_per_24h": float(rows["cmax_events_per_24h"].mean()),
        "feature_mean_exceedance_rate_pct": feature_means,
        "feature_max_exceedance_rate_pct": feature_max,
        "feature_event_totals": feature_event_totals,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate independent per-feature Layer 2 scoring.")
    parser.add_argument(
        "--cv-dir",
        type=Path,
        default=PROJECT_DIR / "experiments" / "post_impl_v1" / "cv",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=PROJECT_DIR / "experiments" / "post_impl_v1" / "feature_scoring",
    )
    args = parser.parse_args(argv)

    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "month_held_out").mkdir(parents=True, exist_ok=True)
    manifest = json.loads((args.cv_dir / "cv_manifest.json").read_text(encoding="utf-8"))
    folds = manifest["folds"]

    results: dict[str, Any] = {
        "label": LABEL,
        "independent_validation": False,
        "selection_conditioned": True,
        "production_runtime_connected": False,
        "frozen_artifacts_modified": False,
        "score_version": FEATURE_SCORE_VERSION,
        "threshold_policy": THRESHOLD_POLICY,
        "alert_features": list(ALERT_FEATURES),
        "context_feature": "ATI",
        "event_policy": {
            "n_enter": int(C.N_ENTER),
            "exit_ratio": float(C.EXIT_THRESHOLD_RATIO),
            "n_exit": int(C.N_EXIT),
        },
        "folds": {},
        "aggregate": {},
        "comparison_to_cmax": {},
    }
    all_rows: list[dict[str, Any]] = []

    for fold_name, fold_info in folds.items():
        if fold_info.get("status") != "OK":
            results["folds"][fold_name] = {
                "status": "INSUFFICIENT_EVIDENCE",
                "reason": fold_info.get("reason"),
            }
            continue
        inner = load_inner_oof(args.cv_dir, fold_name, fold_info["train_months"])
        if inner is None or inner.empty:
            results["folds"][fold_name] = {
                "status": "INSUFFICIENT_EVIDENCE",
                "reason": "no inner OOF predictions available",
            }
            continue

        error_columns = [f"feature_mse_{feature}" for feature in FEATURES]
        inner_errors = inner[error_columns].to_numpy(dtype=float)
        scales = derive_feature_scales(inner_errors, FEATURES)
        z_inner = normalize_errors(inner_errors, scales, FEATURES)
        calibration = calibrate_feature_thresholds(z_inner, FEATURES)
        if calibration["status"] != "CALIBRATED":
            results["folds"][fold_name] = {
                "status": "INSUFFICIENT_EVIDENCE",
                "reason": "per-feature threshold calibration failed",
            }
            continue

        cmax_inner = aggregate(z_inner, FEATURES, list(ALERT_FEATURES), "max")
        cmax_threshold = float(combined_threshold(cmax_inner)["threshold_value"])
        inner_months = inner["inner_holdout_month"].to_numpy()
        inner_block_rates = {}
        for month in sorted({str(value) for value in inner_months}):
            mask = inner_months == month
            inner_block_rates[month] = {
                feature: float(
                    (
                        z_inner[mask, FEATURES.index(feature)]
                        > feature_threshold_values(calibration)[feature]
                    ).mean()
                    * 100.0
                )
                for feature in ALERT_FEATURES
            }
            inner_block_rates[month]["union"] = float(
                (
                    np.column_stack(
                        [
                            z_inner[mask, FEATURES.index(feature)]
                            > feature_threshold_values(calibration)[feature]
                            for feature in ALERT_FEATURES
                        ]
                    ).any(axis=1)
                ).mean()
                * 100.0
            )
            inner_block_rates[month]["C_max"] = float(
                (cmax_inner[mask] > cmax_threshold).mean() * 100.0
            )

        _write_json(
            out / "folds" / f"fold_{fold_name}_config.json",
            {
                "fold": fold_name,
                "score_version": FEATURE_SCORE_VERSION,
                "derived_from": "inner_oof_normal_feature_errors_only",
                "outer_month_used_for_calibration": False,
                "inner_windows": int(len(inner)),
                "scales": scales,
                "calibration": calibration,
                "cmax_baseline": {
                    "threshold": cmax_threshold,
                    "source": "inner_oof_C_max_p97_5",
                },
                "inner_block_rates_pct": inner_block_rates,
            },
        )

        fold_rows: list[dict[str, Any]] = []
        for seed_dir in sorted((args.cv_dir / f"outer_{fold_name}").glob("seed_*")):
            seed = int(seed_dir.name.split("_")[1])
            scores_path = seed_dir / "heldout_scores.csv"
            if not scores_path.exists():
                continue
            held = pd.read_csv(scores_path, parse_dates=["endpoint_timestamp"])
            held = held.sort_values("endpoint_timestamp").reset_index(drop=True)
            outer_errors = held[error_columns].to_numpy(dtype=float)
            z_outer = normalize_errors(outer_errors, scales, FEATURES)
            row = evaluate_seed(
                fold_name,
                seed,
                held["endpoint_timestamp"],
                z_outer,
                calibration,
                cmax_threshold,
            )
            fold_rows.append(row)
            all_rows.append(row)

        if fold_rows:
            fold_frame = pd.DataFrame(fold_rows)
            fold_frame.to_csv(
                out / "month_held_out" / f"fold_{fold_name}_feature_evaluation.csv",
                index=False,
                float_format="%.10g",
            )
            results["folds"][fold_name] = {
                "status": "EVALUATED",
                "seeds": [int(row["seed"]) for row in fold_rows],
                "summary": _aggregate_rows(fold_frame),
            }
            print(f"[fold] {fold_name}: feature-wise outer evaluation written", flush=True)
        else:
            results["folds"][fold_name] = {
                "status": "INSUFFICIENT_EVIDENCE",
                "reason": "no outer held-out score files",
            }

    all_frame = pd.DataFrame(all_rows)
    if not all_frame.empty:
        all_frame.to_csv(
            out / "month_held_out" / "feature_evaluation_rows.csv",
            index=False,
            float_format="%.10g",
        )
        results["aggregate"] = _aggregate_rows(all_frame)
        results["comparison_to_cmax"] = {
            "union_mean_exceedance_rate_pct": results["aggregate"][
                "union_mean_exceedance_rate_pct"
            ],
            "cmax_mean_exceedance_rate_pct": results["aggregate"][
                "cmax_mean_exceedance_rate_pct"
            ],
            "union_max_exceedance_rate_pct": results["aggregate"][
                "union_max_exceedance_rate_pct"
            ],
            "cmax_max_exceedance_rate_pct": results["aggregate"][
                "cmax_max_exceedance_rate_pct"
            ],
            "union_total_events": results["aggregate"]["union_total_events"],
            "cmax_total_events": results["aggregate"]["cmax_total_events"],
            "feature_event_totals": results["aggregate"]["feature_event_totals"],
            "note": (
                "Both methods use inner-derived thresholds. The comparison is "
                "retrospective and month-held-out, not independent validation."
            ),
        }
        results["per_month"] = {
            fold: {
                "union_exceedance_rate_pct": {
                    str(row["seed"]): float(row["union_exceedance_rate_pct"])
                    for _, row in rows.iterrows()
                },
                "cmax_exceedance_rate_pct": {
                    str(row["seed"]): float(row["cmax_exceedance_rate_pct"])
                    for _, row in rows.iterrows()
                },
                "union_event_count": {
                    str(row["seed"]): int(row["union_event_count"])
                    for _, row in rows.iterrows()
                },
                "cmax_event_count": {
                    str(row["seed"]): int(row["cmax_event_count"])
                    for _, row in rows.iterrows()
                },
            }
            for fold, rows in all_frame.groupby("fold")
        }
    else:
        results["aggregate"] = {"status": "INSUFFICIENT_EVIDENCE"}

    _write_json(out / "feature_scoring_summary.json", results)
    print(f"Feature-wise evaluation written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
