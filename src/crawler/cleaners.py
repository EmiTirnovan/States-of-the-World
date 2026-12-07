"""Pure, deterministic text cleaning and field normalization utilities."""

from __future__ import annotations

import copy
import re
from bs4 import BeautifulSoup, Tag

SQ_MI_TO_KM2 = 2.58998811

_CITATION_RE = re.compile(r"\[\s*(?:[a-zA-Z0-9\s.:-]{1,20})\s*\]")
_COORDS_RE = re.compile(
    r"\d{1,3}°(?:\d{1,2}[′'])?(?:\d{1,2}(?:\.\d+)?[″\"])?\s*[NS]"
    r"[\s,;/-]*\d{1,3}°(?:\d{1,2}[′'])?(?:\d{1,2}(?:\.\d+)?[″\"])?\s*[EW]"
    r"(?:\s*/\s*[^\n;,]+)?",
    re.IGNORECASE,
)
_DECIMAL_COORDS_RE = re.compile(r"-?\d{1,3}\.\d+°?[NS]?\s*[;,\s]\s*-?\d{1,3}\.\d+°?[EW]?")

_MAGNITUDE_MULTIPLIERS: dict[str, float] = {
    "thousand": 1_000.0,
    "million": 1_000_000.0,
    "billion": 1_000_000_000.0,
}

# Language noise phrases to ignore when extracting language lists.
_LANGUAGE_NOISE_PATTERNS = re.compile(
    r"^(?:none|list|see\s+below|see\s+list|various|others|other|many|several|list\s+of|"
    r"languages\s+of|national\s+languages?|official\s+languages?|regional\s+languages?|"
    r"recogni[sz]ed\s+.*|\d+\s+(?:official|national|scheduled|recogni[sz]ed).*)$",
    re.IGNORECASE,
)


def strip_noise_elements(tag: Tag, *, strip_small: bool = False) -> Tag:
    """Return a cloned Tag with Wikipedia footnote/style/coordinate clutter removed."""
    clone = copy.copy(tag)
    # Re-parse the tag HTML to ensure full deep copy isolation from parent soup.
    clone = BeautifulSoup(str(tag), "lxml").find(tag.name) or tag

    selectors = [
        "style",
        "script",
        "sup.reference",
        "sup[id^='cite_ref']",
        "span.reference",
        ".noprint",
        ".mw-empty-elt",
        ".geo-inline",
        ".geo-dms",
        ".geo-dec",
        ".geo",
        ".coordinates",
        ".sortkey",
        "span[style*='display:none']",
        "span[style*='display: none']",
    ]
    if strip_small:
        selectors.append("small")

    for selector in selectors:
        for el in clone.select(selector):
            el.decompose()

    return clone


def clean_text(text: str) -> str:
    """Normalize whitespace, Unicode dashes/spaces, and strip bracketed citations."""
    if not text:
        return ""
    text = text.replace("\xa0", " ").replace("\u200b", "").replace("\ufeff", "")
    text = text.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")
    text = _CITATION_RE.sub("", text)
    text = _COORDS_RE.sub("", text)
    text = _DECIMAL_COORDS_RE.sub("", text)
    # Remove empty parentheses left behind after stripping citations/coords.
    text = re.sub(r"\(\s*\)", "", text)
    return " ".join(text.split()).strip()


def _parse_number_with_magnitude(raw_num: str, magnitude: str | None) -> float | None:
    cleaned = raw_num.replace(",", "").replace(" ", "").strip()
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if magnitude:
        mult = _MAGNITUDE_MULTIPLIERS.get(magnitude.lower())
        if mult:
            value *= mult
    return value


def parse_population(text: str) -> int | None:
    """Extract total population as an integer from a Wikipedia infobox population cell."""
    cleaned = clean_text(text)
    if not cleaned:
        return None

    # Remove parenthetical annotations like "(62nd)", "(2024 estimate)", "(de facto)".
    no_parens = re.sub(r"\([^)]*\)", " ", cleaned)

    # First check for explicit magnitude notation (e.g. "1.428 billion", "84.4 million").
    mag_match = re.search(
        r"(?<!\d)(\d{1,4}(?:[.,]\d+)?)\s*(billion|million|thousand)\b",
        no_parens,
        re.IGNORECASE,
    )
    if mag_match:
        val = _parse_number_with_magnitude(mag_match.group(1), mag_match.group(2))
        if val is not None and val >= 100:
            return int(round(val))

    # Otherwise look for formatted integer numbers (comma or space separated, or plain digits).
    candidates: list[int] = []
    for match in re.finditer(r"(?<!\d)(\d{1,3}(?:,\d{3})+|\d{3,10})(?!\d)", no_parens):
        raw = match.group(1)
        val = int(raw.replace(",", ""))
        # Skip standalone 4-digit calendar years (e.g. "2024 estimate" leaking into value cell).
        if "," not in raw and 1900 <= val <= 2099:
            # Check if the surrounding text looks like a year reference rather than a microstate pop.
            after = no_parens[match.end() : match.end() + 25].lower()
            before = no_parens[max(0, match.start() - 15) : match.start()].lower()
            if any(
                kw in after or kw in before
                for kw in ("census", "est", "estimate", "projection", "figure", "as of", "in ")
            ):
                continue
        candidates.append(val)

    if not candidates:
        return None

    # Prefer the first plausible non-year population value (Wikipedia puts primary figure first).
    return candidates[0]


def parse_area_km2(text: str) -> float | None:
    """Extract total area in km² from a Wikipedia infobox area cell."""
    cleaned = clean_text(text)
    if not cleaned:
        return None

    # Prefer explicit km² / km2 / square kilometres measurement.
    km_pattern = re.compile(
        r"(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
        r"\s*(million|thousand)?\s*"
        r"(?:km\s*2|km²|sq\s*km|square\s*kilomet(?:re|er)s?)\b",
        re.IGNORECASE,
    )
    km_match = km_pattern.search(cleaned)
    if km_match:
        val = _parse_number_with_magnitude(km_match.group(1), km_match.group(2))
        if val is not None and val > 0:
            return round(val, 2)

    # Fallback: convert square miles to km².
    mi_pattern = re.compile(
        r"(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
        r"\s*(million|thousand)?\s*"
        r"(?:sq\s*mi|mi\s*2|mi²|square\s*miles?)\b",
        re.IGNORECASE,
    )
    mi_match = mi_pattern.search(cleaned)
    if mi_match:
        val = _parse_number_with_magnitude(mi_match.group(1), mi_match.group(2))
        if val is not None and val > 0:
            return round(val * SQ_MI_TO_KM2, 2)

    return None


def parse_density_per_km2(text: str) -> float | None:
    """Extract population density in inhabitants per km²."""
    cleaned = clean_text(text)
    if not cleaned:
        return None

    # Prefer explicit /km² or per km² measurement.
    km_pattern = re.compile(
        r"(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
        r"\s*(?:/|per\s+)(?:km\s*2|km²|sq\s*km|square\s*kilomet(?:re|er))\b",
        re.IGNORECASE,
    )
    km_match = km_pattern.search(cleaned)
    if km_match:
        val = _parse_number_with_magnitude(km_match.group(1), None)
        if val is not None and val >= 0:
            return round(val, 2)

    # Fallback: convert /sq mi to /km².
    mi_pattern = re.compile(
        r"(\d{1,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?)"
        r"\s*(?:/|per\s+)(?:sq\s*mi|mi\s*2|mi²|square\s*mile)\b",
        re.IGNORECASE,
    )
    mi_match = mi_pattern.search(cleaned)
    if mi_match:
        val = _parse_number_with_magnitude(mi_match.group(1), None)
        if val is not None and val >= 0:
            return round(val / SQ_MI_TO_KM2, 2)

    return None


def _format_utc_offset(sign: str, hours: int, minutes: int) -> str | None:
    """Format a validated UTC offset into canonical UTC±HH:MM form."""
    if minutes not in (0, 15, 30, 45):
        return None
    total_minutes = hours * 60 + minutes
    if sign == "-":
        total_minutes = -total_minutes
    # Valid Earth UTC offsets span UTC-12:00 through UTC+14:00.
    if total_minutes < -12 * 60 or total_minutes > 14 * 60:
        return None
    if total_minutes == 0:
        return "UTC+00:00"
    canonical_sign = "+" if total_minutes > 0 else "-"
    abs_min = abs(total_minutes)
    return f"UTC{canonical_sign}{abs_min // 60:02d}:{abs_min % 60:02d}"


def _offset_sort_key(offset: str) -> int:
    sign = -1 if offset[3] == "-" else 1
    hh, mm = offset[4:].split(":")
    return sign * (int(hh) * 60 + int(mm))


def parse_timezones(text: str) -> list[str]:
    """Extract and normalize all UTC offsets from a Wikipedia timezone cell to UTC±HH:MM."""
    cleaned = clean_text(text)
    if not cleaned:
        return []

    found: set[str] = set()

    # 1. Ranges like "UTC+2 to +4", "UTC-10 to -5", "UTC+02:00 to UTC+12:00", "UTC-5 to -4".
    range_re = re.compile(
        r"(?:UTC|GMT)\s*([+-]|±)\s*(\d{1,2})(?::(\d{2}))?"
        r"\s*(?:to|-)\s*"
        r"(?:(?:UTC|GMT)\s*)?([+-]|±)\s*(\d{1,2})(?::(\d{2}))?",
        re.IGNORECASE,
    )
    for m in range_re.finditer(cleaned):
        s1, h1, m1 = m.group(1), int(m.group(2)), int(m.group(3) or 0)
        s2, h2, m2 = m.group(4), int(m.group(5)), int(m.group(6) or 0)
        s1 = "+" if s1 == "±" else s1
        s2 = "+" if s2 == "±" else s2
        start_fmt = _format_utc_offset(s1, h1, m1)
        end_fmt = _format_utc_offset(s2, h2, m2)
        if start_fmt:
            found.add(start_fmt)
        if end_fmt:
            found.add(end_fmt)
        # Expand whole-hour ranges (e.g. Russia UTC+2 to +12 -> +02:00..+12:00).
        if m1 == 0 and m2 == 0 and start_fmt and end_fmt:
            v1 = _offset_sort_key(start_fmt) // 60
            v2 = _offset_sort_key(end_fmt) // 60
            lo, hi = min(v1, v2), max(v1, v2)
            if hi - lo <= 16:
                for hr in range(lo, hi + 1):
                    sign = "-" if hr < 0 else "+"
                    fmt = _format_utc_offset(sign, abs(hr), 0)
                    if fmt:
                        found.add(fmt)

    # 2. Explicit offsets: "UTC+2", "UTC+05:30", "UTC-04:00", "UTC±00:00", "UTC+3/+4", "UTC+2, +3".
    utc_block_re = re.compile(
        r"(?:UTC|GMT)\s*([+-]|±)\s*(\d{1,2})(?::(\d{2}))?"
        r"((?:\s*[,/]\s*(?:(?:UTC|GMT)\s*)?(?:[+-]|±)\s*\d{1,2}(?::\d{2})?)*)",
        re.IGNORECASE,
    )
    single_offset_re = re.compile(r"([+-]|±)\s*(\d{1,2})(?::(\d{2}))?")

    for m in utc_block_re.finditer(cleaned):
        s = "+" if m.group(1) == "±" else m.group(1)
        fmt = _format_utc_offset(s, int(m.group(2)), int(m.group(3) or 0))
        if fmt:
            found.add(fmt)
        tail = m.group(4) or ""
        for sub in single_offset_re.finditer(tail):
            ss = "+" if sub.group(1) == "±" else sub.group(1)
            sub_fmt = _format_utc_offset(ss, int(sub.group(2)), int(sub.group(3) or 0))
            if sub_fmt:
                found.add(sub_fmt)

    # 3. Bare "UTC" or "GMT" without a sign/number (e.g. UK, Iceland, Ghana, Portugal).
    if re.search(r"\b(?:UTC|GMT)\b(?!\s*[+-±]\s*\d)", cleaned):
        found.add("UTC+00:00")

    return sorted(found, key=_offset_sort_key)


def _split_cell_entries(cell: Tag, *, strip_small: bool = False) -> list[str]:
    """Extract discrete entries from a Wikipedia infobox cell (lists, <br>, or block elements)."""
    cleaned_cell = strip_noise_elements(cell, strip_small=strip_small)

    # Prefer structured non-empty <li> elements when present; ignore empty list wrappers
    # (e.g. a <ul> that only contained decomposed coordinate spans).
    list_items = cleaned_cell.find_all("li")
    raw_entries: list[str] = []
    if list_items:
        for li in list_items:
            if li.find(["ul", "ol"]):
                direct_parts = [
                    child.get_text(" ", strip=True) if isinstance(child, Tag) else str(child)
                    for child in li.children
                    if not (isinstance(child, Tag) and child.name in ("ul", "ol"))
                ]
                txt = clean_text(" ".join(direct_parts))
            else:
                txt = clean_text(li.get_text(" ", strip=True))
            if txt:
                raw_entries.append(txt)

    if not raw_entries:
        # Insert explicit newline markers only for line-breaking tags (not inline <a>/<i>).
        for br in cleaned_cell.find_all("br"):
            br.replace_with("\n")
        for block in cleaned_cell.find_all(["div", "p"]):
            block.insert_before("\n")
            block.insert_after("\n")
        # Join inline elements with spaces so "Monaco (city-state)" stays on one line.
        text_with_breaks = cleaned_cell.get_text(" ")
        for line in text_with_breaks.splitlines():
            txt = clean_text(line)
            if txt:
                raw_entries.append(txt)

    return raw_entries


def clean_capitals(cell: Tag) -> list[str]:
    """Extract normalized capital city names from a Wikipedia infobox capital cell."""
    entries = _split_cell_entries(cell, strip_small=True)
    capitals: list[str] = []

    for entry in entries:
        # Split semicolon-delimited entries like "None (de jure); Bern (de facto)".
        for sub_entry in entry.split(";"):
            # Drop parenthetical annotations like "(de facto)", "(executive)", "(city-state)".
            cleaned = re.sub(r"\([^)]*\)", "", sub_entry)
            # Drop role prefixes like "Administrative:" or "De facto:".
            cleaned = re.sub(
                r"^(?:official|de\s+facto|de\s+jure|executive|legislative|judicial|administrative)\s*:\s*",
                "",
                cleaned,
                flags=re.IGNORECASE,
            )
            cleaned = re.sub(r"\s*[,;:/-]+\s*$", "", cleaned).strip()
            cleaned = " ".join(cleaned.split())
            if not cleaned:
                continue
            lower = cleaned.casefold()
            if lower in {"none", "n/a", "none official", "no official capital"}:
                continue
            # Skip coordinate-only or numeric-only leftovers.
            if re.fullmatch(r"[\d\s.,°′″NSEW/;:-]+", cleaned):
                continue
            capitals.append(cleaned)

    # Deduplicate preserving order.
    seen: set[str] = set()
    result: list[str] = []
    for cap in capitals:
        key = cap.casefold()
        if key not in seen:
            seen.add(key)
            result.append(cap)
    return result


def clean_languages(cell: Tag) -> list[str]:
    """Extract clean language names from a Wikipedia infobox language cell."""
    entries = _split_cell_entries(cell, strip_small=True)
    languages: list[str] = []

    for entry in entries:
        # Strip parenthetical notes like "(official)", "(92%)", "(de facto)".
        stripped = re.sub(r"\([^)]*\)", "", entry)
        # Split comma/semicolon-separated languages on the same line.
        parts = re.split(r"[,;•·]|\band\b", stripped)
        for part in parts:
            lang = clean_text(part).strip(" -:;/.")
            if not lang or len(lang) < 2:
                continue
            if _LANGUAGE_NOISE_PATTERNS.match(lang):
                continue
            # Ignore entries that are purely percentages or numbers.
            if re.fullmatch(r"[\d.,%\s-]+", lang):
                continue
            # Ignore generic footnote/header labels ending in colon or containing "below".
            if "see below" in lang.casefold() or "none at federal level" in lang.casefold():
                continue
            languages.append(lang)

    seen: set[str] = set()
    result: list[str] = []
    for lang in languages:
        key = lang.casefold()
        if key not in seen:
            seen.add(key)
            result.append(lang)
    return result


def clean_political_system(cell: Tag) -> str | None:
    """Extract a clean, readable political system / government description."""
    cleaned_cell = strip_noise_elements(cell, strip_small=False)
    for br in cleaned_cell.find_all("br"):
        br.replace_with(" ")
    text = clean_text(cleaned_cell.get_text(" ", strip=True))
    # Collapse spaces before punctuation.
    text = re.sub(r"\s+([,;:.])", r"\1", text)
    return text or None
