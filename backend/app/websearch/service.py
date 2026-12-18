"""Web-search service with a strict public-query boundary.

Only the explicit query text is sent to the provider. Conversation history,
user memory, company records and tool output are never included.
"""

from __future__ import annotations

import re
from typing import Optional

from app.config import Settings, settings as app_settings
from app.websearch.contracts import WebSearchOutcome
from app.websearch.errors import (
    WebSearchConfigurationError,
    WebSearchPrivacyError,
)
from app.websearch.providers import BaseWebSearchProvider, create_web_search_provider

_PRIVATE_DATA_RE = re.compile(
    r"(@|"
    r"\bORD-\d|"
    r"\bCUST-\d|"
    r"\border\s*#?\s*\d|"
    r"\binvoice\s*#?\s*\d|"
    r"\b\d{7,}\b)",
    re.IGNORECASE,
)


def validate_public_query(query: str) -> str:
    """Rejects obvious tenant/account identifiers before any network call."""
    clean = " ".join((query or "").split())
    if len(clean) < 2:
        raise WebSearchConfigurationError("A web search query is required.")
    if len(clean) > 300:
        clean = clean[:300].rstrip()
    if _PRIVATE_DATA_RE.search(clean):
        raise WebSearchPrivacyError(
            "Web search cannot include account identifiers or private data."
        )
    return clean


class WebSearchService:
    def __init__(self, config: Optional[Settings] = None) -> None:
        self.config = config or app_settings
        self._provider: Optional[BaseWebSearchProvider] = None

    def is_configured(self) -> bool:
        return bool(
            (self.config.web_search_provider or "").strip()
            and (self.config.searxng_base_url or "").strip()
        )

    def provider(self) -> BaseWebSearchProvider:
        if self._provider is None:
            self._provider = create_web_search_provider(
                provider_name=self.config.web_search_provider,
                base_url=self.config.searxng_base_url,
                timeout_seconds=self.config.web_search_timeout_seconds,
            )
        return self._provider

    def status(self) -> dict:
        return {
            "configured": self.is_configured(),
            "provider": (self.config.web_search_provider or "").strip().lower() or None,
        }

    def search(self, query: str, *, max_results: Optional[int] = None) -> WebSearchOutcome:
        # Privacy validation happens before any provider/configuration access
        # so private identifiers are rejected even when search is disabled.
        clean = validate_public_query(query)
        if not self.is_configured():
            raise WebSearchConfigurationError("Web search is not configured.")
        limit = max_results if max_results is not None else self.config.web_search_max_results
        try:
            bounded = max(1, min(int(limit), 10))
        except (TypeError, ValueError):
            bounded = 5
        return self.provider().search(clean, max_results=bounded)


web_search_service = WebSearchService()
