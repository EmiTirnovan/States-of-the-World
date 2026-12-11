"""Pydantic v2 response schemas for the States of the World REST API."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from src.db.models import Country


class HealthResponse(BaseModel):
    """Health check payload reporting API and database status."""

    status: str = Field(examples=["ok"])
    database: str = Field(examples=["connected"])
    total_countries: int = Field(ge=0, examples=[195])


class CountryResponse(BaseModel):
    """Structured JSON representation of a sovereign state."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    capital: list[str]
    population: int | None
    density: float | None
    area: float | None
    political_system: str | None
    languages: list[str]
    timezones: list[str]
    neighbors: list[str]
    wikipedia_url: str
    updated_at: datetime

    @classmethod
    def from_orm_country(cls, country: Country) -> CountryResponse:
        return cls(
            id=country.id,
            name=country.name,
            capital=country.capitals_list,
            population=country.population,
            density=country.density,
            area=country.area,
            political_system=country.political_system.name if country.political_system else None,
            languages=[lang.name for lang in country.languages],
            timezones=[tz.utc_offset for tz in country.timezones],
            neighbors=[neighbor.name for neighbor in country.neighbors],
            wikipedia_url=country.wikipedia_url,
            updated_at=country.updated_at,
        )


class CountryListResponse(BaseModel):
    """Paginated list of countries."""

    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    items: list[CountryResponse]


class TopCountriesResponse(BaseModel):
    """Ranked top-N countries response for core metric endpoints."""

    metric: str
    count: int = Field(ge=0)
    items: list[CountryResponse]


class CountryNeighborsResponse(BaseModel):
    """Land-border neighbors of a specific country."""

    country: str
    neighbor_count: int = Field(ge=0)
    neighbors: list[CountryResponse]


class CountryHighlight(BaseModel):
    """Compact country + metric highlight used in global summary statistics."""

    name: str
    value: int | float


class StatsSummaryResponse(BaseModel):
    """Global aggregate statistics across all sovereign states."""

    total_countries: int = Field(ge=0)
    total_population: int = Field(ge=0)
    total_area_km2: float = Field(ge=0.0)
    average_density: float | None
    island_countries_count: int = Field(ge=0)
    total_languages: int = Field(ge=0)
    total_timezones: int = Field(ge=0)
    total_political_systems: int = Field(ge=0)
    most_populated: CountryHighlight | None
    least_populated: CountryHighlight | None
    largest_by_area: CountryHighlight | None
    smallest_by_area: CountryHighlight | None
    most_dense: CountryHighlight | None


class GroupStatItem(BaseModel):
    """Single bucket in a grouped aggregation query (language, timezone, political system)."""

    key: str
    country_count: int = Field(ge=0)
    total_population: int = Field(ge=0)
    average_density: float | None = None


class GroupedStatsResponse(BaseModel):
    """Grouped statistics response useful for dashboards and charting."""

    group_by: str
    total_groups: int = Field(ge=0)
    items: list[GroupStatItem]
