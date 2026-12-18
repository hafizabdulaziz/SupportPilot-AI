"""Safe web-search errors (never include query text, URLs or upstream bodies)."""

from __future__ import annotations


class WebSearchError(Exception):
    error_code = "web_search_error"

    def __init__(self, message: str = "Web search error.", *, error_code: str | None = None):
        super().__init__(message)
        if error_code:
            self.error_code = error_code


class WebSearchConfigurationError(WebSearchError):
    error_code = "web_search_not_configured"


class WebSearchUnavailableError(WebSearchError):
    error_code = "web_search_unavailable"


class WebSearchTimeoutError(WebSearchError):
    error_code = "web_search_timeout"


class WebSearchResponseError(WebSearchError):
    error_code = "web_search_invalid_response"


class WebSearchPrivacyError(WebSearchError):
    error_code = "web_search_private_data_blocked"
