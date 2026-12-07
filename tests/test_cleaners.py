"""Unit tests for text cleaning and field normalization utilities."""

from __future__ import annotations

from bs4 import BeautifulSoup
import pytest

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


class TestCleanText:
    def test_strips_citations_and_normalizes_whitespace(self) -> None:
        raw = "Unitary\xa0semi-presidential[1][a]   republic [note 2]"
        assert clean_text(raw) == "Unitary semi-presidential republic"

    def test_normalizes_unicode_minus_and_dashes(self) -> None:
        assert clean_text("UTC\u22125 to \u20134") == "UTC-5 to -4"

    def test_strips_embedded_coordinates(self) -> None:
        raw = "Bucharest 44°25′N 26°06′E / 44.417°N 26.100°E"
        assert clean_text(raw) == "Bucharest"


class TestParsePopulation:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("19,053,815 (62nd)", 19_053_815),
            ("1.428 billion[1]", 1_428_000_000),
            ("84.4 million (2024 estimate)", 84_400_000),
            ("882[a]", 882),
            ("2024 estimate 12,345,678", 12_345_678),
            ("N/A", None),
            ("", None),
        ],
    )
    def test_parse_population_variants(self, raw: str, expected: int | None) -> None:
        assert parse_population(raw) == expected


class TestParseArea:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("238,397 km2 (92,046 sq mi) (81st)", 238397.0),
            ("0.49 km² (0.19 sq mi)", 0.49),
            ("9.98 million km2", 9_980_000.0),
            ("100 sq mi", 259.0),
            ("no area listed", None),
        ],
    )
    def test_parse_area_variants(self, raw: str, expected: float | None) -> None:
        assert parse_area_km2(raw) == expected


class TestParseDensity:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("79.9/km2 (206.9/sq mi) (132nd)", 79.9),
            ("18,446/km²", 18446.0),
            ("259 per sq mi", 100.0),
            ("unknown", None),
        ],
    )
    def test_parse_density_variants(self, raw: str, expected: float | None) -> None:
        assert parse_density_per_km2(raw) == expected


class TestParseTimezones:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("UTC+2 (EET)", ["UTC+02:00"]),
            ("UTC−5 (EST)", ["UTC-05:00"]),
            ("UTC+5:30 (IST)", ["UTC+05:30"]),
            ("UTC+5:45 (NPT)", ["UTC+05:45"]),
            ("UTC (GMT)", ["UTC+00:00"]),
            ("UTC±00:00", ["UTC+00:00"]),
            ("UTC+2 to +4", ["UTC+02:00", "UTC+03:00", "UTC+04:00"]),
            ("UTC−10 to −8", ["UTC-10:00", "UTC-09:00", "UTC-08:00"]),
            ("UTC+1, +2", ["UTC+01:00", "UTC+02:00"]),
            ("UTC+99", []),
        ],
    )
    def test_parse_timezones_variants(self, raw: str, expected: list[str]) -> None:
        assert parse_timezones(raw) == expected


class TestCellCleaners:
    def test_clean_capitals_single_with_coords(self) -> None:
        html = (
            '<td><a href="/wiki/Bucharest">Bucharest</a>'
            '<span class="geo-inline">44°25′N 26°06′E</span></td>'
        )
        td = BeautifulSoup(html, "lxml").find("td")
        assert td is not None
        assert clean_capitals(td) == ["Bucharest"]

    def test_clean_capitals_de_jure_none_and_de_facto(self) -> None:
        html = '<td>None (<i>de jure</i>); <a href="/wiki/Bern">Bern</a> (<i>de facto</i>)</td>'
        td = BeautifulSoup(html, "lxml").find("td")
        assert td is not None
        assert clean_capitals(td) == ["Bern"]

    def test_clean_capitals_multiple_list(self) -> None:
        html = (
            "<td><ul>"
            "<li>Pretoria <small>(executive)</small></li>"
            "<li>Cape Town <small>(legislative)</small></li>"
            "<li>Bloemfontein <small>(judicial)</small></li>"
            "</ul></td>"
        )
        td = BeautifulSoup(html, "lxml").find("td")
        assert td is not None
        assert clean_capitals(td) == ["Pretoria", "Cape Town", "Bloemfontein"]

    def test_clean_capitals_city_state(self) -> None:
        html = '<td><a href="/wiki/Monaco">Monaco</a> (<a href="/wiki/City-state">city-state</a>)</td>'
        td = BeautifulSoup(html, "lxml").find("td")
        assert td is not None
        assert clean_capitals(td) == ["Monaco"]

    def test_clean_capitals_with_empty_coordinate_list(self) -> None:
        html = (
            '<td><a href="/wiki/Monrovia">Monrovia</a><br/>'
            '<ul><li><span class="geo-inline">6°30′N 9°30′W</span></li></ul></td>'
        )
        td = BeautifulSoup(html, "lxml").find("td")
        assert td is not None
        assert clean_capitals(td) == ["Monrovia"]

    def test_clean_languages_strips_percentages_and_noise(self) -> None:
        html = (
            "<td><ul>"
            "<li>German (62%)<sup class='reference'>[1]</sup></li>"
            "<li>French (23%)</li>"
            "<li>Italian (8%)</li>"
            "<li>Romansh (0.5%)</li>"
            "<li>See below</li>"
            "</ul></td>"
        )
        td = BeautifulSoup(html, "lxml").find("td")
        assert td is not None
        assert clean_languages(td) == ["German", "French", "Italian", "Romansh"]

    def test_clean_political_system(self) -> None:
        html = (
            "<td>Unitary <a href='#'>semi-presidential</a><br/>"
            "republic<sup class='reference'>[3]</sup></td>"
        )
        td = BeautifulSoup(html, "lxml").find("td")
        assert td is not None
        assert clean_political_system(td) == "Unitary semi-presidential republic"
