"""Polite HTTP client for Wikipedia with caching, rate limiting, and retries."""

from __future__ import annotations

import hashlib
import logging
import re
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

import httpx

from src.crawler.config import CrawlerConfig

logger = logging.getLogger(__name__)

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class WikipediaFetchError(RuntimeError):
    """Raised when a Wikipedia page cannot be retrieved after retries."""


class WikipediaClient:
    """HTTP client enforcing Wikimedia etiquette, local HTML caching, and retries."""

    def __init__(self, config: CrawlerConfig | None = None) -> None:
        self.config = config or CrawlerConfig()
        self._last_network_request_ts: float = 0.0
        self._client = httpx.Client(
            headers={
                "User-Agent": self.config.user_agent,
                "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
            },
            timeout=self.config.timeout_seconds,
            follow_redirects=True,
        )
        if self.config.use_cache:
            self.config.cache_dir.mkdir(parents=True, exist_ok=True)

    def __enter__(self) -> WikipediaClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _cache_path(self, url: str) -> Path:
        parsed = urlparse(url)
        slug = unquote(parsed.path.rsplit("/", maxsplit=1)[-1] or "index")
        safe_slug = re.sub(r"[^A-Za-z0-9._-]+", "_", slug)[:80]
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
        return self.config.cache_dir / f"{safe_slug}_{digest}.html"

    def _respect_rate_limit(self) -> None:
        if self.config.request_delay_seconds <= 0:
            return
        elapsed = time.monotonic() - self._last_network_request_ts
        remaining = self.config.request_delay_seconds - elapsed
        if remaining > 0:
            time.sleep(remaining)

    def fetch_html(self, url: str) -> str:
        """Fetch raw HTML for a Wikipedia URL, using disk cache when enabled."""
        cache_file = self._cache_path(url)
        if self.config.use_cache and not self.config.refresh_cache and cache_file.exists():
            logger.debug("Cache hit: %s", url)
            return cache_file.read_text(encoding="utf-8")

        last_exc: Exception | None = None
        for attempt in range(1, self.config.max_retries + 1):
            try:
                self._respect_rate_limit()
                response = self._client.get(url)
                self._last_network_request_ts = time.monotonic()

                if response.status_code == 200:
                    html = response.text
                    if self.config.use_cache:
                        cache_file.write_text(html, encoding="utf-8")
                    return html

                if response.status_code in RETRYABLE_STATUS_CODES:
                    retry_after = response.headers.get("Retry-After")
                    wait_s = (
                        float(retry_after)
                        if retry_after and retry_after.isdigit()
                        else self.config.backoff_factor * (2 ** (attempt - 1))
                    )
                    logger.warning(
                        "HTTP %s for %s (attempt %d/%d). Retrying in %.1fs...",
                        response.status_code,
                        url,
                        attempt,
                        self.config.max_retries,
                        wait_s,
                    )
                    time.sleep(wait_s)
                    continue

                raise WikipediaFetchError(f"Non-retryable HTTP {response.status_code} for {url}")

            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_exc = exc
                wait_s = self.config.backoff_factor * (2 ** (attempt - 1))
                logger.warning(
                    "Network error for %s (attempt %d/%d): %s. Retrying in %.1fs...",
                    url,
                    attempt,
                    self.config.max_retries,
                    exc,
                    wait_s,
                )
                time.sleep(wait_s)

        raise WikipediaFetchError(
            f"Failed to fetch {url} after {self.config.max_retries} attempts"
        ) from last_exc
