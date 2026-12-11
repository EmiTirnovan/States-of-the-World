"""Core country query routes (Stage 3)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.api.dependencies import country_eager_options, get_db
from src.api.schemas import CountryListResponse, CountryResponse, TopCountriesResponse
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
    summary="List countries with pagination",
)
def list_countries(
    limit: int = Query(default=50, ge=1, le=200, description="Maximum number of records to return"),
    offset: int = Query(default=0, ge=0, description="Number of records to skip"),
    db: Session = Depends(get_db),
) -> CountryListResponse:
    """Return a paginated alphabetical list of all sovereign states."""
    total = db.scalar(select(func.count(Country.id))) or 0
    stmt = (
        select(Country)
        .options(*country_eager_options())
        .order_by(Country.name.asc())
        .offset(offset)
        .limit(limit)
    )
    countries = db.scalars(stmt).all()
    return CountryListResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[CountryResponse.from_orm_country(c) for c in countries],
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
