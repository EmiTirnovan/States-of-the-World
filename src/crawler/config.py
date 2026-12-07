"""Configuration for the Wikipedia country crawler."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class CrawlerConfig:
    """Centralized settings for Stage 1 crawling and data extraction."""

    base_url: str = "https://en.wikipedia.org"
    sovereign_states_url: str = "https://en.wikipedia.org/wiki/List_of_sovereign_states"
    land_borders_url: str = (
        "https://en.wikipedia.org/wiki/List_of_countries_and_territories_by_land_borders"
    )
    user_agent: str = (
        "StatesOfTheWorldCrawler/1.0 "
        "(https://github.com/EmiTirnovan/States-of-the-World; academic Python project)"
    )
    timeout_seconds: float = 20.0
    max_retries: int = 3
    backoff_factor: float = 1.0
    request_delay_seconds: float = 0.15
    use_cache: bool = True
    refresh_cache: bool = False
    cache_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "cache" / "html")
    output_path: Path = field(default_factory=lambda: PROJECT_ROOT / "data" / "countries.json")
    log_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "logs")
