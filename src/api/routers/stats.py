"""Aggregation and statistical summary routes (Stage 4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.api.dependencies import get_db
from src.api.schemas import (
    CountryHighlight,
    GroupedStatsResponse,
    GroupStatItem,
    StatsSummaryResponse,
)
from src.db.models import (
    Country,
    Language,
    PoliticalSystem,
    Timezone,
    country_languages,
    country_neighbors,
    country_timezones,
)

router = APIRouter(prefix="/stats", tags=["Statistics"])


@router.get(
    "/summary",
    response_model=StatsSummaryResponse,
    summary="Global summary statistics across all countries",
)
def get_stats_summary(db: Session = Depends(get_db)) -> StatsSummaryResponse:
    """Return global totals, averages, extremes, and island count across the dataset."""
    total_countries = db.scalar(select(func.count(Country.id))) or 0
    total_population = db.scalar(select(func.coalesce(func.sum(Country.population), 0))) or 0
    total_area = db.scalar(select(func.coalesce(func.sum(Country.area), 0.0))) or 0.0
    avg_density_raw = db.scalar(select(func.avg(Country.density)))
    avg_density = round(float(avg_density_raw), 2) if avg_density_raw is not None else None

    bordered_count = (
        db.scalar(select(func.count(func.distinct(country_neighbors.c.country_id)))) or 0
    )
    island_count = max(0, total_countries - bordered_count)

    total_languages = db.scalar(select(func.count(Language.id))) or 0
    total_timezones = db.scalar(select(func.count(Timezone.id))) or 0
    total_ps = db.scalar(select(func.count(PoliticalSystem.id))) or 0

    def _extreme(column, desc: bool) -> CountryHighlight | None:
        order_expr = column.desc() if desc else column.asc()
        row = db.execute(
            select(Country.name, column)
            .where(column.is_not(None))
            .order_by(order_expr, Country.name.asc())
            .limit(1)
        ).first()
        if row is None:
            return None
        return CountryHighlight(name=row[0], value=row[1])

    return StatsSummaryResponse(
        total_countries=total_countries,
        total_population=int(total_population),
        total_area_km2=round(float(total_area), 2),
        average_density=avg_density,
        island_countries_count=island_count,
        total_languages=total_languages,
        total_timezones=total_timezones,
        total_political_systems=total_ps,
        most_populated=_extreme(Country.population, desc=True),
        least_populated=_extreme(Country.population, desc=False),
        largest_by_area=_extreme(Country.area, desc=True),
        smallest_by_area=_extreme(Country.area, desc=False),
        most_dense=_extreme(Country.density, desc=True),
    )


@router.get(
    "/by-political-system",
    response_model=GroupedStatsResponse,
    summary="Country count and population grouped by political system",
)
def stats_by_political_system(
    limit: int = Query(default=50, ge=1, le=200, description="Maximum number of groups to return"),
    db: Session = Depends(get_db),
) -> GroupedStatsResponse:
    """Group countries by normalized political system, sorted by country count descending."""
    total_groups = db.scalar(select(func.count(PoliticalSystem.id))) or 0
    rows = db.execute(
        select(
            PoliticalSystem.name,
            func.count(Country.id).label("country_count"),
            func.coalesce(func.sum(Country.population), 0).label("total_population"),
            func.avg(Country.density).label("average_density"),
        )
        .join(Country, Country.political_system_id == PoliticalSystem.id)
        .group_by(PoliticalSystem.id, PoliticalSystem.name)
        .order_by(func.count(Country.id).desc(), PoliticalSystem.name.asc())
        .limit(limit)
    ).all()

    items = [
        GroupStatItem(
            key=row.name,
            country_count=int(row.country_count),
            total_population=int(row.total_population),
            average_density=round(float(row.average_density), 2)
            if row.average_density is not None
            else None,
        )
        for row in rows
    ]
    return GroupedStatsResponse(
        group_by="political_system",
        total_groups=total_groups,
        items=items,
    )


@router.get(
    "/by-language",
    response_model=GroupedStatsResponse,
    summary="Country count and population grouped by language",
)
def stats_by_language(
    limit: int = Query(default=25, ge=1, le=300, description="Maximum number of languages to return"),
    db: Session = Depends(get_db),
) -> GroupedStatsResponse:
    """Group countries by official/national language, sorted by country count descending."""
    total_groups = db.scalar(select(func.count(Language.id))) or 0
    rows = db.execute(
        select(
            Language.name,
            func.count(Country.id).label("country_count"),
            func.coalesce(func.sum(Country.population), 0).label("total_population"),
            func.avg(Country.density).label("average_density"),
        )
        .join(country_languages, country_languages.c.language_id == Language.id)
        .join(Country, Country.id == country_languages.c.country_id)
        .group_by(Language.id, Language.name)
        .order_by(func.count(Country.id).desc(), Language.name.asc())
        .limit(limit)
    ).all()

    items = [
        GroupStatItem(
            key=row.name,
            country_count=int(row.country_count),
            total_population=int(row.total_population),
            average_density=round(float(row.average_density), 2)
            if row.average_density is not None
            else None,
        )
        for row in rows
    ]
    return GroupedStatsResponse(
        group_by="language",
        total_groups=total_groups,
        items=items,
    )


@router.get(
    "/by-timezone",
    response_model=GroupedStatsResponse,
    summary="Country count and population grouped by UTC timezone",
)
def stats_by_timezone(
    limit: int = Query(default=50, ge=1, le=100, description="Maximum number of timezones to return"),
    db: Session = Depends(get_db),
) -> GroupedStatsResponse:
    """Group countries by canonical UTC offset, sorted by country count descending."""
    total_groups = db.scalar(select(func.count(Timezone.id))) or 0
    rows = db.execute(
        select(
            Timezone.utc_offset,
            func.count(Country.id).label("country_count"),
            func.coalesce(func.sum(Country.population), 0).label("total_population"),
            func.avg(Country.density).label("average_density"),
        )
        .join(country_timezones, country_timezones.c.timezone_id == Timezone.id)
        .join(Country, Country.id == country_timezones.c.country_id)
        .group_by(Timezone.id, Timezone.utc_offset)
        .order_by(func.count(Country.id).desc(), Timezone.utc_offset.asc())
        .limit(limit)
    ).all()

    items = [
        GroupStatItem(
            key=row.utc_offset,
            country_count=int(row.country_count),
            total_population=int(row.total_population),
            average_density=round(float(row.average_density), 2)
            if row.average_density is not None
            else None,
        )
        for row in rows
    ]
    return GroupedStatsResponse(
        group_by="timezone",
        total_groups=total_groups,
        items=items,
    )
