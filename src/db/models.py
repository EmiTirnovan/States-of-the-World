"""Normalized 3NF SQLAlchemy 2.0 relational schema for States of the World."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Deterministic constraint naming convention (best practice for migrations & clarity).
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base class for all ORM models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# --- Many-to-Many Association Tables ---

country_languages = Table(
    "country_languages",
    Base.metadata,
    Column(
        "country_id",
        Integer,
        ForeignKey("countries.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "language_id",
        Integer,
        ForeignKey("languages.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)

country_timezones = Table(
    "country_timezones",
    Base.metadata,
    Column(
        "country_id",
        Integer,
        ForeignKey("countries.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "timezone_id",
        Integer,
        ForeignKey("timezones.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)

country_neighbors = Table(
    "country_neighbors",
    Base.metadata,
    Column(
        "country_id",
        Integer,
        ForeignKey("countries.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "neighbor_id",
        Integer,
        ForeignKey("countries.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    CheckConstraint("country_id != neighbor_id", name="no_self_neighbor"),
)


# --- Normalized Entity Tables ---


class PoliticalSystem(Base):
    """Lookup table for normalized government / political systems."""

    __tablename__ = "political_systems"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)

    countries: Mapped[list[Country]] = relationship(
        back_populates="political_system",
        order_by="Country.name",
    )

    def __repr__(self) -> str:
        return f"PoliticalSystem(id={self.id!r}, name={self.name!r})"


class Language(Base):
    """Lookup table for official and national languages."""

    __tablename__ = "languages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)

    countries: Mapped[list[Country]] = relationship(
        secondary=country_languages,
        back_populates="languages",
        order_by="Country.name",
    )

    def __repr__(self) -> str:
        return f"Language(id={self.id!r}, name={self.name!r})"


class Timezone(Base):
    """Lookup table for normalized UTC offsets (e.g., UTC+02:00, UTC-05:00)."""

    __tablename__ = "timezones"
    __table_args__ = (
        CheckConstraint("utc_offset LIKE 'UTC%'", name="valid_utc_prefix"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    utc_offset: Mapped[str] = mapped_column(String(16), unique=True, nullable=False)

    countries: Mapped[list[Country]] = relationship(
        secondary=country_timezones,
        back_populates="timezones",
        order_by="Country.name",
    )

    def __repr__(self) -> str:
        return f"Timezone(id={self.id!r}, utc_offset={self.utc_offset!r})"


class Country(Base):
    """Core sovereign state entity with demographic and geographic attributes."""

    __tablename__ = "countries"
    __table_args__ = (
        CheckConstraint("population IS NULL OR population >= 0", name="non_negative_population"),
        CheckConstraint("density IS NULL OR density >= 0", name="non_negative_density"),
        CheckConstraint("area IS NULL OR area > 0", name="positive_area"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(150), unique=True, nullable=False)
    capital: Mapped[str | None] = mapped_column(String(255), nullable=True)
    population: Mapped[int | None] = mapped_column(Integer, nullable=True)
    density: Mapped[float | None] = mapped_column(Float, nullable=True)
    area: Mapped[float | None] = mapped_column(Float, nullable=True)
    political_system_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("political_systems.id", ondelete="SET NULL"),
        nullable=True,
    )
    wikipedia_url: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    political_system: Mapped[PoliticalSystem | None] = relationship(back_populates="countries")
    languages: Mapped[list[Language]] = relationship(
        secondary=country_languages,
        back_populates="countries",
        order_by="Language.name",
    )
    timezones: Mapped[list[Timezone]] = relationship(
        secondary=country_timezones,
        back_populates="countries",
        order_by="Timezone.utc_offset",
    )
    neighbors: Mapped[list[Country]] = relationship(
        secondary=country_neighbors,
        primaryjoin=id == country_neighbors.c.country_id,
        secondaryjoin=id == country_neighbors.c.neighbor_id,
        order_by="Country.name",
    )

    @property
    def capitals_list(self) -> list[str]:
        """Return capitals as a clean list (preserving commas such as 'Washington, D.C.')."""
        if not self.capital:
            return []
        return [part.strip() for part in self.capital.split(";") if part.strip()]

    def __repr__(self) -> str:
        return f"Country(id={self.id!r}, name={self.name!r}, population={self.population!r})"
