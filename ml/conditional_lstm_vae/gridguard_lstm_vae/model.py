"""LSTM Variational Autoencoder used by GridGuard Phase 2.

The architecture is deliberately small and identical across the three
predefined configurations; only ``hidden_size`` and ``latent_dim`` change.
Training samples the latent vector, while validation and inference use the
latent mean so that reconstruction scores are deterministic.
"""

from __future__ import annotations

import os
import random
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn
import torch.nn.functional as F

from . import config as C


class LSTMVAE(nn.Module):
    """Sequence-to-sequence LSTM VAE for 96 x 5 windows."""

    def __init__(
        self,
        input_dim: int = C.N_FEATURES,
        hidden_size: int = 64,
        latent_dim: int = 16,
        window_length: int = C.WINDOW_LENGTH,
    ) -> None:
        super().__init__()
        self.input_dim = int(input_dim)
        self.hidden_size = int(hidden_size)
        self.latent_dim = int(latent_dim)
        self.window_length = int(window_length)

        self.encoder = nn.LSTM(
            input_size=self.input_dim,
            hidden_size=self.hidden_size,
            batch_first=True,
        )
        self.fc_mu = nn.Linear(self.hidden_size, self.latent_dim)
        self.fc_logvar = nn.Linear(self.hidden_size, self.latent_dim)

        self.decoder = nn.LSTM(
            input_size=self.latent_dim,
            hidden_size=self.hidden_size,
            batch_first=True,
        )
        self.output_layer = nn.Linear(self.hidden_size, self.input_dim)

    def encode(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        _, (hidden, _) = self.encoder(x)
        representation = hidden[-1]
        return self.fc_mu(representation), self.fc_logvar(representation)

    @staticmethod
    def reparameterize(mu: torch.Tensor, logvar: torch.Tensor) -> torch.Tensor:
        std = torch.exp(0.5 * logvar)
        epsilon = torch.randn_like(std)
        return mu + epsilon * std

    def decode(self, z: torch.Tensor) -> torch.Tensor:
        repeated = z.unsqueeze(1).repeat(1, self.window_length, 1)
        decoded, _ = self.decoder(repeated)
        return self.output_layer(decoded)

    def forward(
        self, x: torch.Tensor, sample: bool = True
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        mu, logvar = self.encode(x)
        z = self.reparameterize(mu, logvar) if sample else mu
        return self.decode(z), mu, logvar


def vae_loss(
    reconstructed: torch.Tensor,
    original: torch.Tensor,
    mu: torch.Tensor,
    logvar: torch.Tensor,
    beta: float = C.BETA,
) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
    """Return (total, reconstruction, KL) with the specified mean reductions."""

    reconstruction_loss = F.mse_loss(reconstructed, original, reduction="mean")
    kl_loss = -0.5 * torch.mean(
        1.0 + logvar - mu.pow(2) - logvar.exp()
    )
    total_loss = reconstruction_loss + beta * kl_loss
    return total_loss, reconstruction_loss, kl_loss


def architecture_from_config(configuration: str) -> dict[str, int]:
    entry = C.MODEL_CONFIGS[configuration]
    return {
        "input_dim": C.N_FEATURES,
        "hidden_size": int(entry["hidden_size"]),
        "latent_dim": int(entry["latent_dim"]),
        "window_length": C.WINDOW_LENGTH,
    }


def build_model(architecture: dict[str, Any]) -> LSTMVAE:
    return LSTMVAE(
        input_dim=int(architecture["input_dim"]),
        hidden_size=int(architecture["hidden_size"]),
        latent_dim=int(architecture["latent_dim"]),
        window_length=int(architecture["window_length"]),
    )


def resolve_device(preference: str = "auto") -> torch.device:
    if preference == "cpu":
        return torch.device("cpu")
    if preference == "cuda":
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA was requested but is not available.")
        return torch.device("cuda")
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def seed_everything(seed: int = C.RANDOM_SEED) -> None:
    """Set every reproducibility control that is relevant on CPU or CUDA."""

    os.environ["PYTHONHASHSEED"] = str(seed)
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False
    try:
        torch.use_deterministic_algorithms(True, warn_only=True)
    except Exception:  # pragma: no cover - very old torch fallback
        pass


def save_checkpoint(
    path: Path,
    model: LSTMVAE,
    metadata: dict[str, Any],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "state_dict": {
            key: value.detach().cpu() for key, value in model.state_dict().items()
        },
        **metadata,
    }
    torch.save(payload, path)


def load_model_from_checkpoint(
    path: Path, device: torch.device | str = "cpu"
) -> tuple[LSTMVAE, dict[str, Any]]:
    payload = torch.load(path, map_location=device, weights_only=False)
    if "state_dict" not in payload or "architecture" not in payload:
        raise RuntimeError(
            f"{path} is not a GridGuard LSTM-VAE checkpoint "
            "(missing state_dict or architecture)."
        )
    model = build_model(payload["architecture"])
    model.load_state_dict(payload["state_dict"])
    model.to(device)
    model.eval()
    return model, payload
