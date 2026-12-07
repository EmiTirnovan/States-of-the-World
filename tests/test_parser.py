"""Unit tests for country infobox parsing and Pydantic schema validation."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from src.crawler.parser import parse_country_page
from src.crawler.schemas import CountryRecord

ROMANIA_INFOBOX_HTML = """
<html><body>
<table class="infobox ib-country vcard">
  <tr>
    <th>Capital and largest city</th>
    <td><a href="/wiki/Bucharest">Bucharest</a><span class="geo-inline">44°25′N 26°06′E</span></td>
  </tr>
  <tr>
    <th>Official languages</th>
    <td><a href="/wiki/Romanian_language">Romanian</a><sup class="reference">[1]</sup></td>
  </tr>
  <tr>
    <th>Government</th>
    <td>Unitary semi-presidential republic<sup class="reference">[2]</sup></td>
  </tr>
  <tr class="mergedtoprow"><th colspan="2">Area</th></tr>
  <tr class="mergedrow">
    <th>• Total</th>
    <td>238,397 km<sup>2</sup> (92,046 sq mi) (81st)</td>
  </tr>
  <tr class="mergedbottomrow">
    <th>• Water (%)</th>
    <td>3.0</td>
  </tr>
  <tr class="mergedtoprow"><th colspan="2">Population</th></tr>
  <tr class="mergedrow">
    <th>• 2024 estimate</th>
    <td>19,064,409 (62nd)</td>
  </tr>
  <tr class="mergedbottomrow">
    <th>• Density</th>
    <td>79.9/km<sup>2</sup> (206.9/sq mi)</td>
  </tr>
  <tr>
    <th>Time zone</th>
    <td>UTC+2 (EET)</td>
  </tr>
  <tr class="mergedbottomrow">
    <th>• Summer (DST)</th>
    <td>UTC+3 (EEST)</td>
  </tr>
</table>
</body></html>
"""

MISSING_DENSITY_HTML = """
<html><body>
<table class="infobox ib-country">
  <tr><th>Capital</th><td>Testville</td></tr>
  <tr class="mergedtoprow"><th colspan="2">Area</th></tr>
  <tr class="mergedbottomrow"><th>• Total</th><td>1,000 km<sup>2</sup></td></tr>
  <tr class="mergedtoprow"><th colspan="2">Population</th></tr>
  <tr class="mergedbottomrow"><th>• 2025 census</th><td>250,000</td></tr>
</table>
</body></html>
"""


def test_parse_country_page_extracts_all_fields() -> None:
    record = parse_country_page(
        html=ROMANIA_INFOBOX_HTML,
        name="Romania",
        url="https://en.wikipedia.org/wiki/Romania",
        neighbors=["Ukraine", "Bulgaria", "Romania", "Hungary"],
    )

    assert record.name == "Romania"
    assert record.capital == ["Bucharest"]
    assert record.population == 19_064_409
    assert record.area == 238_397.0
    assert record.density == 79.9
    # Self-reference removed and sorted alphabetically
    assert record.neighbors == ["Bulgaria", "Hungary", "Ukraine"]
    assert record.languages == ["Romanian"]
    assert record.timezones == ["UTC+02:00"]
    assert record.political_system == "Unitary semi-presidential republic"


def test_parse_country_page_computes_missing_density_automatically() -> None:
    record = parse_country_page(
        html=MISSING_DENSITY_HTML,
        name="Testland",
        url="https://en.wikipedia.org/wiki/Testland",
    )
    assert record.population == 250_000
    assert record.area == 1_000.0
    assert record.density == 250.0


def test_parse_country_page_without_infobox_returns_minimal_record() -> None:
    record = parse_country_page(
        html="<html><body><p>No infobox here</p></body></html>",
        name="EmptyState",
        url="https://en.wikipedia.org/wiki/EmptyState",
        neighbors=["Romania"],
    )
    assert record.name == "EmptyState"
    assert record.capital == []
    assert record.population is None
    assert record.neighbors == ["Romania"]


def test_parse_country_page_falls_back_to_recognised_languages_when_official_is_none() -> None:
    html = """
    <html><body>
    <table class="infobox ib-country">
      <tr><th>Capital</th><td>Sarajevo</td></tr>
      <tr><th>Official languages</th><td>None<sup class="reference">[1]</sup></td></tr>
      <tr><th>Recognised regional languages</th><td><ul><li>Bosnian</li><li>Croatian</li><li>Serbian</li></ul></td></tr>
    </table>
    </body></html>
    """
    record = parse_country_page(
        html=html,
        name="Bosnia and Herzegovina",
        url="https://en.wikipedia.org/wiki/Bosnia_and_Herzegovina",
    )
    assert record.languages == ["Bosnian", "Croatian", "Serbian"]


def test_parse_country_page_handles_combined_official_and_recognised_label() -> None:
    html = """
    <html><body>
    <table class="infobox ib-country">
      <tr><th>Official languages and recognised national languages</th><td>Sinhala<br/>Tamil</td></tr>
    </table>
    </body></html>
    """
    record = parse_country_page(
        html=html,
        name="Sri Lanka",
        url="https://en.wikipedia.org/wiki/Sri_Lanka",
    )
    assert record.languages == ["Sinhala", "Tamil"]


def test_country_record_rejects_invalid_numeric_bounds() -> None:
    with pytest.raises(ValidationError):
        CountryRecord(
            name="BadPop",
            population=-10,
            wikipedia_url="https://en.wikipedia.org/wiki/BadPop",
        )

    with pytest.raises(ValidationError):
        CountryRecord(
            name="BadArea",
            area=0.0,
            wikipedia_url="https://en.wikipedia.org/wiki/BadArea",
        )
