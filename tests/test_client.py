"""Unit tests for the WikipediaClient caching and retry logic (fully offline)."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from src.crawler.client import WikipediaClient, WikipediaFetchError
from src.crawler.config import CrawlerConfig


def test_client_caches_html_and_respects_refresh_flag(tmp_path: Path) -> None:
    call_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        return httpx.Response(200, text=f"<html>visit {call_count}</html>")

    cfg = CrawlerConfig(
        cache_dir=tmp_path / "cache",
        request_delay_seconds=0.0,
        use_cache=True,
        refresh_cache=False,
    )
    client = WikipediaClient(cfg)
    client._client = httpx.Client(transport=httpx.MockTransport(handler))

    url = "https://en.wikipedia.org/wiki/Romania"
    first = client.fetch_html(url)
    second = client.fetch_html(url)
    assert first == "<html>visit 1</html>"
    assert second == "<html>visit 1</html>"
    assert call_count == 1
    client.close()

    # With refresh_cache=True, the network is queried again and cache is updated.
    cfg_refresh = CrawlerConfig(
        cache_dir=tmp_path / "cache",
        request_delay_seconds=0.0,
        use_cache=True,
        refresh_cache=True,
    )
    client2 = WikipediaClient(cfg_refresh)
    client2._client = httpx.Client(transport=httpx.MockTransport(handler))
    refreshed = client2.fetch_html(url)
    assert refreshed == "<html>visit 2</html>"
    assert call_count == 2
    client2.close()


def test_client_retries_on_503_and_raises_on_404(tmp_path: Path) -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if str(request.url).endswith("Flaky"):
            if attempts < 2:
                return httpx.Response(503, text="Service Unavailable")
            return httpx.Response(200, text="<html>recovered</html>")
        return httpx.Response(404, text="Not Found")

    cfg = CrawlerConfig(
        cache_dir=tmp_path / "cache",
        request_delay_seconds=0.0,
        backoff_factor=0.01,
        max_retries=3,
    )
    client = WikipediaClient(cfg)
    client._client = httpx.Client(transport=httpx.MockTransport(handler))

    assert client.fetch_html("https://en.wikipedia.org/wiki/Flaky") == "<html>recovered</html>"
    assert attempts == 2

    with pytest.raises(WikipediaFetchError):
        client.fetch_html("https://en.wikipedia.org/wiki/Missing")

    client.close()
