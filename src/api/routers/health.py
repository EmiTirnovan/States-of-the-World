"""Health-check router verifying API readiness and database connectivity."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.api.dependencies import get_db
from src.api.schemas import HealthResponse
from src.db.models import Country

router = APIRouter(tags=["Health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check API and database health",
)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    """Verify the database connection and return the total number of stored countries."""
    try:
        total = db.scalar(select(func.count(Country.id))) or 0
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unreachable.",
        ) from exc

    return HealthResponse(status="ok", database="connected", total_countries=total)
