"""Discovery of sovereign states and land-border neighbor relationships from Wikipedia."""

from __future__ import annotations

import logging
import re
from urllib.parse import unquote, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from src.crawler.schemas import CountryLink

logger = logging.getLogger(__name__)

# Common aliases used in Wikipedia border tables that refer to canonical sovereign state names.
COUNTRY_NAME_ALIASES: dict[str, str] = {
    "people's republic of china": "China",
    "china, people's republic of": "China",
    "republic of ireland": "Ireland",
    "the gambia": "Gambia",
    "gambia, the": "Gambia",
    "the bahamas": "Bahamas",
    "bahamas, the": "Bahamas",
    "czech republic": "Czechia",
    "holy see": "Vatican City",
    "state of palestine": "Palestine",
    "palestine, state of": "Palestine",
    "palestinian territories": "Palestine",
    "kingdom of the netherlands": "Netherlands",
    "metropolitan france": "France",
    "french republic": "France",
    "united states of america": "United States",
    "russian federation": "Russia",
    "republic of korea": "South Korea",
    "korea, south": "South Korea",
    "democratic people's republic of korea": "North Korea",
    "korea, north": "North Korea",
    "republic of the congo": "Republic of the Congo",
    "congo, republic of the": "Republic of the Congo",
    "congo-brazzaville": "Republic of the Congo",
    "democratic republic of the congo": "Democratic Republic of the Congo",
    "congo, democratic republic of the": "Democratic Republic of the Congo",
    "congo-kinshasa": "Democratic Republic of the Congo",
    "east timor": "East Timor",
    "timor-leste": "East Timor",
    "ivory coast": "Ivory Coast",
    "côte d'ivoire": "Ivory Coast",
    "cote d'ivoire": "Ivory Coast",
    "eswatini": "Eswatini",
    "swaziland": "Eswatini",
    "cabo verde": "Cape Verde",
    "cape verde": "Cape Verde",
    "federated states of micronesia": "Federated States of Micronesia",
    "micronesia": "Federated States of Micronesia",
    "myanmar": "Myanmar",
    "burma": "Myanmar",
    "türkiye": "Turkey",
    "turkiye": "Turkey",
    "syrian arab republic": "Syria",
    "iran, islamic republic of": "Iran",
    "bolivia, plurinational state of": "Bolivia",
    "venezuela, bolivarian republic of": "Venezuela",
    "tanzania, united republic of": "Tanzania",
    "moldova, republic of": "Moldova",
    "lao people's democratic republic": "Laos",
    "brunei darussalam": "Brunei",
    "viet nam": "Vietnam",
    "são tomé and príncipe": "São Tomé and Príncipe",
    "sao tome and principe": "São Tomé and Príncipe",
}

NON_ARTICLE_PREFIXES = (
    "/wiki/File:",
    "/wiki/Special:",
    "/wiki/Help:",
    "/wiki/Wikipedia:",
    "/wiki/Template:",
    "/wiki/Category:",
    "/wiki/Portal:",
)


def _normalize_wiki_url(href: str, base_url: str) -> str | None:
    """Resolve relative/Parsoid Wikipedia links and filter out non-article links."""
    if not href or href.startswith("#"):
        return None
    full_url = urljoin(f"{base_url}/wiki/", href)
    parsed = urlparse(full_url)
    if "wikipedia.org" not in parsed.netloc:
        return None
    if not parsed.path.startswith("/wiki/"):
        return None
    if any(parsed.path.startswith(prefix) for prefix in NON_ARTICLE_PREFIXES):
        return None
    # Strip fragments and query params for canonical article URL.
    return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"


def _wiki_slug(url: str) -> str:
    """Return normalized lowercase Wikipedia article slug from a canonical URL."""
    path = urlparse(url).path
    slug = unquote(path.removeprefix("/wiki/"))
    return slug.replace("_", " ").strip().casefold()


# Canonical display names for inverted sort-keys in Wikipedia's List_of_sovereign_states table.
CANONICAL_DISPLAY_NAMES: dict[str, str] = {
    "bahamas, the": "Bahamas",
    "gambia, the": "Gambia",
    "congo, democratic republic of the": "Democratic Republic of the Congo",
    "congo, republic of the": "Republic of the Congo",
    "micronesia, federated states of": "Federated States of Micronesia",
}

# Article URL overrides where List_of_sovereign_states points to a constitutional union page
# lacking standard demographic infobox fields.
CANONICAL_URL_OVERRIDES: dict[str, str] = {
    "kingdom of the netherlands": "https://en.wikipedia.org/wiki/Netherlands",
}


def _clean_anchor_text(tag: Tag) -> str:
    text = tag.get_text(" ", strip=True)
    text = re.sub(r"\[\s*[^\]]+\s*\]", "", text)
    cleaned = " ".join(text.split()).strip()
    return CANONICAL_DISPLAY_NAMES.get(cleaned.casefold(), cleaned)


def extract_sovereign_states(
    html: str,
    base_url: str = "https://en.wikipedia.org",
) -> list[CountryLink]:
    """Parse Wikipedia's List_of_sovereign_states first wikitable (UN members + observers)."""
    soup = BeautifulSoup(html, "lxml")
    tables = soup.select("table.wikitable")
    if not tables:
        raise ValueError("Could not locate sovereign states wikitable in HTML.")

    table = tables[0]
    countries: list[CountryLink] = []
    seen_urls: set[str] = set()

    for row in table.select("tr")[1:]:
        tds = row.find_all("td")
        if not tds:
            continue

        name_cell = tds[0]
        bold = name_cell.find("b")
        search_scope = bold if bold is not None else name_cell

        chosen: CountryLink | None = None
        for anchor in search_scope.find_all("a", href=True):
            url = _normalize_wiki_url(anchor["href"], base_url)
            if not url:
                continue
            name = _clean_anchor_text(anchor)
            if not name:
                continue
            slug = _wiki_slug(url)
            url = CANONICAL_URL_OVERRIDES.get(slug, url)
            chosen = CountryLink(name=name, url=url)
            break

        if chosen is None:
            continue

        url_key = chosen.url.casefold()
        if url_key not in seen_urls:
            seen_urls.add(url_key)
            countries.append(chosen)

    logger.info("Discovered %d sovereign states.", len(countries))
    return countries


def _build_country_lookup(countries: list[CountryLink]) -> tuple[dict[str, str], dict[str, str]]:
    """Build lookup maps from Wikipedia slug and lowercase name/alias -> canonical country name."""
    by_slug: dict[str, str] = {}
    by_name: dict[str, str] = {}

    for country in countries:
        by_slug[_wiki_slug(country.url)] = country.name
        by_name[country.name.casefold()] = country.name

    for alias, target in COUNTRY_NAME_ALIASES.items():
        if target.casefold() in by_name:
            by_name[alias.casefold()] = by_name[target.casefold()]
        else:
            # Handle cases where Wikipedia's current canonical name matches another alias (e.g. Timor-Leste vs East Timor)
            for candidate_name in list(by_name.values()):
                if candidate_name.casefold() == alias.casefold():
                    by_name[target.casefold()] = candidate_name
                    break

    # Also resolve common URL slug aliases
    slug_aliases = {
        "georgia (country)": "Georgia",
        "ireland": "Ireland",
        "republic of ireland": "Ireland",
        "the gambia": "Gambia",
        "the bahamas": "Bahamas",
        "state of palestine": "Palestine",
        "vatican city": "Vatican City",
        "holy see": "Vatican City",
        "metropolitan france": "France",
        "kingdom of the netherlands": "Netherlands",
        "people's republic of china": "China",
        "czech republic": "Czechia",
    }
    for slug_alias, target in slug_aliases.items():
        canonical = by_name.get(target.casefold())
        if canonical:
            by_slug[slug_alias] = canonical

    return by_slug, by_name


def _resolve_country_name(
    text: str,
    url: str | None,
    by_slug: dict[str, str],
    by_name: dict[str, str],
) -> str | None:
    """Resolve an anchor text + optional URL to a canonical sovereign state name."""
    if url:
        slug = _wiki_slug(url)
        if slug in by_slug:
            return by_slug[slug]

    cleaned = re.sub(r"\([^)]*\)", "", text).strip().casefold()
    if cleaned in by_name:
        return by_name[cleaned]

    raw_lower = text.strip().casefold()
    if raw_lower in by_name:
        return by_name[raw_lower]

    return None


def extract_land_borders(
    html: str,
    countries: list[CountryLink],
    base_url: str = "https://en.wikipedia.org",
) -> dict[str, list[str]]:
    """Parse Wikipedia's List_of_countries_and_territories_by_land_borders into a symmetric neighbor map."""
    soup = BeautifulSoup(html, "lxml")
    tables = soup.select("table.wikitable")
    if not tables:
        logger.warning("Could not locate land borders wikitable; neighbors will be empty.")
        return {c.name: [] for c in countries}

    by_slug, by_name = _build_country_lookup(countries)
    neighbors_map: dict[str, set[str]] = {c.name: set() for c in countries}

    table = tables[0]
    for row in table.select("tr")[2:]:
        tds = row.find_all("td")
        if len(tds) < 2:
            continue

        # Identify the row's country from the first cell (skip italicized non-sovereign territories).
        country_cell = tds[0]
        if country_cell.find("b") is None and country_cell.find("i") is not None:
            continue

        country_name: str | None = None
        for anchor in country_cell.find_all("a", href=True):
            url = _normalize_wiki_url(anchor["href"], base_url)
            if not url:
                continue
            resolved = _resolve_country_name(_clean_anchor_text(anchor), url, by_slug, by_name)
            if resolved:
                country_name = resolved
                break

        if not country_name:
            continue

        # Last column lists each land neighbor with a link and border length.
        neighbors_cell = tds[-1]
        for anchor in neighbors_cell.find_all("a", href=True):
            # Skip non-sovereign territory links styled in italics.
            if anchor.find_parent("i") is not None:
                continue
            url = _normalize_wiki_url(anchor["href"], base_url)
            if not url:
                continue
            neighbor_name = _resolve_country_name(_clean_anchor_text(anchor), url, by_slug, by_name)
            if neighbor_name and neighbor_name != country_name:
                neighbors_map[country_name].add(neighbor_name)

    # Enforce symmetry: if A borders B, then B borders A.
    for country_name, neighbor_set in list(neighbors_map.items()):
        for neighbor_name in list(neighbor_set):
            if neighbor_name in neighbors_map:
                neighbors_map[neighbor_name].add(country_name)

    return {
        name: sorted(neighbor_set, key=str.casefold)
        for name, neighbor_set in neighbors_map.items()
    }
