"""Safe, user-presentable LLM errors.

Messages never include the provider URL, upstream response body or exception
text. Routes map these to generic HTTP responses.
"""

from __future__ import annotations

from typing import Optional


class LLMError(Exception):
    error_code = "llm_error"
    http_status = 502

    def __init__(self, message: str = "AI provider error.", *, error_code: Optional[str] = None):
        super().__init__(message)
        if error_code:
            self.error_code = error_code


class LLMConfigurationError(LLMError):
    error_code = "llm_configuration_error"
    http_status = 503


class LLMUnavailableError(LLMError):
    error_code = "llm_unavailable"
    http_status = 503


class LLMTimeoutError(LLMError):
    error_code = "llm_timeout"
    http_status = 504


class LLMResponseError(LLMError):
    error_code = "llm_invalid_response"
    http_status = 502


class LLMModelNotFoundError(LLMError):
    error_code = "llm_model_not_found"
    http_status = 503
