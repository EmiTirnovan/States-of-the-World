"""FastAPI dependency injection helpers (database sessions & query options)."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session, selectinload

from src.db.models import Country


def country_eager_options() -> tuple[object, ...]:
    """Eager-loading options preventing N+1 queries when serializing Country records."""
    return (
        selectinload(Country.political_system),
        selectinload(Country.languages),
        selectinload(Country.timezones),
        selectinload(Country.neighbors),
    )


def get_db(request: Request) -> Iterator[Session]:
    """Yield a scoped SQLAlchemy Session from the app's configured session factory."""
    session_factory = request.app.state.session_factory
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
