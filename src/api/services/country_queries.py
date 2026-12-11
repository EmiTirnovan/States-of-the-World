"""Reusable SQLAlchemy query builders for flexible country filtering and sorting."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, aliased

from src.api.dependencies import country_eager_options
from src.api.query_utils import normalize_timezone_query, validate_numeric_range
from src.db.models import Country, Language, PoliticalSystem, Timezone, country_neighbors

SortField = Literal["name", "population", "density", "area", "neighbors_count"]
SortOrder = Literal["asc", "desc"]


@dataclass(frozen=True)
class CountryFilterParams:
    """Structured filter, sort, and pagination parameters for querying countries."""

    q: str | None = None
    timezone: str | None = None
    language: str | None = None
    political_system: str | None = None
    neighbor: str | None = None
    has_neighbors: bool | None = None
    min_neighbors: int | None = None
    max_neighbors: int | None = None
    min_population: int | None = None
    max_population: int | None = None
    min_area: float | None = None
    max_area: float | None = None
    min_density: float | None = None
    max_density: float | None = None
    sort_by: SortField = "name"
    order: SortOrder = "asc"
    limit: int = 50
    offset: int = 0


def _neighbor_count_subquery() -> Select[tuple[int]]:
    """Correlated scalar subquery returning the number of land neighbors for a Country."""
    return (
        select(func.count(country_neighbors.c.neighbor_id))
        .where(country_neighbors.c.country_id == Country.id)
        .correlate(Country)
        .scalar_subquery()
    )


def query_countries(
    db: Session,
    params: CountryFilterParams,
) -> tuple[int, list[Country]]:
    """Apply all active filters, sorting, and pagination, returning (total_count, page_items)."""
    validate_numeric_range(params.min_population, params.max_population, "population")
    validate_numeric_range(params.min_area, params.max_area, "area")
    validate_numeric_range(params.min_density, params.max_density, "density")
    validate_numeric_range(params.min_neighbors, params.max_neighbors, "neighbors")

    conditions = []
    neighbor_count_expr = _neighbor_count_subquery()

    if params.q and params.q.strip():
        needle = f"%{params.q.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(Country.name).like(needle),
                func.lower(Country.capital).like(needle),
            )
        )

    if params.timezone is not None:
        canonical_tz = normalize_timezone_query(params.timezone)
        conditions.append(Country.timezones.any(Timezone.utc_offset == canonical_tz))

    if params.language and params.language.strip():
        lang_lower = params.language.strip().lower()
        conditions.append(Country.languages.any(func.lower(Language.name) == lang_lower))

    if params.political_system and params.political_system.strip():
        ps_needle = f"%{params.political_system.strip().lower()}%"
        conditions.append(
            Country.political_system.has(func.lower(PoliticalSystem.name).like(ps_needle))
        )

    if params.neighbor and params.neighbor.strip():
        neighbor_lower = params.neighbor.strip().lower()
        neighbor_alias = aliased(Country)
        neighbor_exists = (
            select(1)
            .select_from(country_neighbors)
            .join(neighbor_alias, neighbor_alias.id == country_neighbors.c.neighbor_id)
            .where(
                country_neighbors.c.country_id == Country.id,
                func.lower(neighbor_alias.name) == neighbor_lower,
            )
            .correlate(Country)
            .exists()
        )
        conditions.append(neighbor_exists)

    if params.has_neighbors is True:
        conditions.append(neighbor_count_expr > 0)
    elif params.has_neighbors is False:
        conditions.append(neighbor_count_expr == 0)

    if params.min_neighbors is not None:
        conditions.append(neighbor_count_expr >= params.min_neighbors)
    if params.max_neighbors is not None:
        conditions.append(neighbor_count_expr <= params.max_neighbors)

    if params.min_population is not None:
        conditions.append(Country.population >= params.min_population)
    if params.max_population is not None:
        conditions.append(Country.population <= params.max_population)

    if params.min_area is not None:
        conditions.append(Country.area >= params.min_area)
    if params.max_area is not None:
        conditions.append(Country.area <= params.max_area)

    if params.min_density is not None:
        conditions.append(Country.density >= params.min_density)
    if params.max_density is not None:
        conditions.append(Country.density <= params.max_density)

    # Total count matching all filters (before pagination).
    count_stmt = select(func.count(Country.id)).where(*conditions)
    total = db.scalar(count_stmt) or 0

    # Resolve sort column and direction (NULLs always placed last).
    sort_columns = {
        "name": Country.name,
        "population": Country.population,
        "density": Country.density,
        "area": Country.area,
        "neighbors_count": neighbor_count_expr,
    }
    sort_col = sort_columns[params.sort_by]
    primary_order = (
        sort_col.desc().nulls_last()
        if params.order == "desc"
        else sort_col.asc().nulls_last()
    )

    items_stmt = (
        select(Country)
        .options(*country_eager_options())
        .where(*conditions)
        .order_by(primary_order, Country.name.asc())
        .offset(params.offset)
        .limit(params.limit)
    )
    items = list(db.scalars(items_stmt).all())
    return total, items
