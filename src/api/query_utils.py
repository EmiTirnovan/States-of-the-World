"""Query parameter parsing and normalization helpers for Stage 4 API routes."""

from __future__ import annotations

import re

from fastapi import HTTPException, status

# Accepts formats like: "UTC+2", "UTC+02:00", "UTC-5", "UTC 2" (unencoded '+' in URL query),
# "+2", "-05:00", "UTC+5:30", "UTC", "GMT", "UTC±00:00".
_TZ_QUERY_RE = re.compile(
    r"^(?:(?:UTC|GMT)\s*)?(?:([+\-\u2212±\s])\s*(\d{1,2})(?::(\d{2}))?)?$",
    re.IGNORECASE,
)


def normalize_timezone_query(raw: str) -> str:
    """Normalize user-provided timezone filter into canonical UTC±HH:MM format.

    Also handles unencoded '+' turning into a space in query strings (e.g. 'UTC 2' -> 'UTC+02:00').
    Raises HTTP 400 if the timezone string is invalid.
    """
    cleaned = raw.strip()
    if not cleaned:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Timezone parameter cannot be empty. Examples: UTC+2, UTC+02:00, UTC-05:00, UTC+05:30.",
        )

    upper = cleaned.upper()
    if upper in {"UTC", "GMT", "UTC+0", "UTC-0", "UTC±0", "UTC±00:00", "UTC 0"}:
        return "UTC+00:00"

    match = _TZ_QUERY_RE.match(cleaned)
    if not match or match.group(2) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Invalid timezone format '{raw}'. "
                "Use formats like UTC+2, UTC+02:00, UTC-05:00, UTC+05:30, or UTC."
            ),
        )

    sign_raw, hours_str, minutes_str = match.group(1), match.group(2), match.group(3)
    hours = int(hours_str)
    minutes = int(minutes_str) if minutes_str is not None else 0

    if minutes not in (0, 15, 30, 45):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid timezone minutes in '{raw}'. Minutes must be 00, 15, 30, or 45.",
        )

    # Space or '±' defaults to '+' (URL query strings decode unencoded '+' as space).
    sign = "-" if sign_raw in ("-", "\u2212") else "+"
    total_minutes = hours * 60 + minutes
    if sign == "-":
        total_minutes = -total_minutes

    if total_minutes < -12 * 60 or total_minutes > 14 * 60:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Timezone offset '{raw}' is out of valid range (UTC-12:00 to UTC+14:00).",
        )

    if total_minutes == 0:
        return "UTC+00:00"

    canonical_sign = "+" if total_minutes > 0 else "-"
    abs_min = abs(total_minutes)
    return f"UTC{canonical_sign}{abs_min // 60:02d}:{abs_min % 60:02d}"


def validate_numeric_range(
    min_val: int | float | None,
    max_val: int | float | None,
    field_name: str,
) -> None:
    """Validate that min <= max when both bounds are supplied."""
    if min_val is not None and max_val is not None and min_val > max_val:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid range for {field_name}: min ({min_val}) cannot exceed max ({max_val}).",
        )
