"""Web-search provider abstraction.

Only a self-hosted SearXNG JSON endpoint is implemented. The provider receives
one explicit, sanitized query string - never conversation history, tenant
records or user memory.
"""

from __future__ import annotations

import logging
import re
import time
from typing import List
from urllib.parse import urlparse

import requests

from app.websearch.contracts import WebSearchOutcome, WebSearchResult
from app.websearch.errors import (
    WebSearchConfigurationError,
    WebSearchResponseError,
    WebSearchTimeoutError,
    WebSearchUnavailableError,
)

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MAX_RESULTS = 10


def _clean_text(value: object, limit: int) -> str:
    text = _TAG_RE.sub(" ", str(value or ""))
    text = _CONTROL_RE.sub(" ", text)
    text = " ".join(text.split())
    return text[:limit].rstrip()


def _validate_base_url(raw: str) -> str:
    value = (raw or "").strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise WebSearchConfigurationError("Web search provider URL is not configured.")
    if parsed.username or parsed.password:
        raise WebSearchConfigurationError("Web search provider URL is not configured.")
    return value


class BaseWebSearchProvider:
    provider_id = "base"

    def search(self, query: str, *, max_results: int) -> WebSearchOutcome:  # pragma: no cover
        raise NotImplementedError


class SearxngProvider(BaseWebSearchProvider):
    provider_id = "searxng"

    def __init__(self, *, base_url: str, timeout_seconds: float = 8.0) -> None:
        self.base_url = _validate_base_url(base_url)
        try:
            timeout = float(timeout_seconds)
        except (TypeError, ValueError) as exc:
            raise WebSearchConfigurationError("Web search timeout is invalid.") from exc
        if timeout <= 0:
            raise WebSearchConfigurationError("Web search timeout must be positive.")
        self.timeout_seconds = min(timeout, 30.0)

    def search(self, query: str, *, max_results: int) -> WebSearchOutcome:
        clean_query = " ".join((query or "").split())
        if not clean_query:
            raise WebSearchConfigurationError("A web search query is required.")
        limit = max(1, min(int(max_results), _MAX_RESULTS))
        started = time.monotonic()
        try:
            response = requests.get(
                f"{self.base_url}/search",
                params={
                    "q": clean_query,
                    "format": "json",
                    "language": "en",
                    "safesearch": "1",
                },
                headers={"Accept": "application/json"},
                timeout=self.timeout_seconds,
                allow_redirects=False,
            )
        except requests.Timeout as exc:
            raise WebSearchTimeoutError("Web search timed out.") from exc
        except requests.RequestException as exc:
            raise WebSearchUnavailableError("Web search is unavailable.") from exc

        if response.status_code < 200 or response.status_code >= 300:
            raise WebSearchUnavailableError("Web search provider returned an error.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise WebSearchResponseError("Web search returned invalid JSON.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise WebSearchResponseError("Web search returned an unexpected response.")

        results: List[WebSearchResult] = []
        seen: set[str] = set()
        for item in payload["results"]:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            parsed = urlparse(url)
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.netloc
                or parsed.username
                or parsed.password
                or len(url) > 2048
                or url in seen
            ):
                continue
            title = _clean_text(item.get("title"), 200) or parsed.netloc
            snippet = _clean_text(item.get("content"), 500)
            seen.add(url)
            results.append(WebSearchResult(title=title, url=url, snippet=snippet))
            if len(results) >= limit:
                break

        duration_ms = int((time.monotonic() - started) * 1000)
        logger.info(
            "websearch.completed provider=%s results=%s duration_ms=%s",
            self.provider_id,
            len(results),
            duration_ms,
        )
        return WebSearchOutcome(
            query=clean_query,
            provider=self.provider_id,
            results=results,
            duration_ms=duration_ms,
        )


def create_web_search_provider(
    *, provider_name: str, base_url: str, timeout_seconds: float
) -> BaseWebSearchProvider:
    name = (provider_name or "").strip().lower()
    if not name:
        raise WebSearchConfigurationError("Web search is not configured.")
    if name == "searxng":
        return SearxngProvider(base_url=base_url, timeout_seconds=timeout_seconds)
    raise WebSearchConfigurationError("Configured web-search provider is not supported.")
