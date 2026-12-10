"""Unit and integration tests for Stage 2 relational schema, constraints, and population."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import Engine, func, insert, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from src.crawler.schemas import CountryRecord
from src.db.config import DEFAULT_DATASET_PATH, DatabaseConfig
from src.db.models import (
    Country,
    Language,
    PoliticalSystem,
    Timezone,
    country_languages,
    country_neighbors,
    country_timezones,
)
from src.db.populate import populate_database, populate_session, verify_database
from src.db.session import create_db_engine, create_session_factory, init_db, session_scope


@pytest.fixture()
def memory_engine() -> Engine:
    engine = create_db_engine("sqlite:///:memory:")
    init_db(engine)
    yield engine
    engine.dispose()


@pytest.fixture()
def db_session(memory_engine: Engine) -> Session:
    factory = create_session_factory(memory_engine)
    session = factory()
    try:
        yield session
    finally:
        session.close()


class TestSchemaConstraints:
    def test_sqlite_foreign_keys_pragma_is_enabled(self, db_session: Session) -> None:
        assert db_session.scalar(text("PRAGMA foreign_keys")) == 1

    def test_unique_country_name_constraint(self, db_session: Session) -> None:
        db_session.add(Country(name="Romania", wikipedia_url="https://en.wikipedia.org/wiki/Romania"))
        db_session.commit()

        db_session.add(Country(name="Romania", wikipedia_url="https://en.wikipedia.org/wiki/Romania_2"))
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

    def test_check_constraints_reject_invalid_numeric_values(self, db_session: Session) -> None:
        db_session.add(
            Country(
                name="BadPop",
                population=-5,
                wikipedia_url="https://en.wikipedia.org/wiki/BadPop",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        db_session.add(
            Country(
                name="BadArea",
                area=0.0,
                wikipedia_url="https://en.wikipedia.org/wiki/BadArea",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        db_session.add(
            Country(
                name="BadDensity",
                density=-1.5,
                wikipedia_url="https://en.wikipedia.org/wiki/BadDensity",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

    def test_timezone_utc_prefix_check_constraint(self, db_session: Session) -> None:
        db_session.add(Timezone(utc_offset="EST-05:00"))
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

    def test_no_self_neighbor_check_constraint(self, db_session: Session) -> None:
        country = Country(name="Romania", wikipedia_url="https://en.wikipedia.org/wiki/Romania")
        db_session.add(country)
        db_session.commit()

        with pytest.raises(IntegrityError):
            db_session.execute(
                insert(country_neighbors).values(country_id=country.id, neighbor_id=country.id)
            )
            db_session.commit()
        db_session.rollback()

    def test_foreign_key_rejection_and_cascade_delete(self, db_session: Session) -> None:
        # Invalid foreign key in country.political_system_id must fail.
        db_session.add(
            Country(
                name="OrphanPS",
                political_system_id=99999,
                wikipedia_url="https://en.wikipedia.org/wiki/OrphanPS",
            )
        )
        with pytest.raises(IntegrityError):
            db_session.commit()
        db_session.rollback()

        # Deleting a country cascades to pivot tables, while deleting a PoliticalSystem sets NULL.
        ps = PoliticalSystem(name="Republic")
        lang = Language(name="Romanian")
        tz = Timezone(utc_offset="UTC+02:00")
        c1 = Country(
            name="Romania",
            political_system=ps,
            languages=[lang],
            timezones=[tz],
            wikipedia_url="https://en.wikipedia.org/wiki/Romania",
        )
        c2 = Country(
            name="Bulgaria",
            political_system=ps,
            wikipedia_url="https://en.wikipedia.org/wiki/Bulgaria",
        )
        c1.neighbors = [c2]
        c2.neighbors = [c1]
        db_session.add_all([ps, lang, tz, c1, c2])
        db_session.commit()

        # Deleting PoliticalSystem sets political_system_id to NULL via ON DELETE SET NULL.
        db_session.execute(text("DELETE FROM political_systems WHERE id = :id"), {"id": ps.id})
        db_session.commit()
        db_session.expire_all()
        assert db_session.get(Country, c2.id).political_system_id is None

        # Deleting Country c1 cascades and cleans up all pivot table rows referencing c1.
        db_session.execute(text("DELETE FROM countries WHERE id = :id"), {"id": c1.id})
        db_session.commit()
        assert db_session.scalar(select(func.count()).select_from(country_languages)) == 0
        assert db_session.scalar(select(func.count()).select_from(country_timezones)) == 0
        assert db_session.scalar(select(func.count()).select_from(country_neighbors)) == 0


class TestPopulationAndIdempotency:
    def _sample_records(self) -> list[CountryRecord]:
        return [
            CountryRecord(
                name="Romania",
                capital=["Bucharest"],
                population=19_000_000,
                area=238_397.0,
                density=79.7,
                neighbors=["Bulgaria", "UnknownLand"],
                languages=["Romanian"],
                timezones=["UTC+02:00"],
                political_system="Unitary semi-presidential republic",
                wikipedia_url="https://en.wikipedia.org/wiki/Romania",
            ),
            CountryRecord(
                name="Bulgaria",
                capital=["Sofia"],
                population=6_400_000,
                area=110_994.0,
                density=57.66,
                neighbors=[],  # Intentionally omitted to verify symmetry enforcement
                languages=["Bulgarian"],
                timezones=["UTC+02:00"],
                political_system="Unitary parliamentary republic",
                wikipedia_url="https://en.wikipedia.org/wiki/Bulgaria",
            ),
            CountryRecord(
                name="United States",
                capital=["Washington, D.C."],
                population=341_000_000,
                area=9_833_520.0,
                density=34.68,
                neighbors=[],
                languages=["English"],
                timezones=["UTC-08:00", "UTC-05:00"],
                political_system="Federal presidential republic",
                wikipedia_url="https://en.wikipedia.org/wiki/United_States",
            ),
            CountryRecord(
                name="South Africa",
                capital=["Pretoria", "Cape Town", "Bloemfontein"],
                population=63_000_000,
                area=1_221_037.0,
                density=51.6,
                neighbors=[],
                languages=["English", "Zulu"],
                timezones=["UTC+02:00"],
                political_system="Unitary parliamentary republic",
                wikipedia_url="https://en.wikipedia.org/wiki/South_Africa",
            ),
        ]

    def test_populate_is_idempotent_and_enforces_neighbor_symmetry(
        self, memory_engine: Engine
    ) -> None:
        factory = create_session_factory(memory_engine)
        records = self._sample_records()

        with session_scope(factory) as session:
            first = populate_session(session, records)
            assert first.inserted_countries == 4
            assert first.updated_countries == 0
            assert first.unresolved_neighbors == [("Romania", "UnknownLand")]

        # Re-run with updated Romania population to verify idempotent upsert (no duplicates).
        updated_records = self._sample_records()
        updated_records[0] = updated_records[0].model_copy(update={"population": 19_041_322})

        with session_scope(factory) as session:
            second = populate_session(session, updated_records)
            assert second.inserted_countries == 0
            assert second.updated_countries == 4

        with session_scope(factory) as session:
            report = verify_database(session)
            assert report.is_healthy is True
            assert report.total_countries == 4
            assert report.total_political_systems == 3  # Bulgaria & South Africa share one
            assert report.total_languages == 4  # Romanian, Bulgarian, English, Zulu
            assert report.total_timezones == 3  # UTC-08:00, UTC-05:00, UTC+02:00
            assert report.country_neighbor_links == 2  # Romania <-> Bulgaria (symmetric)
            assert report.asymmetric_neighbor_pairs == 0
            assert report.self_neighbor_rows == 0

            romania = session.scalar(
                select(Country)
                .options(selectinload(Country.neighbors))
                .where(Country.name == "Romania")
            )
            bulgaria = session.scalar(
                select(Country)
                .options(selectinload(Country.neighbors))
                .where(Country.name == "Bulgaria")
            )
            usa = session.scalar(select(Country).where(Country.name == "United States"))
            sa = session.scalar(select(Country).where(Country.name == "South Africa"))

            assert romania is not None and romania.population == 19_041_322
            assert [n.name for n in romania.neighbors] == ["Bulgaria"]
            assert bulgaria is not None and [n.name for n in bulgaria.neighbors] == ["Romania"]
            assert usa is not None and usa.capitals_list == ["Washington, D.C."]
            assert sa is not None and sa.capitals_list == ["Pretoria", "Cape Town", "Bloemfontein"]


@pytest.mark.skipif(
    not DEFAULT_DATASET_PATH.exists(),
    reason="Stage 1 dataset data/countries.json not present",
)
def test_full_dataset_population_end_to_end(tmp_path: Path) -> None:
    db_file = tmp_path / "full_test.db"
    cfg = DatabaseConfig(
        database_url=f"sqlite:///{db_file.as_posix()}",
        dataset_path=DEFAULT_DATASET_PATH,
    )

    pop_result, report = populate_database(cfg, reset=True)
    assert pop_result.inserted_countries == 195
    assert pop_result.unresolved_neighbors == []
    assert report.is_healthy is True
    assert report.total_countries == 195
    assert report.asymmetric_neighbor_pairs == 0
    assert report.self_neighbor_rows == 0
    assert report.foreign_keys_enabled is True
    assert all(count == 0 for count in report.missing_field_counts.values())

    # Second run must update all 195 without creating any duplicate rows.
    pop_result_2, report_2 = populate_database(cfg, reset=False)
    assert pop_result_2.inserted_countries == 0
    assert pop_result_2.updated_countries == 195
    assert report_2.total_countries == 195
    assert report_2.country_neighbor_links == report.country_neighbor_links
