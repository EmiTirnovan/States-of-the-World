"""Configuration for the relational database layer (Stage 2)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "states_of_the_world.db"
DEFAULT_DATASET_PATH = PROJECT_ROOT / "data" / "countries.json"


def default_database_url() -> str:
    """Resolve DATABASE_URL from environment or fall back to local SQLite file."""
    env_url = os.getenv("DATABASE_URL")
    if env_url:
        return env_url
    return f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"


@dataclass(frozen=True)
class DatabaseConfig:
    """Centralized settings for database engine creation and population."""

    database_url: str = field(default_factory=default_database_url)
    dataset_path: Path = field(default_factory=lambda: DEFAULT_DATASET_PATH)
    echo_sql: bool = False
    log_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "logs")
