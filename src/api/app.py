"""FastAPI application factory for States of the World."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine

from src.api.config import APIConfig
from src.api.routers import countries, health, stats
from src.db.session import create_db_engine, create_session_factory, init_db


def create_app(
    config: APIConfig | None = None,
    *,
    engine: Engine | None = None,
) -> FastAPI:
    """Construct and wire the FastAPI app with managed DB engine lifecycle and CORS."""
    cfg = config or APIConfig()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        owns_engine = engine is None
        db_engine = engine or create_db_engine(cfg.database_url)
        init_db(db_engine)
        application.state.engine = db_engine
        application.state.session_factory = create_session_factory(db_engine)
        try:
            yield
        finally:
            if owns_engine:
                db_engine.dispose()

    application = FastAPI(
        title=cfg.title,
        description=cfg.description,
        version=cfg.version,
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["*"],
    )

    application.include_router(health.router)
    application.include_router(countries.router)
    application.include_router(stats.router)

    return application


app = create_app()
