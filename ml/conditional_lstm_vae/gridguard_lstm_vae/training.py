"""Training and deterministic evaluation for the LSTM-VAE configurations."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Any, Callable

import numpy as np
import pandas as pd
import torch
from torch.utils.data import DataLoader, TensorDataset

from . import config as C
from .model import LSTMVAE, seed_everything, vae_loss


@dataclass
class ConfigRun:
    """Outcome of one predefined configuration."""

    name: str
    architecture: dict[str, int]
    status: str = "failed"
    history: pd.DataFrame | None = None
    best_epoch: int | None = None
    best_validation_metrics: dict[str, float] | None = None
    best_train_metrics: dict[str, float] | None = None
    best_state_dict: dict[str, torch.Tensor] | None = None
    epochs_run: int = 0
    stopped_early: bool = False
    total_seconds: float = 0.0
    failure_reason: str | None = None
    notes: list[str] = field(default_factory=list)


def _as_float_tensor(windows: np.ndarray) -> torch.Tensor:
    array = np.ascontiguousarray(windows, dtype=np.float32)
    return torch.from_numpy(array)


def evaluate_losses(
    model: LSTMVAE,
    windows: np.ndarray,
    *,
    beta: float,
    batch_size: int,
    device: torch.device,
) -> dict[str, float]:
    """Deterministic validation loss using the latent mean (no sampling)."""

    model.eval()
    dataset = TensorDataset(_as_float_tensor(windows))
    loader = DataLoader(
        dataset,
        batch_size=batch_size,
        shuffle=False,
        num_workers=0,
        drop_last=False,
    )

    reconstruction_sum = 0.0
    kl_sum = 0.0
    total_windows = 0

    with torch.no_grad():
        for (batch,) in loader:
            batch = batch.to(device)
            reconstructed, mu, logvar = model(batch, sample=False)
            _, reconstruction_loss, kl_loss = vae_loss(
                reconstructed, batch, mu, logvar, beta
            )
            count = int(batch.size(0))
            reconstruction_sum += float(reconstruction_loss.item()) * count
            kl_sum += float(kl_loss.item()) * count
            total_windows += count

    if total_windows == 0:
        raise RuntimeError("Validation split is empty.")

    reconstruction_average = reconstruction_sum / total_windows
    kl_average = kl_sum / total_windows
    return {
        "reconstruction_loss": reconstruction_average,
        "kl_loss": kl_average,
        "total_loss": reconstruction_average + beta * kl_average,
        "windows": int(total_windows),
    }


def train_configuration(
    configuration: str,
    architecture: dict[str, int],
    train_windows: np.ndarray,
    validation_windows: np.ndarray,
    *,
    device: torch.device,
    beta: float = C.BETA,
    batch_size: int = C.BATCH_SIZE,
    learning_rate: float = C.LEARNING_RATE,
    max_epochs: int = C.MAX_EPOCHS,
    patience: int = C.EARLY_STOPPING_PATIENCE,
    seed: int = C.RANDOM_SEED,
    log: Callable[[str], None] | None = None,
) -> ConfigRun:
    """Train one configuration with validation-total-loss early stopping."""

    started = time.perf_counter()
    run = ConfigRun(name=configuration, architecture=dict(architecture))
    seed_everything(seed)

    model = LSTMVAE(
        input_dim=int(architecture["input_dim"]),
        hidden_size=int(architecture["hidden_size"]),
        latent_dim=int(architecture["latent_dim"]),
        window_length=int(architecture["window_length"]),
    ).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=learning_rate)

    generator = torch.Generator()
    generator.manual_seed(seed)
    train_loader = DataLoader(
        TensorDataset(_as_float_tensor(train_windows)),
        batch_size=batch_size,
        shuffle=True,
        generator=generator,
        num_workers=0,
        drop_last=False,
    )

    history_rows: list[dict[str, Any]] = []
    best_total = float("inf")
    best_epoch: int | None = None
    best_state: dict[str, torch.Tensor] | None = None
    best_validation: dict[str, float] | None = None
    best_train: dict[str, float] | None = None
    patience_counter = 0
    stopped_early = False

    try:
        for epoch in range(1, max_epochs + 1):
            epoch_started = time.perf_counter()
            model.train()
            reconstruction_sum = 0.0
            kl_sum = 0.0
            total_sum = 0.0
            total_windows = 0

            for (batch,) in train_loader:
                batch = batch.to(device)
                optimizer.zero_grad(set_to_none=True)
                reconstructed, mu, logvar = model(batch, sample=True)
                total_loss, reconstruction_loss, kl_loss = vae_loss(
                    reconstructed, batch, mu, logvar, beta
                )
                total_loss.backward()
                optimizer.step()

                count = int(batch.size(0))
                reconstruction_sum += float(reconstruction_loss.item()) * count
                kl_sum += float(kl_loss.item()) * count
                total_sum += float(total_loss.item()) * count
                total_windows += count

            if total_windows == 0:
                raise RuntimeError("Training split is empty.")

            train_reconstruction = reconstruction_sum / total_windows
            train_kl = kl_sum / total_windows
            train_total = total_sum / total_windows

            validation = evaluate_losses(
                model,
                validation_windows,
                beta=beta,
                batch_size=128,
                device=device,
            )
            epoch_seconds = time.perf_counter() - epoch_started

            values = (
                train_reconstruction,
                train_kl,
                train_total,
                validation["reconstruction_loss"],
                validation["kl_loss"],
                validation["total_loss"],
            )
            if not np.isfinite(np.asarray(values, dtype=float)).all():
                raise RuntimeError(
                    f"Non-finite loss at epoch {epoch}: {values}"
                )

            improved = validation["total_loss"] < best_total - 1e-12
            if improved:
                best_total = validation["total_loss"]
                best_epoch = epoch
                best_validation = dict(validation)
                best_train = {
                    "reconstruction_loss": train_reconstruction,
                    "kl_loss": train_kl,
                    "total_loss": train_total,
                }
                best_state = {
                    key: value.detach().cpu().clone()
                    for key, value in model.state_dict().items()
                }
                patience_counter = 0
            else:
                patience_counter += 1

            history_rows.append(
                {
                    "configuration": configuration,
                    "epoch": epoch,
                    "train_reconstruction_loss": train_reconstruction,
                    "train_kl_loss": train_kl,
                    "train_total_loss": train_total,
                    "validation_reconstruction_loss": validation[
                        "reconstruction_loss"
                    ],
                    "validation_kl_loss": validation["kl_loss"],
                    "validation_total_loss": validation["total_loss"],
                    "epoch_seconds": epoch_seconds,
                    "is_best_epoch": bool(improved),
                }
            )

            if log is not None and (
                epoch == 1 or improved or epoch % 10 == 0 or epoch == max_epochs
            ):
                marker = " *best" if improved else ""
                log(
                    f"  [{configuration}] epoch {epoch:3d}/{max_epochs} "
                    f"train={train_total:.6f} "
                    f"(recon={train_reconstruction:.6f}, kl={train_kl:.6f}) "
                    f"val={validation['total_loss']:.6f} "
                    f"(recon={validation['reconstruction_loss']:.6f}, "
                    f"kl={validation['kl_loss']:.6f}) "
                    f"{epoch_seconds:.2f}s{marker}"
                )

            if patience_counter >= patience:
                stopped_early = True
                if log is not None:
                    log(
                        f"  [{configuration}] early stopping after {epoch} epochs "
                        f"(no improvement for {patience} epochs)."
                    )
                break
    except Exception as exc:  # noqa: BLE001 - returned as a documented failure
        run.status = "failed"
        run.failure_reason = f"{type(exc).__name__}: {exc}"
        run.history = pd.DataFrame(history_rows) if history_rows else None
        run.epochs_run = len(history_rows)
        run.total_seconds = time.perf_counter() - started
        return run

    if best_state is None or best_epoch is None or best_validation is None:
        run.status = "failed"
        run.failure_reason = "Training finished without a finite validation loss."
        run.history = pd.DataFrame(history_rows)
        run.epochs_run = len(history_rows)
        run.total_seconds = time.perf_counter() - started
        return run

    run.status = "completed"
    run.history = pd.DataFrame(history_rows)
    run.best_epoch = int(best_epoch)
    run.best_validation_metrics = dict(best_validation)
    run.best_train_metrics = dict(best_train or {})
    run.best_state_dict = best_state
    run.epochs_run = len(history_rows)
    run.stopped_early = stopped_early
    run.total_seconds = time.perf_counter() - started
    return run
