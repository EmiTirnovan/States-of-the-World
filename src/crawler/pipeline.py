"""Orchestrator and CLI for Stage 1 Wikipedia country crawling and normalization."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from src.crawler.client import WikipediaClient, WikipediaFetchError
from src.crawler.config import CrawlerConfig
from src.crawler.discovery import extract_land_borders, extract_sovereign_states
from src.crawler.parser import parse_country_page
from src.crawler.schemas import CountryDataset, CountryLink, CountryRecord, CrawlMetadata

logger = logging.getLogger(__name__)


def configure_logging(log_dir: Path, level: str = "INFO") -> None:
    """Configure structured console + file logging for the crawler."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "crawler.log"

    numeric_level = getattr(logging, level.upper(), logging.INFO)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(numeric_level)
    root.handlers.clear()

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root.addHandler(console_handler)

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    # Silence noisy HTTP client wire logs at INFO level.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def compute_missing_field_counts(records: list[CountryRecord]) -> dict[str, int]:
    """Count missing/empty values per required attribute for data quality reporting."""
    fields = (
        "capital",
        "population",
        "density",
        "area",
        "neighbors",
        "languages",
        "timezones",
        "political_system",
    )
    counts: dict[str, int] = {f: 0 for f in fields}
    for rec in records:
        if not rec.capital:
            counts["capital"] += 1
        if rec.population is None:
            counts["population"] += 1
        if rec.density is None:
            counts["density"] += 1
        if rec.area is None:
            counts["area"] += 1
        if not rec.neighbors:
            counts["neighbors"] += 1
        if not rec.languages:
            counts["languages"] += 1
        if not rec.timezones:
            counts["timezones"] += 1
        if not rec.political_system:
            counts["political_system"] += 1
    return counts


def _write_dataset_atomically(dataset: CountryDataset, output_path: Path) -> None:
    """Write validated JSON atomically via a temporary file to prevent partial writes."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp_path.write_text(dataset.model_dump_json(indent=2), encoding="utf-8")
    tmp_path.replace(output_path)


def run_crawl(
    config: CrawlerConfig | None = None,
    *,
    limit: int | None = None,
    country_filter: list[str] | None = None,
    save_output: bool = True,
) -> CountryDataset:
    """Execute the full Stage 1 pipeline: discover -> fetch -> parse -> validate -> export."""
    cfg = config or CrawlerConfig()
    started = time.perf_counter()

    with WikipediaClient(cfg) as client:
        logger.info("Fetching sovereign states list from %s", cfg.sovereign_states_url)
        sovereign_html = client.fetch_html(cfg.sovereign_states_url)
        all_countries: list[CountryLink] = extract_sovereign_states(sovereign_html, cfg.base_url)

        logger.info("Fetching land borders table from %s", cfg.land_borders_url)
        borders_html = client.fetch_html(cfg.land_borders_url)
        neighbors_map = extract_land_borders(borders_html, all_countries, cfg.base_url)

        targets = all_countries
        if country_filter:
            wanted = {c.strip().casefold() for c in country_filter}
            targets = [c for c in all_countries if c.name.casefold() in wanted]
            logger.info("Filtered target list to %d countries: %s", len(targets), [c.name for c in targets])
        elif limit is not None:
            targets = all_countries[:limit]
            logger.info("Limiting crawl to first %d countries.", len(targets))

        records: list[CountryRecord] = []
        failed: list[str] = []

        for idx, country in enumerate(targets, start=1):
            try:
                html = client.fetch_html(country.url)
                record = parse_country_page(
                    html=html,
                    name=country.name,
                    url=country.url,
                    neighbors=neighbors_map.get(country.name, []),
                )
                records.append(record)
                if idx % 25 == 0 or idx == len(targets):
                    logger.info("Progress: %d/%d countries processed.", idx, len(targets))
            except (WikipediaFetchError, ValueError) as exc:
                logger.error("Failed processing %s (%s): %s", country.name, country.url, exc)
                failed.append(country.name)

    missing_counts = compute_missing_field_counts(records)
    dataset = CountryDataset(
        metadata=CrawlMetadata(
            source=cfg.sovereign_states_url,
            total_countries=len(records),
            failed_countries=failed,
            missing_field_counts=missing_counts,
        ),
        countries=records,
    )

    if save_output:
        _write_dataset_atomically(dataset, cfg.output_path)
        logger.info("Saved normalized dataset to %s", cfg.output_path)

    elapsed = time.perf_counter() - started
    logger.info(
        "Crawl complete in %.1fs | total=%d | failed=%d | missing=%s",
        elapsed,
        len(records),
        len(failed),
        missing_counts,
    )
    return dataset


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.crawler",
        description="Stage 1: Crawl and normalize country information from Wikipedia.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Only crawl the first N sovereign states (useful for quick smoke tests).",
    )
    parser.add_argument(
        "--countries",
        nargs="+",
        default=None,
        help="Crawl specific countries by name (e.g. --countries Romania France Japan).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Custom JSON output path (default: data/countries.json).",
    )
    parser.add_argument(
        "--refresh-cache",
        action="store_true",
        help="Ignore cached HTML pages and re-download fresh copies from Wikipedia.",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable local HTML caching completely.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.15,
        help="Delay in seconds between live Wikipedia HTTP requests (default: 0.15).",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        help="Logging verbosity level (default: INFO).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    default_cfg = CrawlerConfig()
    cfg = CrawlerConfig(
        output_path=args.output or default_cfg.output_path,
        refresh_cache=args.refresh_cache,
        use_cache=not args.no_cache,
        request_delay_seconds=args.delay,
    )
    configure_logging(cfg.log_dir, level=args.log_level)

    dataset = run_crawl(cfg, limit=args.limit, country_filter=args.countries)
    if dataset.metadata.failed_countries:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
