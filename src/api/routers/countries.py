"""Core and advanced country query routes (Stages 3 & 4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.api.dependencies import country_eager_options, get_db
from src.api.schemas import (
    CountryListResponse,
    CountryNeighborsResponse,
    CountryResponse,
    TopCountriesResponse,
)
from src.api.services.country_queries import (
    CountryFilterParams,
    SortField,
    SortOrder,
    query_countries,
)
from src.db.models import Country

router = APIRouter(tags=["Countries"])


@router.get(
    "/top-10-population",
    response_model=TopCountriesResponse,
    summary="Get top 10 countries by population",
)
def get_top_10_population(db: Session = Depends(get_db)) -> TopCountriesResponse:
    """Return the 10 most populous sovereign states in descending order."""
    stmt = (
        select(Country)
        .options(*country_eager_options())
        .where(Country.population.is_not(None))
        .order_by(Country.population.desc(), Country.name.asc())
        .limit(10)
    )
    countries = db.scalars(stmt).all()
    items = [CountryResponse.from_orm_country(c) for c in countries]
    return TopCountriesResponse(metric="population", count=len(items), items=items)


@router.get(
    "/top-10-density",
    response_model=TopCountriesResponse,
    summary="Get top 10 countries by population density",
)
def get_top_10_density(db: Session = Depends(get_db)) -> TopCountriesResponse:
    """Return the 10 most densely populated sovereign states in descending order."""
    stmt = (
        select(Country)
        .options(*country_eager_options())
        .where(Country.density.is_not(None))
        .order_by(Country.density.desc(), Country.name.asc())
        .limit(10)
    )
    countries = db.scalars(stmt).all()
    items = [CountryResponse.from_orm_country(c) for c in countries]
    return TopCountriesResponse(metric="density", count=len(items), items=items)


@router.get(
    "/countries",
    response_model=CountryListResponse,
    summary="Search, filter, sort, and paginate countries",
)
def list_countries(
    q: str | None = Query(
        default=None,
        description="Case-insensitive search across country name and capital",
    ),
    timezone: str | None = Query(
        default=None,
        description="Filter by UTC timezone (e.g. UTC+2, UTC+02:00, UTC-05:00, UTC+05:30)",
    ),
    language: str | None = Query(
        default=None,
        description="Filter by official/national language (case-insensitive, e.g. Romanian, Spanish)",
    ),
    political_system: str | None = Query(
        default=None,
        description="Filter by political system keyword (case-insensitive substring, e.g. Republic, Monarchy)",
    ),
    neighbor: str | None = Query(
        default=None,
        description="Filter countries sharing a land border with the given country (e.g. Romania)",
    ),
    has_neighbors: bool | None = Query(
        default=None,
        description="Set false to return island nations (0 land neighbors), true for land-bordered countries",
    ),
    min_neighbors: int | None = Query(default=None, ge=0, description="Minimum number of land neighbors"),
    max_neighbors: int | None = Query(default=None, ge=0, description="Maximum number of land neighbors"),
    min_population: int | None = Query(default=None, ge=0, description="Minimum population"),
    max_population: int | None = Query(default=None, ge=0, description="Maximum population"),
    min_area: float | None = Query(default=None, ge=0.0, description="Minimum area in km²"),
    max_area: float | None = Query(default=None, ge=0.0, description="Maximum area in km²"),
    min_density: float | None = Query(default=None, ge=0.0, description="Minimum density (/km²)"),
    max_density: float | None = Query(default=None, ge=0.0, description="Maximum density (/km²)"),
    sort_by: SortField = Query(
        default="name",
        description="Field to sort by: name, population, density, area, neighbors_count",
    ),
    order: SortOrder = Query(default="asc", description="Sort order: asc or desc"),
    limit: int = Query(default=50, ge=1, le=200, description="Maximum number of records to return"),
    offset: int = Query(default=0, ge=0, description="Number of records to skip"),
    db: Session = Depends(get_db),
) -> CountryListResponse:
    """Flexible multi-parameter country search with filtering, sorting, and pagination."""
    params = CountryFilterParams(
        q=q,
        timezone=timezone,
        language=language,
        political_system=political_system,
        neighbor=neighbor,
        has_neighbors=has_neighbors,
        min_neighbors=min_neighbors,
        max_neighbors=max_neighbors,
        min_population=min_population,
        max_population=max_population,
        min_area=min_area,
        max_area=max_area,
        min_density=min_density,
        max_density=max_density,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )
    total, countries = query_countries(db, params)
    return CountryListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[CountryResponse.from_orm_country(c) for c in countries],
    )


# --- Dedicated Convenience Filter Routes (registered BEFORE /countries/{name}) ---


@router.get(
    "/countries/by-timezone/{timezone}",
    response_model=CountryListResponse,
    summary="List countries in a specific UTC timezone",
)
def get_countries_by_timezone(
    timezone: str,
    sort_by: SortField = Query(default="name"),
    order: SortOrder = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> CountryListResponse:
    """Return countries matching the given UTC offset (e.g. UTC+2, UTC+02:00, UTC-05:00)."""
    params = CountryFilterParams(
        timezone=timezone,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )
    total, countries = query_countries(db, params)
    return CountryListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[CountryResponse.from_orm_country(c) for c in countries],
    )


@router.get(
    "/countries/by-language/{language}",
    response_model=CountryListResponse,
    summary="List countries speaking a specific language",
)
def get_countries_by_language(
    language: str,
    sort_by: SortField = Query(default="name"),
    order: SortOrder = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> CountryListResponse:
    """Return countries where the specified language is official or national (case-insensitive)."""
    params = CountryFilterParams(
        language=language,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )
    total, countries = query_countries(db, params)
    return CountryListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[CountryResponse.from_orm_country(c) for c in countries],
    )


@router.get(
    "/countries/by-political-system/{political_system}",
    response_model=CountryListResponse,
    summary="List countries matching a political system keyword",
)
def get_countries_by_political_system(
    political_system: str,
    sort_by: SortField = Query(default="name"),
    order: SortOrder = Query(default="asc"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> CountryListResponse:
    """Return countries whose political system contains the given keyword (case-insensitive)."""
    params = CountryFilterParams(
        political_system=political_system,
        sort_by=sort_by,
        order=order,
        limit=limit,
        offset=offset,
    )
    total, countries = query_countries(db, params)
    return CountryListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[CountryResponse.from_orm_country(c) for c in countries],
    )


@router.get(
    "/countries/{name}/neighbors",
    response_model=CountryNeighborsResponse,
    summary="Get all land-border neighbors of a specific country",
)
def get_country_neighbors(
    name: str,
    db: Session = Depends(get_db),
) -> CountryNeighborsResponse:
    """Return full details of every sovereign state bordering the specified country."""
    cleaned = name.strip()
    country = db.scalar(
        select(Country).where(func.lower(Country.name) == cleaned.lower())
    )
    if country is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Country '{cleaned}' not found.",
        )

    _, neighbor_rows = query_countries(
        db,
        CountryFilterParams(neighbor=country.name, sort_by="name", order="asc", limit=200),
    )
    return CountryNeighborsResponse(
        country=country.name,
        neighbor_count=len(neighbor_rows),
        neighbors=[CountryResponse.from_orm_country(n) for n in neighbor_rows],
    )


@router.get(
    "/countries/{name}",
    response_model=CountryResponse,
    summary="Get full details for a single country",
)
def get_country_by_name(name: str, db: Session = Depends(get_db)) -> CountryResponse:
    """Look up a single sovereign state by name (case-insensitive)."""
    cleaned = name.strip()
    stmt = (
        select(Country)
        .options(*country_eager_options())
        .where(func.lower(Country.name) == cleaned.lower())
    )
    country = db.scalar(stmt)
    if country is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Country '{cleaned}' not found.",
        )
    return CountryResponse.from_orm_country(country)
