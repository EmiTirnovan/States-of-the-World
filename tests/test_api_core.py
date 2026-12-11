"""Automated tests for Stage 3: FastAPI setup and core GET routes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.config import APIConfig
from src.crawler.schemas import CountryRecord
from src.db.config import DEFAULT_DATASET_PATH, DatabaseConfig
from src.db.populate import populate_database, populate_session
from src.db.session import create_db_engine, create_session_factory, init_db, session_scope


def _build_sample_records() -> list[CountryRecord]:
    """12 deterministic sovereign states covering varied populations, densities, and relations."""
    raw = [
        ("India", ["New Delhi"], 1_480_000_000, 3_287_263.0, 450.2, ["China", "Nepal"], ["Hindi", "English"], ["UTC+05:30"], "Federal parliamentary republic"),
        ("China", ["Beijing"], 1_404_890_000, 9_596_961.0, 146.4, ["India", "Nepal", "Russia"], ["Mandarin"], ["UTC+08:00"], "Unitary Marxist-Leninist one-party socialist republic"),
        ("United States", ["Washington, D.C."], 341_784_857, 9_833_520.0, 34.8, ["Canada"], ["English"], ["UTC-08:00", "UTC-05:00"], "Federal presidential republic"),
        ("Brazil", ["Brasília"], 214_211_951, 8_510_346.0, 25.2, [], ["Portuguese"], ["UTC-05:00", "UTC-03:00"], "Federal presidential republic"),
        ("Russia", ["Moscow"], 146_028_325, 17_098_246.0, 8.5, ["China", "Ukraine"], ["Russian"], ["UTC+02:00", "UTC+03:00", "UTC+12:00"], "Federal semi-presidential republic"),
        ("Japan", ["Tokyo"], 122_950_000, 377_975.0, 325.3, [], ["Japanese"], ["UTC+09:00"], "Unitary parliamentary constitutional monarchy"),
        ("Canada", ["Ottawa"], 41_000_000, 9_984_670.0, 4.1, ["United States"], ["English", "French"], ["UTC-08:00", "UTC-05:00"], "Federal parliamentary constitutional monarchy"),
        ("Ukraine", ["Kyiv"], 36_000_000, 603_628.0, 59.6, ["Romania", "Russia"], ["Ukrainian"], ["UTC+02:00"], "Unitary semi-presidential republic"),
        ("Nepal", ["Kathmandu"], 31_122_387, 147_181.0, 211.5, ["China", "India"], ["Nepali"], ["UTC+05:45"], "Federal parliamentary republic"),
        ("Romania", ["Bucharest"], 19_041_322, 238_397.0, 79.9, ["Ukraine"], ["Romanian"], ["UTC+02:00"], "Unitary semi-presidential republic"),
        ("Singapore", ["Singapore"], 6_110_200, 744.3, 8_209.3, [], ["English", "Malay", "Mandarin", "Tamil"], ["UTC+08:00"], "Unitary parliamentary republic"),
        ("Monaco", ["Monaco"], 38_857, 2.08, 18_681.3, [], ["French"], ["UTC+01:00"], "Unitary parliamentary semi-constitutional monarchy"),
    ]
    return [
        CountryRecord(
            name=name,
            capital=cap,
            population=pop,
            area=area,
            density=dens,
            neighbors=nbrs,
            languages=langs,
            timezones=tzs,
            political_system=ps,
            wikipedia_url=f"https://en.wikipedia.org/wiki/{name.replace(' ', '_')}",
        )
        for name, cap, pop, area, dens, nbrs, langs, tzs, ps in raw
    ]


@pytest.fixture()
def api_client(tmp_path: Path) -> TestClient:
    db_url = f"sqlite:///{(tmp_path / 'api_core.db').as_posix()}"
    engine = create_db_engine(db_url)
    init_db(engine, reset=True)
    factory = create_session_factory(engine)
    with session_scope(factory) as session:
        populate_session(session, _build_sample_records())
    engine.dispose()

    app = create_app(APIConfig(database_url=db_url))
    with TestClient(app) as client:
        yield client


def test_health_endpoint(api_client: TestClient) -> None:
    response = api_client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload == {"status": "ok", "database": "connected", "total_countries": 12}


def test_top_10_population_returns_descending_top_10(api_client: TestClient) -> None:
    response = api_client.get("/top-10-population")
    assert response.status_code == 200
    data = response.json()
    assert data["metric"] == "population"
    assert data["count"] == 10
    names = [item["name"] for item in data["items"]]
    assert names[0] == "India"
    assert names[1] == "China"
    assert names[2] == "United States"
    assert "Monaco" not in names
    assert "Singapore" not in names
    populations = [item["population"] for item in data["items"]]
    assert populations == sorted(populations, reverse=True)


def test_top_10_density_returns_descending_top_10(api_client: TestClient) -> None:
    response = api_client.get("/top-10-density")
    assert response.status_code == 200
    data = response.json()
    assert data["metric"] == "density"
    assert data["count"] == 10
    names = [item["name"] for item in data["items"]]
    assert names[0] == "Monaco"
    assert names[1] == "Singapore"
    assert names[2] == "India"
    assert "Canada" not in names
    assert "Russia" not in names
    densities = [item["density"] for item in data["items"]]
    assert densities == sorted(densities, reverse=True)


def test_list_countries_pagination(api_client: TestClient) -> None:
    page1 = api_client.get("/countries?limit=5&offset=0")
    assert page1.status_code == 200
    d1 = page1.json()
    assert d1["total"] == 12
    assert d1["limit"] == 5
    assert d1["offset"] == 0
    assert len(d1["items"]) == 5
    assert [c["name"] for c in d1["items"]] == ["Brazil", "Canada", "China", "India", "Japan"]

    page2 = api_client.get("/countries?limit=5&offset=5")
    assert page2.status_code == 200
    d2 = page2.json()
    assert len(d2["items"]) == 5
    assert d2["items"][0]["name"] == "Monaco"


def test_get_country_by_name_case_insensitive_and_404(api_client: TestClient) -> None:
    res = api_client.get("/countries/romania")
    assert res.status_code == 200
    body = res.json()
    assert body["name"] == "Romania"
    assert body["capital"] == ["Bucharest"]
    assert body["languages"] == ["Romanian"]
    assert body["timezones"] == ["UTC+02:00"]
    assert body["neighbors"] == ["Ukraine"]

    missing = api_client.get("/countries/Atlantis")
    assert missing.status_code == 404
    assert "not found" in missing.json()["detail"].lower()


def test_openapi_docs_available(api_client: TestClient) -> None:
    schema = api_client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json()["paths"]
    assert "/health" in paths
    assert "/top-10-population" in paths
    assert "/top-10-density" in paths
    assert "/countries" in paths
    assert "/countries/{name}" in paths


@pytest.mark.skipif(
    not DEFAULT_DATASET_PATH.exists(),
    reason="Stage 1 dataset data/countries.json not present",
)
def test_stage3_routes_against_full_195_countries_dataset(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'full_api.db').as_posix()}"
    populate_database(DatabaseConfig(database_url=db_url, dataset_path=DEFAULT_DATASET_PATH), reset=True)

    app = create_app(APIConfig(database_url=db_url))
    with TestClient(app) as client:
        assert client.get("/health").json()["total_countries"] == 195

        top_pop = client.get("/top-10-population").json()["items"]
        assert len(top_pop) == 10
        assert top_pop[0]["name"] == "India"
        assert top_pop[1]["name"] == "China"

        top_dens = client.get("/top-10-density").json()["items"]
        assert len(top_dens) == 10
        assert top_dens[0]["name"] == "Monaco"
        assert top_dens[1]["name"] == "Singapore"
