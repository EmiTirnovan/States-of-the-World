"""Stage 3 & 4: FastAPI REST API for States of the World."""

from src.api.app import app, create_app
from src.api.config import APIConfig

__all__ = ["APIConfig", "app", "create_app"]
