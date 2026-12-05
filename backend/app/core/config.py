"""Centralised application configuration."""

import os
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_JWT_SECRET = "dev-only-gridguard-jwt-secret-change-me"


class Settings(BaseSettings):
    PROJECT_NAME: str = "GridGuard AI"
    VERSION: str = "1.0.0"
    API_V1_STR: str = "/api/v1"
    ENV: Literal["development", "test", "production"] = os.getenv("ENV", "development")

    # Database
    DATABASE_URL: str = os.getenv("DATABASE_URL", "sqlite:///./gridguard.db")

    # Security
    JWT_SECRET: str = os.getenv("JWT_SECRET", DEFAULT_JWT_SECRET)
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7
    AUTH_REQUIRED: bool = os.getenv("AUTH_REQUIRED", "false").lower() == "true"

    # External APIs
    WEATHER_API_KEY: str | None = os.getenv("WEATHER_API_KEY", "")

    # ML & simulation
    ML_MODE: Literal["auto", "mock", "production"] = os.getenv("ML_MODE", "auto").lower()
    SIMULATOR_ENABLED: bool = os.getenv("SIMULATOR_ENABLED", "true").lower() == "true"
    ML_ARTIFACT_DIR: str = os.getenv(
        "ML_ARTIFACT_DIR",
        str(REPO_ROOT / "ml" / "artifacts" / "transformer" / "lstm_vae"),
    )

    # Reports & demo data
    REPORTS_OUTPUT_DIR: str = os.getenv(
        "REPORTS_OUTPUT_DIR", str(REPO_ROOT / "reports" / "generated")
    )
    SEED_DEMO_DATA: bool = os.getenv("SEED_DEMO_DATA", "false").lower() == "true"

    CORS_ORIGINS: str = os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://localhost:3002",
    )

    model_config = SettingsConfigDict(case_sensitive=True, env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def _validate_production_secrets(self):
        if self.ENV == "production":
            if not self.JWT_SECRET or self.JWT_SECRET == DEFAULT_JWT_SECRET:
                raise ValueError("JWT_SECRET must be set to a strong value in production")
        return self


settings = Settings()
