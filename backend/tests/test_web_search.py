"""Web-search provider boundary: parsing, sanitization and privacy."""

from __future__ import annotations

import pytest
import requests

from app.config import Settings
from app.websearch.errors import (
    WebSearchPrivacyError,
    WebSearchTimeoutError,
    WebSearchUnavailableError,
)
from app.websearch.providers import SearxngProvider
from app.websearch.service import WebSearchService, validate_public_query


class _FakeResponse:
    def __init__(self, status_code: int, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _provider() -> SearxngProvider:
    return SearxngProvider(base_url="http://127.0.0.1:8888", timeout_seconds=5)


def test_searxng_results_are_validated_sanitized_bounded_and_deduped(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _FakeResponse(
            200,
            {
                "results": [
                    {
                        "title": "<b>FastAPI</b> docs",
                        "url": "https://fastapi.tiangolo.com/",
                        "content": "<p>Modern   web framework.</p>",
                    },
                    {
                        "title": "duplicate",
                        "url": "https://fastapi.tiangolo.com/",
                        "content": "ignored",
                    },
                    {"title": "bad", "url": "javascript:alert(1)", "content": "ignored"},
                    {
                        "title": "Second",
                        "url": "https://example.com/second",
                        "content": "Second result",
                    },
                ]
            },
        )

    monkeypatch.setattr(requests, "get", fake_get)
    outcome = _provider().search("fastapi documentation", max_results=2)

    assert captured["url"].endswith("/search")
    assert captured["params"]["q"] == "fastapi documentation"
    assert captured["params"]["format"] == "json"
    assert captured["timeout"] == 5
    assert [result.url for result in outcome.results] == [
        "https://fastapi.tiangolo.com/",
        "https://example.com/second",
    ]
    assert outcome.results[0].title == "FastAPI docs"
    assert outcome.results[0].snippet == "Modern web framework."
    assert len(outcome.results) == 2


def test_searxng_failures_are_generic(monkeypatch):
    def timeout(*args, **kwargs):
        raise requests.Timeout("upstream detail")

    monkeypatch.setattr(requests, "get", timeout)
    with pytest.raises(WebSearchTimeoutError) as excinfo:
        _provider().search("hello world", max_results=3)
    assert "upstream detail" not in str(excinfo.value)

    def unavailable(*args, **kwargs):
        raise requests.ConnectionError("http://127.0.0.1:8888 refused")

    monkeypatch.setattr(requests, "get", unavailable)
    with pytest.raises(WebSearchUnavailableError) as excinfo2:
        _provider().search("hello world", max_results=3)
    assert "8888" not in str(excinfo2.value)

    monkeypatch.setattr(requests, "get", lambda *args, **kwargs: _FakeResponse(500, {}))
    with pytest.raises(WebSearchUnavailableError):
        _provider().search("hello world", max_results=3)


def test_private_identifiers_never_reach_the_search_provider():
    for query in (
        "contact me at owner@example.com",
        "where is ORD-1042",
        "CUST-1001 order",
        "order 12345",
        "invoice #98765",
        "call 123456789",
    ):
        with pytest.raises(WebSearchPrivacyError):
            validate_public_query(query)

    assert validate_public_query("  what   is FastAPI ") == "what is FastAPI"

    called = {"count": 0}

    def fake_get(*args, **kwargs):
        called["count"] += 1
        return _FakeResponse(200, {"results": []})

    # The privacy guard runs before provider construction/network access.
    service = WebSearchService(
        Settings(web_search_provider="searxng", searxng_base_url="http://127.0.0.1:8888")
    )
    import app.websearch.providers as providers_module

    original = providers_module.requests.get
    providers_module.requests.get = fake_get
    try:
        with pytest.raises(WebSearchPrivacyError):
            service.search("email owner@example.com")
        assert called["count"] == 0
    finally:
        providers_module.requests.get = original
