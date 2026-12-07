"""Parser for individual Wikipedia country article infoboxes."""

from __future__ import annotations

import logging
from bs4 import BeautifulSoup, Tag

from src.crawler.cleaners import (
    clean_capitals,
    clean_languages,
    clean_political_system,
    clean_text,
    parse_area_km2,
    parse_density_per_km2,
    parse_population,
    parse_timezones,
)
from src.crawler.schemas import CountryRecord

logger = logging.getLogger(__name__)


def _find_country_infobox(soup: BeautifulSoup) -> Tag | None:
    """Locate the primary country infobox table on a Wikipedia article page."""
    for selector in (
        "table.infobox.ib-country",
        "table.infobox.geography",
        "table.infobox.vcard",
        "table.infobox",
    ):
        box = soup.select_one(selector)
        if box is not None:
            return box
    return None


def _normalize_label(th: Tag) -> str:
    """Return lowercase cleaned label text from an infobox header cell."""
    return clean_text(th.get_text(" ", strip=True)).casefold()


def parse_country_page(
    html: str,
    name: str,
    url: str,
    neighbors: list[str] | None = None,
) -> CountryRecord:
    """Extract and validate all required country attributes from a Wikipedia article's HTML."""
    soup = BeautifulSoup(html, "lxml")
    infobox = _find_country_infobox(soup)

    if infobox is None:
        logger.warning("No infobox found for %s (%s)", name, url)
        return CountryRecord(
            name=name,
            neighbors=neighbors or [],
            wikipedia_url=url,
        )

    capitals: list[str] = []
    languages: list[str] = []
    timezones: list[str] = []
    political_system: str | None = None
    area_km2: float | None = None
    population: int | None = None
    density: float | None = None

    # Track current multi-row section ("area" or "population") in Wikipedia's mergedrow infoboxes.
    current_section: str | None = None

    for row in infobox.select("tr"):
        th = row.find("th", recursive=False)
        td = row.find("td", recursive=False)

        if th is None:
            # Pure divider or image row resets active multi-row section only if it has no mergedrow class.
            row_classes = row.get("class") or []
            if "mergedrow" not in row_classes and "mergedbottomrow" not in row_classes:
                current_section = None
            continue

        label = _normalize_label(th)
        row_classes = row.get("class") or []

        # Detect section headers (rows with <th> and no <td>, or mergedtoprow).
        if td is None:
            if label.startswith("area"):
                current_section = "area"
            elif label.startswith("population"):
                current_section = "population"
            else:
                current_section = None
            continue

        # A top-level row (not mergedrow/mergedbottomrow) resets section unless it starts one.
        is_subrow = (
            "mergedrow" in row_classes
            or "mergedbottomrow" in row_classes
            or label.startswith("•")
            or label.startswith("-")
        )
        if not is_subrow:
            if label.startswith("area"):
                current_section = "area"
            elif label.startswith("population"):
                current_section = "population"
            else:
                current_section = None

        # --- Capital ---
        if not capitals and (label.startswith("capital") or "capital" in label and "largest" in label):
            capitals = clean_capitals(td)
            continue

        # --- Languages ---
        if "script" not in label:
            is_primary_lang = (
                "official language" in label
                or ("national language" in label and "recognised" not in label and "recognized" not in label)
                or label in {"language", "languages"}
            )
            is_fallback_lang = any(
                kw in label
                for kw in (
                    "recognised",
                    "recognized",
                    "spoken language",
                    "main language",
                    "common language",
                    "working language",
                    "vernacular language",
                )
            )
            if is_primary_lang:
                extracted_langs = clean_languages(td)
                if extracted_langs:
                    languages.extend(extracted_langs)
                continue
            if not languages and is_fallback_lang:
                extracted_langs = clean_languages(td)
                if extracted_langs:
                    languages.extend(extracted_langs)
                continue

        # --- Political System / Government ---
        if political_system is None and label == "government":
            political_system = clean_political_system(td)
            continue

        # --- Timezone (standard time zone; avoid mixing summer DST offsets) ---
        if "time zone" in label or "timezone" in label:
            tz_values = parse_timezones(td.get_text(" ", strip=True))
            if tz_values:
                timezones.extend(tz_values)
            continue

        # --- Area ---
        if current_section == "area" or label.startswith("area"):
            if area_km2 is None and ("water" not in label) and ("land" not in label or "total" in label):
                parsed_area = parse_area_km2(td.get_text(" ", strip=True))
                if parsed_area is not None:
                    area_km2 = parsed_area
            continue

        # --- Population & Density ---
        if current_section == "population" or label.startswith("population"):
            if "density" in label:
                if density is None:
                    density = parse_density_per_km2(td.get_text(" ", strip=True))
            elif population is None:
                parsed_pop = parse_population(td.get_text(" ", strip=True))
                if parsed_pop is not None:
                    population = parsed_pop
            continue

        # Standalone density row outside population section (rare infobox variant).
        if density is None and "density" in label:
            density = parse_density_per_km2(td.get_text(" ", strip=True))

    return CountryRecord(
        name=name,
        capital=capitals,
        population=population,
        density=density,
        area=area_km2,
        neighbors=neighbors or [],
        languages=languages,
        timezones=timezones,
        political_system=political_system,
        wikipedia_url=url,
    )
