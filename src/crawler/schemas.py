"""Pydantic v2 data models for validated, normalized country records."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _dedupe_clean_strings(values: list[str]) -> list[str]:
    """Strip whitespace, drop empty items, and deduplicate preserving order."""
    seen: set[str] = set()
    result: list[str] = []
    for item in values:
        cleaned = " ".join(item.split()).strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


class CountryLink(BaseModel):
    """A discovered sovereign state entry pointing to its Wikipedia page."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: Annotated[str, Field(min_length=1)]
    url: Annotated[str, Field(min_length=1)]


class CountryRecord(BaseModel):
    """Normalized and validated attributes for a single sovereign state."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: Annotated[str, Field(min_length=1, description="Canonical common country name")]
    capital: list[str] = Field(
        default_factory=list,
        description="Official or de facto capital city/cities",
    )
    population: int | None = Field(
        default=None,
        ge=0,
        description="Total population (integer)",
    )
    density: float | None = Field(
        default=None,
        ge=0.0,
        description="Population density in inhabitants per km²",
    )
    area: float | None = Field(
        default=None,
        gt=0.0,
        description="Total area in km²",
    )
    neighbors: list[str] = Field(
        default_factory=list,
        description="Alphabetically sorted list of land-border neighboring sovereign states",
    )
    languages: list[str] = Field(
        default_factory=list,
        description="Official and/or national languages",
    )
    timezones: list[str] = Field(
        default_factory=list,
        description="Normalized UTC offsets (e.g. UTC+02:00, UTC-05:00)",
    )
    political_system: str | None = Field(
        default=None,
        description="Normalized government / political system description",
    )
    wikipedia_url: Annotated[str, Field(min_length=1, description="Source Wikipedia article URL")]

    @field_validator("capital", "languages", "timezones", mode="after")
    @classmethod
    def _clean_string_lists(cls, value: list[str]) -> list[str]:
        return _dedupe_clean_strings(value)

    @field_validator("neighbors", mode="after")
    @classmethod
    def _clean_and_sort_neighbors(cls, value: list[str]) -> list[str]:
        return sorted(_dedupe_clean_strings(value), key=str.casefold)

    @field_validator("political_system", mode="after")
    @classmethod
    def _clean_political_system(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split()).strip()
        return cleaned or None

    @model_validator(mode="after")
    def _enforce_cross_field_consistency(self) -> CountryRecord:
        # Never list a country as its own neighbor.
        self_key = self.name.casefold()
        self.neighbors = [n for n in self.neighbors if n.casefold() != self_key]

        # Round numeric floats for consistent formatting.
        if self.area is not None:
            self.area = round(self.area, 2)

        # Compute density when missing from the infobox and both population and area are available.
        if self.density is None and self.population is not None and self.area is not None and self.area > 0:
            self.density = round(self.population / self.area, 2)
        elif self.density is not None:
            self.density = round(self.density, 2)

        return self


class CrawlMetadata(BaseModel):
    """Summary metadata stored alongside the extracted dataset."""

    source: str = "https://en.wikipedia.org/wiki/List_of_sovereign_states"
    crawled_at_utc: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    total_countries: int = Field(ge=0)
    failed_countries: list[str] = Field(default_factory=list)
    missing_field_counts: dict[str, int] = Field(default_factory=dict)


class CountryDataset(BaseModel):
    """Top-level structured output written by Stage 1."""

    metadata: CrawlMetadata
    countries: list[CountryRecord]
