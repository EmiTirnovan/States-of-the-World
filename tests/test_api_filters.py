"""Automated tests for Stage 4: advanced filters, dedicated routes, sorting, and stats."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.config import APIConfig
from src.api.query_utils import normalize_timezone_query
from src.db.config import DEFAULT_DATASET_PATH, DatabaseConfig
from src.db.populate import populate_database, populate_session
from src.db.session import create_db_engine, create_session_factory, init_db, session_scope
from tests.test_api_core import _build_sample_records


@pytest.fixture()
def api_client(tmp_path: Path) -> TestClient:
    db_url = f"sqlite:///{(tmp_path / 'api_filters.db').as_posix()}"
    engine = create_db_engine(db_url)
    init_db(engine, reset=True)
    factory = create_session_factory(engine)
    with session_scope(factory) as session:
        populate_session(session, _build_sample_records())
    engine.dispose()

    app = create_app(APIConfig(database_url=db_url))
    with TestClient(app) as client:
        yield client


class TestTimezoneNormalization:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("UTC+2", "UTC+02:00"),
            ("UTC+02:00", "UTC+02:00"),
            ("UTC 2", "UTC+02:00"),  # Unencoded '+' in URL query string
            ("+2", "UTC+02:00"),
            ("UTC-5", "UTC-05:00"),
            ("UTC−05:00", "UTC-05:00"),
            ("UTC+5:30", "UTC+05:30"),
            ("UTC+5:45", "UTC+05:45"),
            ("UTC", "UTC+00:00"),
            ("GMT", "UTC+00:00"),
            ("UTC±00:00", "UTC+00:00"),
        ],
    )
    def test_valid_timezones(self, raw: str, expected: str) -> None:
        assert normalize_timezone_query(raw) == expected

    @pytest.mark.parametrize("bad", ["", "UTC+99", "UTC+02:10", "MarsTime", "UTC-15"])
    def test_invalid_timezones_return_400(self, api_client: TestClient, bad: str) -> None:
        res = api_client.get("/countries", params={"timezone": bad})
        assert res.status_code == 400


class TestCountryFilters:
    def test_filter_by_timezone_query_and_dedicated_route(self, api_client: TestClient) -> None:
        # Query param with unencoded '+' (sent as space) and canonical format both match.
        r1 = api_client.get("/countries?timezone=UTC+2")
        assert r1.status_code == 200
        names1 = [c["name"] for c in r1.json()["items"]]
        assert names1 == ["Romania", "Russia", "Ukraine"]

        r2 = api_client.get("/countries/by-timezone/UTC+05:30")
        assert r2.status_code == 200
        assert [c["name"] for c in r2.json()["items"]] == ["India"]

        r3 = api_client.get("/countries/by-timezone/UTC-5")
        assert r3.status_code == 200
        assert [c["name"] for c in r3.json()["items"]] == ["Brazil", "Canada", "United States"]

    def test_filter_by_language_query_and_dedicated_route(self, api_client: TestClient) -> None:
        r1 = api_client.get("/countries", params={"language": "english"})
        assert r1.status_code == 200
        assert [c["name"] for c in r1.json()["items"]] == [
            "Canada",
            "India",
            "Singapore",
            "United States",
        ]

        r2 = api_client.get("/countries/by-language/Romanian")
        assert r2.status_code == 200
        assert [c["name"] for c in r2.json()["items"]] == ["Romania"]

    def test_filter_by_political_system_query_and_dedicated_route(
        self, api_client: TestClient
    ) -> None:
        r1 = api_client.get("/countries", params={"political_system": "monarchy"})
        assert r1.status_code == 200
        assert [c["name"] for c in r1.json()["items"]] == ["Canada", "Japan", "Monaco"]

        r2 = api_client.get("/countries/by-political-system/federal")
        assert r2.status_code == 200
        names = [c["name"] for c in r2.json()["items"]]
        assert set(names) == {"Brazil", "Canada", "India", "Nepal", "Russia", "United States"}

    def test_filter_by_neighbors_and_islands(self, api_client: TestClient) -> None:
        # Countries bordering China
        r1 = api_client.get("/countries", params={"neighbor": "china"})
        assert r1.status_code == 200
        assert [c["name"] for c in r1.json()["items"]] == ["India", "Nepal", "Russia"]

        # Dedicated /{name}/neighbors route
        r2 = api_client.get("/countries/China/neighbors")
        assert r2.status_code == 200
        body = r2.json()
        assert body["country"] == "China"
        assert body["neighbor_count"] == 3
        assert [n["name"] for n in body["neighbors"]] == ["India", "Nepal", "Russia"]

        # Island / 0-neighbor countries
        r3 = api_client.get("/countries", params={"has_neighbors": "false"})
        assert r3.status_code == 200
        assert [c["name"] for c in r3.json()["items"]] == ["Brazil", "Japan", "Monaco", "Singapore"]

        # Nonexistent country for /{name}/neighbors returns 404
        r4 = api_client.get("/countries/Narnia/neighbors")
        assert r4.status_code == 404

    def test_combined_filters_search_and_sorting(self, api_client: TestClient) -> None:
        # English-speaking republics with population >= 100M, sorted by population desc
        res = api_client.get(
            "/countries",
            params={
                "language": "English",
                "political_system": "Republic",
                "min_population": 100_000_000,
                "sort_by": "population",
                "order": "desc",
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["total"] == 2
        assert [c["name"] for c in data["items"]] == ["India", "United States"]

        # Search by capital name via `q`
        res_q = api_client.get("/countries", params={"q": "bucharest"})
        assert res_q.status_code == 200
        assert [c["name"] for c in res_q.json()["items"]] == ["Romania"]

        # Sort by neighbors_count desc
        res_nbrs = api_client.get(
            "/countries",
            params={"sort_by": "neighbors_count", "order": "desc", "limit": 3},
        )
        assert res_nbrs.status_code == 200
        assert res_nbrs.json()["items"][0]["name"] == "China"

    def test_invalid_numeric_range_returns_400(self, api_client: TestClient) -> None:
        res = api_client.get(
            "/countries",
            params={"min_population": 100_000_000, "max_population": 50_000},
        )
        assert res.status_code == 400
        assert "population" in res.json()["detail"].lower()


class TestStatsRoutes:
    def test_stats_summary(self, api_client: TestClient) -> None:
        res = api_client.get("/stats/summary")
        assert res.status_code == 200
        data = res.json()
        assert data["total_countries"] == 12
        assert data["island_countries_count"] == 4
        assert data["most_populated"]["name"] == "India"
        assert data["least_populated"]["name"] == "Monaco"
        assert data["largest_by_area"]["name"] == "Russia"
        assert data["smallest_by_area"]["name"] == "Monaco"
        assert data["most_dense"]["name"] == "Monaco"

    def test_stats_grouped_endpoints(self, api_client: TestClient) -> None:
        by_lang = api_client.get("/stats/by-language").json()
        assert by_lang["group_by"] == "language"
        assert by_lang["items"][0]["key"] == "English"
        assert by_lang["items"][0]["country_count"] == 4

        by_tz = api_client.get("/stats/by-timezone").json()
        assert by_tz["group_by"] == "timezone"
        top_tz_keys = {item["key"] for item in by_tz["items"][:2]}
        assert top_tz_keys == {"UTC-05:00", "UTC+02:00"}

        by_ps = api_client.get("/stats/by-political-system").json()
        assert by_ps["group_by"] == "political_system"
        assert by_ps["total_groups"] >= 1
        assert all(item["country_count"] >= 1 for item in by_ps["items"])


@pytest.mark.skipif(
    not DEFAULT_DATASET_PATH.exists(),
    reason="Stage 1 dataset data/countries.json not present",
)
def test_stage4_routes_against_full_195_countries_dataset(tmp_path: Path) -> None:
    db_url = f"sqlite:///{(tmp_path / 'full_api_stage4.db').as_posix()}"
    populate_database(
        DatabaseConfig(database_url=db_url, dataset_path=DEFAULT_DATASET_PATH),
        reset=True,
    )

    app = create_app(APIConfig(database_url=db_url))
    with TestClient(app) as client:
        # Romania's 5 neighbors
        ro_nbrs = client.get("/countries/Romania/neighbors")
        assert ro_nbrs.status_code == 200
        assert ro_nbrs.json()["neighbor_count"] == 5
        assert [n["name"] for n in ro_nbrs.json()["neighbors"]] == [
            "Bulgaria",
            "Hungary",
            "Moldova",
            "Serbia",
            "Ukraine",
        ]

        # All 37 island states
        islands = client.get("/countries", params={"has_neighbors": "false", "limit": 200})
        assert islands.status_code == 200
        assert islands.json()["total"] == 37

        # Global summary
        summary = client.get("/stats/summary").json()
        assert summary["total_countries"] == 195
        assert summary["island_countries_count"] == 37
        assert summary["most_populated"]["name"] == "India"
        assert summary["largest_by_area"]["name"] == "Russia"
        assert summary["most_dense"]["name"] == "Monaco"
