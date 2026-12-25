"""Shared LLM bounds for the customer-facing assistants.

The support assistant (company support chat and discovery assistant) uses a
shorter max output token limit than the general LLM service. The overall
timeout is the maximum of the support timeout and the stream timeout so a
valid streamed response is not cut off before the portal's total stream
timeout.
"""

from __future__ import annotations

from typing import Tuple

from app.config import settings


def support_llm_limits() -> Tuple[int, float]:
    """Returns the (max_output_tokens, timeout_seconds) bounds for the
    customer-facing support and discovery assistants."""
    try:
        max_tokens = int(settings.llm_support_max_output_tokens)
    except (TypeError, ValueError):
        max_tokens = 180
    try:
        timeout = max(
            float(settings.llm_support_timeout_seconds),
            float(settings.llm_stream_timeout_seconds),
        )
    except (TypeError, ValueError):
        timeout = 70.0
    return max(32, min(max_tokens, 1024)), max(5.0, min(timeout, 300.0))
