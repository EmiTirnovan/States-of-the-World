"""Unit tests for sovereign state discovery and land border extraction."""

from __future__ import annotations

from src.crawler.discovery import extract_land_borders, extract_sovereign_states
from src.crawler.schemas import CountryLink

SOVEREIGN_STATES_HTML = """
<table class="wikitable">
  <tr><th></th><th>Short name or formal name</th><th>UN membership</th></tr>
  <tr>
    <th rowspan="2">R</th>
    <td><b><a href="https://en.wikipedia.org/wiki/Romania">Romania</a></b></td>
    <td>A UN member state</td>
  </tr>
  <tr>
    <td><b><a href="/wiki/Russia">Russia</a></b> – Russian Federation</td>
    <td>A UN member state</td>
  </tr>
  <tr>
    <th>U</th>
    <td><b><a href="https://en.wikipedia.org/wiki/Ukraine">Ukraine</a></b></td>
    <td>A UN member state</td>
  </tr>
  <tr>
    <th>J</th>
    <td><b><a href="https://en.wikipedia.org/wiki/Japan">Japan</a></b></td>
    <td>A UN member state</td>
  </tr>
  <tr>
    <th>B</th>
    <td><b><a href="https://en.wikipedia.org/wiki/The_Bahamas">Bahamas, The</a></b></td>
    <td>A UN member state</td>
  </tr>
  <tr>
    <th>N</th>
    <td><b><a href="https://en.wikipedia.org/wiki/Kingdom_of_the_Netherlands">Netherlands</a></b></td>
    <td>A UN member state</td>
  </tr>
</table>
"""

LAND_BORDERS_HTML = """
<table class="wikitable">
  <tr><th>Country</th><th>Total</th><th>Borders</th><th>Neighbours</th><th>List</th></tr>
  <tr><th>km</th><th>mi</th></tr>
  <tr>
    <td><b><a href="https://en.wikipedia.org/wiki/Romania">Romania</a></b></td>
    <td>2,508</td><td>1,558</td><td>5</td><td>5</td>
    <td>
      <a href="https://en.wikipedia.org/wiki/Ukraine">Ukraine</a>: 614 km
      <i><a href="https://en.wikipedia.org/wiki/Transnistria">Transnistria</a></i>: 0 km
    </td>
  </tr>
  <tr>
    <td><b><a href="https://en.wikipedia.org/wiki/Japan">Japan</a></b></td>
    <td>0</td><td>0</td><td>0</td><td>0</td>
    <td></td>
  </tr>
  <tr>
    <td><i><a href="https://en.wikipedia.org/wiki/Hong_Kong">Hong Kong</a></i></td>
    <td>30</td><td>19</td><td>1</td><td>1</td>
    <td><a href="https://en.wikipedia.org/wiki/China">China</a></td>
  </tr>
</table>
"""


def test_extract_sovereign_states_handles_rowspan_and_absolute_or_relative_links() -> None:
    states = extract_sovereign_states(SOVEREIGN_STATES_HTML)
    assert [s.name for s in states] == [
        "Romania",
        "Russia",
        "Ukraine",
        "Japan",
        "Bahamas",
        "Netherlands",
    ]
    assert states[0].url == "https://en.wikipedia.org/wiki/Romania"
    assert states[1].url == "https://en.wikipedia.org/wiki/Russia"
    assert states[5].url == "https://en.wikipedia.org/wiki/Netherlands"


def test_extract_land_borders_enforces_symmetry_and_ignores_non_sovereign_territories() -> None:
    countries = [
        CountryLink(name="Romania", url="https://en.wikipedia.org/wiki/Romania"),
        CountryLink(name="Ukraine", url="https://en.wikipedia.org/wiki/Ukraine"),
        CountryLink(name="Japan", url="https://en.wikipedia.org/wiki/Japan"),
    ]
    neighbors = extract_land_borders(LAND_BORDERS_HTML, countries)

    # Symmetry: Ukraine was not listed as its own row, yet receives Romania automatically.
    assert neighbors["Romania"] == ["Ukraine"]
    assert neighbors["Ukraine"] == ["Romania"]
    assert neighbors["Japan"] == []
