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


def plot_validation_distribution(scores: np.ndarray, path: Path) -> Path:
    """Histogram and box plot of validation scores."""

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
        "Validation anomaly score distribution "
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


def plot_validation_over_time(frame: pd.DataFrame, path: Path) -> Path:
    """Scatter of validation scores against their endpoint timestamps."""

    timestamps = pd.to_datetime(frame["endpoint_timestamp"])
    scores = frame["anomaly_score"].to_numpy(dtype=float)
    figure, axis = plt.subplots(figsize=(11.0, 4.2))
    axis.scatter(timestamps, scores, s=14, color="#1f77b4", alpha=0.8)
    axis.set_title(
        "Validation anomaly scores over time "
        "(scatter; each point is a 96-step window endpoint)"
    )
    axis.set_xlabel("Window endpoint timestamp")
    axis.set_ylabel("Reconstruction MSE (scaled units squared)")
    figure.autofmt_xdate()
    _save(figure, path)
    return path


def plot_feature_errors(
    frame: pd.DataFrame, path: Path
) -> Path:
    """Compare feature-wise reconstruction errors on validation windows."""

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
        "Feature-wise validation reconstruction errors (scaled units; not physical units)",
        fontsize=11,
    )
    _save(figure, path)
    return path
