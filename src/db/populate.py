"""Idempotent database population and post-load integrity verification (Stage 2)."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Engine, func, select, text
from sqlalchemy.orm import Session, selectinload

from src.crawler.schemas import CountryDataset, CountryRecord
from src.db.config import DatabaseConfig
from src.db.models import (
    Country,
    Language,
    PoliticalSystem,
    Timezone,
    country_languages,
    country_neighbors,
    country_timezones,
)
from src.db.session import create_db_engine, create_session_factory, init_db, session_scope

logger = logging.getLogger(__name__)


@dataclass
class PopulationResult:
    """Counts summarizing an idempotent population run."""

    inserted_countries: int = 0
    updated_countries: int = 0
    unresolved_neighbors: list[tuple[str, str]] = field(default_factory=list)
    elapsed_seconds: float = 0.0


@dataclass
class DatabaseIntegrityReport:
    """Post-population verification summary for schema and data integrity."""

    total_countries: int
    total_political_systems: int
    total_languages: int
    total_timezones: int
    country_language_links: int
    country_timezone_links: int
    country_neighbor_links: int
    countries_without_neighbors: int
    missing_field_counts: dict[str, int]
    asymmetric_neighbor_pairs: int
    self_neighbor_rows: int
    foreign_keys_enabled: bool | None = None

    @property
    def is_healthy(self) -> bool:
        return (
            self.total_countries > 0
            and self.asymmetric_neighbor_pairs == 0
            and self.self_neighbor_rows == 0
            and (self.foreign_keys_enabled in (True, None))
        )


def configure_logging(log_dir: Path, level: str = "INFO") -> None:
    """Configure console + file logging for Stage 2 database operations."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "db_populate.log"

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


def load_dataset(dataset_path: Path) -> CountryDataset:
    """Read and validate Stage 1 JSON output using the Pydantic CountryDataset schema."""
    if not dataset_path.exists():
        raise FileNotFoundError(
            f"Dataset file not found: {dataset_path}. Run Stage 1 first (`python -m src.crawler`)."
        )
    raw_json = dataset_path.read_text(encoding="utf-8")
    return CountryDataset.model_validate_json(raw_json)


def _format_capital(capitals: list[str]) -> str | None:
    """Join multiple capitals with '; ' so commas inside names ('Washington, D.C.') stay intact."""
    cleaned = [c.strip() for c in capitals if c.strip()]
    return "; ".join(cleaned) if cleaned else None


def populate_session(
    session: Session,
    records: list[CountryRecord],
) -> PopulationResult:
    """Idempotently upsert all countries, lookup entities, and M:N relationships in a session."""
    started = time.perf_counter()
    result = PopulationResult()

    # Pre-load existing lookup tables into memory keyed by case-folded value.
    ps_cache: dict[str, PoliticalSystem] = {
        ps.name.casefold(): ps for ps in session.scalars(select(PoliticalSystem)).all()
    }
    lang_cache: dict[str, Language] = {
        lang.name.casefold(): lang for lang in session.scalars(select(Language)).all()
    }
    tz_cache: dict[str, Timezone] = {
        tz.utc_offset.casefold(): tz for tz in session.scalars(select(Timezone)).all()
    }
    country_cache: dict[str, Country] = {
        c.name.casefold(): c
        for c in session.scalars(
            select(Country).options(
                selectinload(Country.languages),
                selectinload(Country.timezones),
                selectinload(Country.neighbors),
            )
        ).all()
    }

    def get_or_create_political_system(name: str | None) -> PoliticalSystem | None:
        if not name:
            return None
        key = name.casefold()
        existing = ps_cache.get(key)
        if existing is not None:
            return existing
        ps = PoliticalSystem(name=name)
        session.add(ps)
        ps_cache[key] = ps
        return ps

    def get_or_create_language(name: str) -> Language:
        key = name.casefold()
        existing = lang_cache.get(key)
        if existing is not None:
            return existing
        lang = Language(name=name)
        session.add(lang)
        lang_cache[key] = lang
        return lang

    def get_or_create_timezone(utc_offset: str) -> Timezone:
        key = utc_offset.casefold()
        existing = tz_cache.get(key)
        if existing is not None:
            return existing
        tz = Timezone(utc_offset=utc_offset)
        session.add(tz)
        tz_cache[key] = tz
        return tz

    now_utc = datetime.now(timezone.utc)

    # --- Pass 1: Upsert countries, political systems, languages, and timezones ---
    for rec in records:
        key = rec.name.casefold()
        country = country_cache.get(key)
        if country is None:
            country = Country(
                name=rec.name,
                wikipedia_url=rec.wikipedia_url,
            )
            session.add(country)
            country_cache[key] = country
            result.inserted_countries += 1
        else:
            result.updated_countries += 1

        country.capital = _format_capital(rec.capital)
        country.population = rec.population
        country.density = rec.density
        country.area = rec.area
        country.wikipedia_url = rec.wikipedia_url
        country.political_system = get_or_create_political_system(rec.political_system)
        country.updated_at = now_utc

        # Replace M:N language & timezone lists cleanly (deduplicated).
        country.languages = [get_or_create_language(lang_name) for lang_name in rec.languages]
        country.timezones = [get_or_create_timezone(tz_offset) for tz_offset in rec.timezones]

    # Flush so every Country row has its primary key ID before building neighbor links.
    session.flush()

    # --- Pass 2: Build symmetric land-border neighbor graph ---
    symmetric_neighbors: dict[str, set[str]] = {c_key: set() for c_key in country_cache}
    for rec in records:
        src_key = rec.name.casefold()
        for neighbor_name in rec.neighbors:
            dst_key = neighbor_name.casefold()
            if dst_key == src_key:
                continue
            if dst_key not in country_cache:
                result.unresolved_neighbors.append((rec.name, neighbor_name))
                logger.warning(
                    "Skipping unresolved neighbor %r referenced by %r",
                    neighbor_name,
                    rec.name,
                )
                continue
            symmetric_neighbors[src_key].add(dst_key)
            symmetric_neighbors[dst_key].add(src_key)

    for src_key, neighbor_keys in symmetric_neighbors.items():
        country = country_cache[src_key]
        country.neighbors = sorted(
            (country_cache[dst_key] for dst_key in neighbor_keys),
            key=lambda c: c.name.casefold(),
        )

    session.flush()
    result.elapsed_seconds = time.perf_counter() - started
    return result


def verify_database(session: Session) -> DatabaseIntegrityReport:
    """Inspect table row counts, missing fields, and relational constraints."""
    total_countries = session.scalar(select(func.count(Country.id))) or 0
    total_ps = session.scalar(select(func.count(PoliticalSystem.id))) or 0
    total_langs = session.scalar(select(func.count(Language.id))) or 0
    total_tzs = session.scalar(select(func.count(Timezone.id))) or 0

    cl_links = session.scalar(select(func.count()).select_from(country_languages)) or 0
    ct_links = session.scalar(select(func.count()).select_from(country_timezones)) or 0
    cn_links = session.scalar(select(func.count()).select_from(country_neighbors)) or 0

    countries_with_neighbors = (
        session.scalar(
            select(func.count(func.distinct(country_neighbors.c.country_id)))
        )
        or 0
    )
    countries_without_neighbors = total_countries - countries_with_neighbors

    # Verify missing core fields directly in SQL.
    missing_counts = {
        "capital": session.scalar(select(func.count(Country.id)).where(Country.capital.is_(None))) or 0,
        "population": session.scalar(select(func.count(Country.id)).where(Country.population.is_(None))) or 0,
        "density": session.scalar(select(func.count(Country.id)).where(Country.density.is_(None))) or 0,
        "area": session.scalar(select(func.count(Country.id)).where(Country.area.is_(None))) or 0,
        "political_system": (
            session.scalar(
                select(func.count(Country.id)).where(Country.political_system_id.is_(None))
            )
            or 0
        ),
        "languages": total_countries
        - (session.scalar(select(func.count(func.distinct(country_languages.c.country_id)))) or 0),
        "timezones": total_countries
        - (session.scalar(select(func.count(func.distinct(country_timezones.c.country_id)))) or 0),
    }

    # Check neighbor symmetry: every (A, B) edge must have matching (B, A).
    asymmetric_pairs = (
        session.scalar(
            text(
                """
                SELECT COUNT(*)
                FROM country_neighbors cn1
                LEFT JOIN country_neighbors cn2
                  ON cn1.country_id = cn2.neighbor_id
                 AND cn1.neighbor_id = cn2.country_id
                WHERE cn2.country_id IS NULL
                """
            )
        )
        or 0
    )

    self_neighbors = (
        session.scalar(
            select(func.count())
            .select_from(country_neighbors)
            .where(country_neighbors.c.country_id == country_neighbors.c.neighbor_id)
        )
        or 0
    )

    fk_enabled: bool | None = None
    if session.bind is not None and session.bind.dialect.name == "sqlite":
        fk_val = session.scalar(text("PRAGMA foreign_keys"))
        fk_enabled = bool(fk_val)

    return DatabaseIntegrityReport(
        total_countries=total_countries,
        total_political_systems=total_ps,
        total_languages=total_langs,
        total_timezones=total_tzs,
        country_language_links=cl_links,
        country_timezone_links=ct_links,
        country_neighbor_links=cn_links,
        countries_without_neighbors=countries_without_neighbors,
        missing_field_counts=missing_counts,
        asymmetric_neighbor_pairs=asymmetric_pairs,
        self_neighbor_rows=self_neighbors,
        foreign_keys_enabled=fk_enabled,
    )


def populate_database(
    config: DatabaseConfig | None = None,
    *,
    reset: bool = False,
    engine: Engine | None = None,
) -> tuple[PopulationResult, DatabaseIntegrityReport]:
    """End-to-end Stage 2 pipeline: create schema -> load JSON -> upsert -> verify."""
    cfg = config or DatabaseConfig()
    dataset = load_dataset(cfg.dataset_path)

    owns_engine = engine is None
    db_engine = engine or create_db_engine(cfg.database_url, echo=cfg.echo_sql)
    try:
        init_db(db_engine, reset=reset)
        session_factory = create_session_factory(db_engine)
        with session_scope(session_factory) as session:
            pop_result = populate_session(session, dataset.countries)
        with session_scope(session_factory) as session:
            report = verify_database(session)
    finally:
        if owns_engine:
            db_engine.dispose()

    logger.info(
        "Database populated in %.2fs | inserted=%d | updated=%d | unresolved_neighbors=%d",
        pop_result.elapsed_seconds,
        pop_result.inserted_countries,
        pop_result.updated_countries,
        len(pop_result.unresolved_neighbors),
    )
    logger.info(
        "Integrity check | healthy=%s | countries=%d | political_systems=%d | languages=%d | "
        "timezones=%d | neighbor_links=%d | asymmetric=%d | fk_enabled=%s",
        report.is_healthy,
        report.total_countries,
        report.total_political_systems,
        report.total_languages,
        report.total_timezones,
        report.country_neighbor_links,
        report.asymmetric_neighbor_pairs,
        report.foreign_keys_enabled,
    )
    return pop_result, report


def _print_country_details(session: Session, country_name: str) -> int:
    stmt = (
        select(Country)
        .options(
            selectinload(Country.political_system),
            selectinload(Country.languages),
            selectinload(Country.timezones),
            selectinload(Country.neighbors),
        )
        .where(func.lower(Country.name) == country_name.strip().lower())
    )
    country = session.scalar(stmt)
    if country is None:
        print(f"Country not found in database: {country_name!r}")
        return 1

    print(f"\n=== {country.name} (id={country.id}) ===")
    print(f"  Capital:          {country.capitals_list}")
    print(f"  Population:       {country.population:,}" if country.population is not None else "  Population:       None")
    print(f"  Area (km²):       {country.area:,.2f}" if country.area is not None else "  Area (km²):       None")
    print(f"  Density (/km²):   {country.density:,.2f}" if country.density is not None else "  Density (/km²):   None")
    print(f"  Political system: {country.political_system.name if country.political_system else None}")
    print(f"  Languages:        {[l.name for l in country.languages]}")
    print(f"  Timezones:        {[t.utc_offset for t in country.timezones]}")
    print(f"  Neighbors ({len(country.neighbors)}):    {[n.name for n in country.neighbors]}")
    print(f"  Wikipedia URL:    {country.wikipedia_url}")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m src.db",
        description="Stage 2: Create relational schema, populate database from Stage 1 JSON, and verify integrity.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="Path to normalized Stage 1 JSON file (default: data/countries.json).",
    )
    parser.add_argument(
        "--db-url",
        default=None,
        help="SQLAlchemy database URL (default: sqlite:///data/states_of_the_world.db).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Drop and recreate all tables before populating.",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Skip population and only print integrity metrics for the existing database.",
    )
    parser.add_argument(
        "--show-country",
        default=None,
        help="Display full relational record for a given country name (e.g. --show-country Romania).",
    )
    parser.add_argument(
        "--echo-sql",
        action="store_true",
        help="Print generated SQL statements for debugging.",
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
    default_cfg = DatabaseConfig()
    cfg = DatabaseConfig(
        database_url=args.db_url or default_cfg.database_url,
        dataset_path=args.input or default_cfg.dataset_path,
        echo_sql=args.echo_sql,
    )
    configure_logging(cfg.log_dir, level=args.log_level)

    engine = create_db_engine(cfg.database_url, echo=cfg.echo_sql)
    try:
        if args.verify_only or args.show_country:
            session_factory = create_session_factory(engine)
            with session_scope(session_factory) as session:
                if args.show_country:
                    return _print_country_details(session, args.show_country)
                report = verify_database(session)
                print(report)
                return 0 if report.is_healthy else 1

        _, report = populate_database(cfg, reset=args.reset, engine=engine)
        return 0 if report.is_healthy else 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
