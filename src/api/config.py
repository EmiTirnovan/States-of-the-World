"""Configuration for the FastAPI REST API layer."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from src.db.config import default_database_url


def _default_cors_origins() -> list[str]:
    raw = os.getenv("API_CORS_ORIGINS", "*")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


@dataclass(frozen=True)
class APIConfig:
    """Centralized FastAPI application settings."""

    title: str = "States of the World API"
    description: str = (
        "REST API providing structured geographic, demographic, and political data "
        "for all 195 sovereign states of the world."
    )
    version: str = "0.3.0"
    database_url: str = field(default_factory=default_database_url)
    cors_origins: list[str] = field(default_factory=_default_cors_origins)
    default_limit: int = 50
    max_limit: int = 200
