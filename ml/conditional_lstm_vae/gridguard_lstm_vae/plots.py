"""Phase 2 diagnostic plots.

The plots intentionally use scaled units.  Reconstruction errors are not
degrees Celsius, amperes or volts and must not be interpreted as such.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from . import config as C  # noqa: E402

plt.rcParams.update(
    {
        "figure.autolayout": True,
        "axes.grid": True,
        "grid.alpha": 0.3,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "font.size": 9,
    }
)


def _save(figure: plt.Figure, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(figure)


def _config_title(name: str, history: pd.DataFrame) -> str:
    hidden = int(history["hidden_size"].iloc[0]) if "hidden_size" in history else -1
    latent = int(history["latent_dim"].iloc[0]) if "latent_dim" in history else -1
    return f"Configuration {name} (hidden={hidden}, latent={latent})"


def plot_loss_curves(
    histories: dict[str, pd.DataFrame], output_dir: Path
) -> list[Path]:
    """Create total, reconstruction and KL loss curves for each configuration."""

    output_dir.mkdir(parents=True, exist_ok=True)
    if not histories:
        return []

    paths: list[Path] = []
    specs = [
        (
            "total_loss_curves.png",
            "train_total_loss",
            "validation_total_loss",
            "Total loss (reconstruction + beta * KL)",
            "Total loss",
        ),
        (
            "reconstruction_loss_by_epoch.png",
            "train_reconstruction_loss",
            "validation_reconstruction_loss",
            "Reconstruction MSE (scaled units squared)",
            "Reconstruction loss",
        ),
        (
            "kl_loss_by_epoch.png",
            "train_kl_loss",
            "validation_kl_loss",
            "KL divergence (nats)",
            "KL loss",
        ),
    ]

    for filename, train_column, validation_column, title, ylabel in specs:
        figure, axes = plt.subplots(
            len(histories), 1, figsize=(10.0, 3.1 * len(histories)), squeeze=False
        )
        for axis, (name, history) in zip(axes[:, 0], histories.items()):
            epochs = history["epoch"].to_numpy()
            axis.plot(
                epochs,
                history[train_column].to_numpy(),
                color="#1f77b4",
                linewidth=1.4,
                label="train",
            )
            axis.plot(
                epochs,
                history[validation_column].to_numpy(),
                color="#d62728",
                linewidth=1.4,
                label="validation (latent mean)",
            )
            best_rows = history.loc[history["is_best_epoch"]]
            if not best_rows.empty:
                # The final flagged row is the epoch with the lowest
                # validation total loss (every earlier flag was a running
                # minimum that was later improved upon).
                best_epoch = int(best_rows.iloc[-1]["epoch"])
                axis.axvline(
                    best_epoch,
                    color="#2ca02c",
                    linestyle="--",
                    linewidth=1.0,
                    alpha=0.8,
                    label=f"best epoch {best_epoch}",
                )
            axis.set_title(f"{title} - {_config_title(name, history)}")
            axis.set_xlabel("Epoch")
            axis.set_ylabel(ylabel)
            axis.legend(loc="best")
        figure.suptitle(title, fontsize=11)
        path = output_dir / filename
        _save(figure, path)
        paths.append(path)

    return paths


def plot_validation_distribution(scores: np.ndarray, path: Path, *, title_label: str = "Validation") -> Path:
    """Histogram and box plot of reconstruction scores."""

    values = np.asarray(scores, dtype=float)
    figure, (hist_axis, box_axis) = plt.subplots(
        2,
        1,
        figsize=(9.0, 6.0),
        gridspec_kw={"height_ratios": [3, 1]},
        sharex=False,
    )
    hist_axis.hist(values, bins=40, color="#4c72b0", alpha=0.85, edgecolor="white")
    hist_axis.axvline(
        float(values.mean()),
        color="#d62728",
        linestyle="--",
        linewidth=1.2,
        label=f"mean = {values.mean():.6g}",
    )
    hist_axis.axvline(
        float(np.median(values)),
        color="#2ca02c",
        linestyle=":",
        linewidth=1.6,
        label=f"median = {np.median(values):.6g}",
    )
    hist_axis.set_title(
        f"{title_label} anomaly score distribution "
        f"(n={len(values)}, stride-1 overlapping windows)"
    )
    hist_axis.set_ylabel("Window count")
    hist_axis.legend(loc="best")

    box_axis.boxplot(values, vert=False, widths=0.6, patch_artist=True)
    box_axis.set_xlabel(
        "Window anomaly score = mean squared reconstruction error (scaled units squared)"
    )
    box_axis.set_yticks([])
    _save(figure, path)
    return path


def plot_validation_over_time(frame: pd.DataFrame, path: Path, *, title_label: str = "Validation") -> Path:
    """Scatter of reconstruction scores against their endpoint timestamps."""

    timestamps = pd.to_datetime(frame["endpoint_timestamp"])
    scores = frame["anomaly_score"].to_numpy(dtype=float)
    figure, axis = plt.subplots(figsize=(11.0, 4.2))
    axis.scatter(timestamps, scores, s=14, color="#1f77b4", alpha=0.8)
    axis.set_title(
        f"{title_label} anomaly scores over time "
        "(scatter; each point is a 96-step window endpoint)"
    )
    axis.set_xlabel("Window endpoint timestamp")
    axis.set_ylabel("Reconstruction MSE (scaled units squared)")
    figure.autofmt_xdate()
    _save(figure, path)
    return path


def plot_feature_errors(
    frame: pd.DataFrame, path: Path, *, title_label: str = "Validation"
) -> Path:
    """Compare feature-wise reconstruction errors."""

    features = list(C.FEATURE_COLUMNS)
    matrix = frame[[f"feature_mse_{feature}" for feature in features]].to_numpy(
        dtype=float
    )
    means = matrix.mean(axis=0)
    stds = matrix.std(axis=0)
    medians = np.median(matrix, axis=0)

    figure, (bar_axis, box_axis) = plt.subplots(
        1, 2, figsize=(12.0, 4.6), gridspec_kw={"width_ratios": [1.1, 1.4]}
    )
    positions = np.arange(len(features))
    bar_axis.bar(
        positions,
        means,
        yerr=stds,
        capsize=4,
        color="#4c72b0",
        alpha=0.85,
        edgecolor="white",
    )
    bar_axis.scatter(
        positions,
        medians,
        color="#d62728",
        zorder=3,
        label="median",
    )
    bar_axis.set_xticks(positions, features, rotation=20, ha="right")
    bar_axis.set_ylabel("Feature reconstruction MSE (scaled units squared)")
    bar_axis.set_title("Mean feature error (error bars = population std)")
    bar_axis.legend(loc="best")

    # Matplotlib >= 3.9 renamed boxplot's ``labels`` to ``tick_labels``.
    try:
        box_axis.boxplot(
            [matrix[:, index] for index in range(len(features))],
            tick_labels=features,
            showfliers=False,
            patch_artist=True,
        )
    except TypeError:  # older Matplotlib
        box_axis.boxplot(
            [matrix[:, index] for index in range(len(features))],
            labels=features,
            showfliers=False,
            patch_artist=True,
        )
    box_axis.set_ylabel("Feature reconstruction MSE (scaled units squared)")
    box_axis.set_title("Per-window feature error distribution")
    box_axis.tick_params(axis="x", rotation=20)

    figure.suptitle(
        f"Feature-wise {title_label.lower()} reconstruction errors (scaled units; not physical units)",
        fontsize=11,
    )
    _save(figure, path)
    return path


# ---------------------------------------------------------------------------
# Phase 3 plots
# ---------------------------------------------------------------------------
def plot_score_distribution_with_thresholds(
    scores: np.ndarray, candidates: list[dict], path: Path
) -> Path:
    """Calibration score histogram with all six candidate thresholds marked."""

    values = np.asarray(scores, dtype=float)
    figure, axis = plt.subplots(figsize=(11.0, 5.0))
    axis.hist(values, bins=40, color="#4c72b0", alpha=0.85, edgecolor="white")
    colors = plt.cm.tab10(np.linspace(0, 1, len(candidates)))
    for candidate, color in zip(candidates, colors):
        axis.axvline(
            candidate["threshold_value"],
            color=color,
            linestyle="--",
            linewidth=1.3,
            label=f"{candidate['method']} = {candidate['threshold_value']:.4g}",
        )
    axis.set_title(
        "Calibration anomaly score distribution with candidate entry thresholds"
    )
    axis.set_xlabel("Window anomaly score = mean squared reconstruction error (scaled units squared)")
    axis.set_ylabel("Window count")
    axis.legend(loc="best", fontsize=8)
    _save(figure, path)
    return path


def plot_events_over_time(frame: pd.DataFrame, events: pd.DataFrame, policy, path: Path) -> Path:
    """Calibration scores with entry/exit thresholds and shaded event spans."""

    timestamps = pd.to_datetime(frame["endpoint_timestamp"])
    scores = frame["anomaly_score"].to_numpy(dtype=float)
    figure, axis = plt.subplots(figsize=(11.5, 4.6))
    axis.scatter(timestamps, scores, s=13, color="#1f77b4", alpha=0.8, label="score")
    axis.axhline(
        policy.entry_threshold,
        color="#d62728",
        linestyle="--",
        linewidth=1.3,
        label=f"entry threshold = {policy.entry_threshold:.4g}",
    )
    axis.axhline(
        policy.exit_threshold,
        color="#ff7f0e",
        linestyle=":",
        linewidth=1.3,
        label=f"exit threshold = {policy.exit_threshold:.4g}",
    )
    for _, event in events.iterrows():
        start = pd.Timestamp(event["event_start_timestamp"])
        end = pd.Timestamp(event["event_end_timestamp"])
        axis.axvspan(
            start,
            end,
            color="#d62728",
            alpha=0.15,
            label="confirmed event" if _ == 0 else None,
        )
        axis.annotate(
            event["event_id"],
            xy=(start, float(event["peak_anomaly_score"])),
            fontsize=8,
            color="#8b0000",
        )
    axis.set_title(
        "Calibration anomaly scores with confirmed events (temporal policy: "
        f"N_ENTER={policy.n_enter}, exit ratio={policy.exit_ratio}, N_EXIT={policy.n_exit})"
    )
    axis.set_xlabel("Window endpoint timestamp")
    axis.set_ylabel("Reconstruction MSE (scaled units squared)")
    axis.legend(loc="best", fontsize=8)
    figure.autofmt_xdate()
    _save(figure, path)
    return path


def plot_threshold_candidates(evaluations: list[dict], path: Path) -> Path:
    """Threshold values and exceedance rates for all candidates."""

    names = [e["method"] for e in evaluations]
    values = [e["threshold_value"] for e in evaluations]
    rates = [e["exceedance_rate_pct"] for e in evaluations]
    positions = np.arange(len(names))
    figure, (value_axis, rate_axis) = plt.subplots(2, 1, figsize=(10.0, 6.4))
    bars = value_axis.bar(positions, values, color="#4c72b0", alpha=0.85)
    for bar, value in zip(bars, values):
        value_axis.annotate(f"{value:.4g}", (bar.get_x() + bar.get_width() / 2, value), ha="center", va="bottom", fontsize=8)
    value_axis.set_xticks(positions, names, rotation=20, ha="right")
    value_axis.set_ylabel("Entry threshold (scaled units squared)")
    value_axis.set_title("Candidate entry thresholds (calibration scores)")

    rate_axis.bar(positions, rates, color="#ff7f0e", alpha=0.85)
    rate_axis.axhline(2.5, color="#2ca02c", linestyle="--", linewidth=1.2, label="neutral 2.5% target")
    rate_axis.set_xticks(positions, names, rotation=20, ha="right")
    rate_axis.set_ylabel("Calibration exceedance rate (%)")
    rate_axis.legend(loc="best", fontsize=8)
    figure.suptitle("Threshold candidate comparison", fontsize=11)
    _save(figure, path)
    return path


def plot_event_counts(evaluations: list[dict], path: Path) -> Path:
    """Confirmed events and events per endpoint-hour for all candidates."""

    names = [e["method"] for e in evaluations]
    counts = [e["confirmed_events"] for e in evaluations]
    rates = [e["events_per_endpoint_hour"] for e in evaluations]
    positions = np.arange(len(names))
    figure, axis = plt.subplots(figsize=(10.0, 4.6))
    axis.bar(positions, counts, color="#4c72b0", alpha=0.85, label="confirmed events")
    axis.set_xticks(positions, names, rotation=20, ha="right")
    axis.set_ylabel("Confirmed calibration events")
    axis2 = axis.twinx()
    axis2.plot(positions, rates, color="#d62728", marker="o", label="events per endpoint-hour")
    axis2.set_ylabel("Events per endpoint-hour")
    axis.set_title("Event count comparison across candidate thresholds")
    lines1, labels1 = axis.get_legend_handles_labels()
    lines2, labels2 = axis2.get_legend_handles_labels()
    axis.legend(lines1 + lines2, labels1 + labels2, loc="best", fontsize=8)
    _save(figure, path)
    return path


def plot_seasonal_feature_distributions(seasonal: dict, path: Path) -> Path:
    """Raw feature means per partition and monthly ATI/OTI profile."""

    splits = list(seasonal["splits"].keys())
    figure, (bar_axis, line_axis) = plt.subplots(1, 2, figsize=(12.5, 4.6))
    positions = np.arange(len(C.FEATURE_COLUMNS))
    width = 0.8 / len(splits)
    for index, split in enumerate(splits):
        means = [
            seasonal["splits"][split]["raw_feature_summary"][feature]["mean"]
            for feature in C.FEATURE_COLUMNS
        ]
        bar_axis.bar(positions + index * width, means, width, label=split, alpha=0.85)
    bar_axis.set_xticks(positions + width * (len(splits) - 1) / 2, C.FEATURE_COLUMNS, rotation=20, ha="right")
    bar_axis.set_ylabel("Raw mean (degC / A / V)")
    bar_axis.set_title("Raw feature means per partition")
    bar_axis.legend(loc="best", fontsize=8)

    for feature, color in (("ATI", "#1f77b4"), ("OTI", "#d62728")):
        months: list[tuple[str, float]] = []
        for split in splits:
            for entry in seasonal["splits"][split]["monthly_profile"]:
                months.append((entry["month"], entry[f"mean_{feature}"]))
        months = sorted(set(months))
        if months:
            line_axis.plot(
                [m for m, _ in months],
                [v for _, v in months],
                marker="o",
                color=color,
                label=f"mean {feature}",
            )
    line_axis.set_title("Monthly mean temperatures (chronological)")
    line_axis.set_ylabel("degC")
    line_axis.legend(loc="best", fontsize=8)
    line_axis.tick_params(axis="x", rotation=45)
    figure.suptitle("Seasonal distribution investigation (raw units)", fontsize=11)
    _save(figure, path)
    return path


def plot_partition_score_distributions(frames: dict, path: Path) -> Path:
    """Box plot of reconstruction scores per partition (reconstruction behaviour)."""

    figure, axis = plt.subplots(figsize=(9.0, 4.6))
    names = list(frames.keys())
    data = [
        frames[name]["anomaly_score"].to_numpy(dtype=float) for name in names
    ]
    axis.boxplot(data, tick_labels=names, showfliers=False, patch_artist=True)
    axis.set_ylabel("Reconstruction MSE (scaled units squared)")
    axis.set_title(
        "Reconstruction score distributions per partition (frozen model; descriptive)"
    )
    _save(figure, path)
    return path


def plot_ati_dominance(dominance: dict, path: Path) -> Path:
    """Feature error shares and ATI-dominant window share per partition."""

    splits = list(dominance["splits"].keys())
    figure, (share_axis, dom_axis) = plt.subplots(1, 2, figsize=(12.5, 4.6))
    positions = np.arange(len(C.FEATURE_COLUMNS))
    width = 0.8 / len(splits)
    for index, split in enumerate(splits):
        shares = [
            dominance["splits"][split]["feature_error_summary"][feature]["share_of_mean_total"]
            for feature in C.FEATURE_COLUMNS
        ]
        share_axis.bar(positions + index * width, shares, width, label=split, alpha=0.85)
    share_axis.set_xticks(positions + width * (len(splits) - 1) / 2, C.FEATURE_COLUMNS, rotation=20, ha="right")
    share_axis.set_ylabel("Share of mean total score")
    share_axis.set_title("Feature contribution to the total score")
    share_axis.legend(loc="best", fontsize=8)

    counts = [dominance["splits"][split]["ati_dominant_window_pct"] for split in splits]
    dom_axis.bar(splits, counts, color="#d62728", alpha=0.85)
    dom_axis.set_ylabel("Windows where ATI has the largest error (%)")
    dom_axis.set_title("ATI dominance per partition")
    figure.suptitle("ATI feature-dominance investigation", fontsize=11)
    _save(figure, path)
    return path


def plot_parameter_sensitivity(sweep: pd.DataFrame, path: Path) -> Path:
    """One-at-a-time parameter sensitivity of the temporal policy."""

    figure, axes = plt.subplots(1, 3, figsize=(13.5, 4.2), sharey=True)
    sweep_n_enter = sweep[sweep["sweep_parameter"] == "n_enter"]
    axes[0].plot(sweep_n_enter["sweep_value"], sweep_n_enter["confirmed_events"], marker="o", color="#1f77b4")
    axes[0].set_xlabel("N_ENTER (exit ratio 0.80, N_EXIT 3)")
    sweep_exit = sweep[sweep["sweep_parameter"] == "exit_ratio"]
    axes[1].plot(sweep_exit["sweep_value"], sweep_exit["confirmed_events"], marker="o", color="#d62728")
    axes[1].set_xlabel("Exit ratio (N_ENTER 9, N_EXIT 3)")
    sweep_n_exit = sweep[sweep["sweep_parameter"] == "n_exit"]
    axes[2].plot(sweep_n_exit["sweep_value"], sweep_n_exit["confirmed_events"], marker="o", color="#2ca02c")
    axes[2].set_xlabel("N_EXIT (N_ENTER 9, exit ratio 0.80)")
    for axis in axes:
        axis.set_ylabel("Confirmed calibration events")
        axis.set_xticks(axis.get_xticks())
    figure.suptitle("Temporal parameter sensitivity on calibration data", fontsize=11)
    _save(figure, path)
    return path


# ---------------------------------------------------------------------------
# Phase 3 plots
# ---------------------------------------------------------------------------
