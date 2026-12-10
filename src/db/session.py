"""Database engine creation, SQLite PRAGMA enforcement, and session lifecycle."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from src.db.config import DatabaseConfig
from src.db.models import Base


def _attach_sqlite_pragmas(engine: Engine, *, is_memory: bool) -> None:
    """Enforce foreign key constraints (and WAL mode on disk) on every SQLite connection."""

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection: Any, _: Any) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys = ON")
            if not is_memory:
                cursor.execute("PRAGMA journal_mode = WAL")
        finally:
            cursor.close()


def create_db_engine(
    database_url: str | None = None,
    *,
    echo: bool = False,
) -> Engine:
    """Create a configured SQLAlchemy Engine, ensuring parent directories exist for SQLite."""
    url_str = database_url or DatabaseConfig().database_url
    parsed_url = make_url(url_str)

    is_sqlite = parsed_url.drivername.startswith("sqlite")
    is_memory = is_sqlite and (not parsed_url.database or parsed_url.database == ":memory:")

    if is_sqlite and not is_memory and parsed_url.database:
        Path(parsed_url.database).parent.mkdir(parents=True, exist_ok=True)

    connect_args: dict[str, Any] = {}
    if is_sqlite:
        # Allow safe usage across threads (required for FastAPI sync endpoints in Stage 3+).
        connect_args["check_same_thread"] = False

    engine = create_engine(
        url_str,
        echo=echo,
        future=True,
        connect_args=connect_args,
    )

    if is_sqlite:
        _attach_sqlite_pragmas(engine, is_memory=is_memory)

    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Return a configured sessionmaker bound to the provided engine."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
    )


def init_db(engine: Engine, *, reset: bool = False) -> None:
    """Create all schema tables (optionally dropping existing ones first)."""
    if reset:
        Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)


@contextmanager
def session_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Transactional context manager that commits on success and rolls back on error."""
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
