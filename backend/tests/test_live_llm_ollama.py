"""Opt-in live check against the local Ollama runtime.

Run with:
    SUPPORTPILOT_LIVE_OLLAMA=1 python -m pytest tests/test_live_llm_ollama.py -q

No model is downloaded and no Ollama configuration is changed.
"""

from __future__ import annotations

import os

import pytest

from app.llm.contracts import ChatMessage
from app.llm.service import LLMService

pytestmark = pytest.mark.skipif(
    os.environ.get("SUPPORTPILOT_LIVE_OLLAMA") != "1",
    reason="Set SUPPORTPILOT_LIVE_OLLAMA=1 to run the local Ollama live check.",
)


def test_local_ollama_generates_a_real_response():
    service = LLMService()
    status = service.status()
    assert status.available, status.error_code
    assert status.model

    response = service.chat(
        [
            ChatMessage("system", "You are a concise assistant."),
            ChatMessage("user", "Reply with one short sentence about support operations."),
        ]
    )
    assert response.content.strip()
    assert response.provider == "ollama"
    assert response.model
