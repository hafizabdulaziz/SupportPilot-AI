"""Transport-level tests for the real Ollama LLM provider.

HTTP is the only mocked boundary here. The application itself never contains a
mock AI implementation.
"""

from __future__ import annotations

import json
import logging

import pytest
import requests

from app.config import Settings
from app.llm.contracts import ChatMessage, ModelInfo
from app.llm.errors import (
    LLMConfigurationError,
    LLMModelNotFoundError,
    LLMResponseError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.llm.providers import (
    GeminiChatProvider,
    OllamaChatProvider,
    parse_parameter_billions,
)
from app.llm.service import LLMService


class _FakeResponse:
    def __init__(self, status_code: int, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _provider() -> OllamaChatProvider:
    return OllamaChatProvider(
        base_url="http://127.0.0.1:11434",
        timeout_seconds=10,
        health_timeout_seconds=2,
    )


def _messages():
    return [
        ChatMessage("system", "You are a support assistant."),
        ChatMessage("user", "Hello"),
    ]


def _models():
    return [
        ModelInfo("llama3.2:1b-instruct-q4_K_M", 807_709_787, 1.0, "llama"),
        ModelInfo("llama3.2:3b", 2_019_393_189, 3.2, "llama"),
        ModelInfo("nomic-embed-text:latest", 274_000_000, 0.1, "bert"),
    ]


def test_parameter_size_parsing():
    assert parse_parameter_billions({"parameter_size": "3.2B"}) == 3.2
    assert parse_parameter_billions({"parameter_size": "700M"}) == 0.7
    assert parse_parameter_billions({"parameter_size": "n/a"}) is None
    assert parse_parameter_billions(None) is None


def test_model_resolution_prefers_strongest_installed_chat_model():
    service = LLMService(
        config=Settings(
            llm_model="",
            llm_model_preferences="does-not-exist:1b",
            llm_max_parameters_b=8,
        )
    )
    assert service.resolve_model(_models()) == "llama3.2:3b"


def test_configured_model_wins_when_installed():
    service = LLMService(
        config=Settings(
            llm_model="llama3.2:1b-instruct-q4_K_M",
            llm_model_preferences="llama3.2:3b",
        )
    )
    assert service.resolve_model(_models()) == "llama3.2:1b-instruct-q4_K_M"


def test_preference_list_wins_before_size_ranking():
    service = LLMService(
        config=Settings(
            llm_model="",
            llm_model_preferences="llama3.2:1b-instruct-q4_K_M,llama3.2:3b",
        )
    )
    assert service.resolve_model(_models()) == "llama3.2:1b-instruct-q4_K_M"


def test_resolution_fails_honestly_when_no_chat_model_is_suitable():
    service = LLMService(
        config=Settings(llm_model="", llm_model_preferences="missing", llm_max_parameters_b=8)
    )
    with pytest.raises(LLMModelNotFoundError):
        service.resolve_model([ModelInfo("nomic-embed-text", 1, 0.1, "bert")])


def test_ollama_chat_sends_bounded_request_and_parses_response(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _FakeResponse(
            200,
            {
                "model": "llama3.2:3b",
                "message": {"role": "assistant", "content": "Hello! How can I help?"},
                "prompt_eval_count": 12,
                "eval_count": 7,
            },
        )

    monkeypatch.setattr(requests, "post", fake_post)
    result = _provider().chat(
        _messages(),
        model="llama3.2:3b",
        temperature=0.2,
        max_tokens=128,
    )

    assert captured["url"].endswith("/api/chat")
    assert captured["json"]["model"] == "llama3.2:3b"
    assert captured["json"]["stream"] is False
    assert captured["json"]["options"] == {"temperature": 0.2, "num_predict": 128}
    assert captured["json"]["keep_alive"] == "30m"
    assert captured["json"]["messages"][1] == {"role": "user", "content": "Hello"}
    assert captured["timeout"] == 10
    assert result.content == "Hello! How can I help?"
    assert result.model == "llama3.2:3b"
    assert result.provider == "ollama"
    assert result.prompt_tokens == 12
    assert result.completion_tokens == 7


def test_ollama_drops_unexpected_keep_alive_shape(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return _FakeResponse(
            200,
            {"message": {"role": "assistant", "content": "ok"}},
        )

    monkeypatch.setattr(requests, "post", fake_post)
    provider = OllamaChatProvider(
        base_url="http://127.0.0.1:11434",
        timeout_seconds=10,
        keep_alive="30m; unexpected",
    )
    provider.chat(_messages(), model="llama3.2:3b", temperature=0.2, max_tokens=8)
    assert "keep_alive" not in captured["json"]


def test_ollama_inventory_is_parsed_without_exposing_urls(monkeypatch):
    monkeypatch.setattr(
        requests,
        "get",
        lambda url, **kwargs: _FakeResponse(
            200,
            {
                "models": [
                    {
                        "name": "llama3.2:3b",
                        "size": 2019393189,
                        "details": {"parameter_size": "3.2B", "family": "llama"},
                    },
                    {"name": "", "size": 1},
                ]
            },
        ),
    )
    models = _provider().list_models()
    assert [model.name for model in models] == ["llama3.2:3b"]
    assert models[0].parameter_billions == 3.2

    status = LLMService(
        config=Settings(llm_model="", llm_model_preferences="llama3.2:3b")
    ).status()
    public = status.as_public_dict()
    assert "127.0.0.1" not in str(public)
    assert "11434" not in str(public)


def test_provider_timeout_and_unavailable_are_mapped_safely(monkeypatch):
    def timeout(*args, **kwargs):
        raise requests.Timeout("secret upstream detail")

    monkeypatch.setattr(requests, "post", timeout)
    with pytest.raises(LLMTimeoutError) as excinfo:
        _provider().chat(_messages(), model="llama3.2:3b", temperature=0.2, max_tokens=10)
    assert "secret upstream detail" not in str(excinfo.value)

    def unavailable(*args, **kwargs):
        raise requests.ConnectionError("http://127.0.0.1:11434 refused")

    monkeypatch.setattr(requests, "post", unavailable)
    with pytest.raises(LLMUnavailableError) as excinfo2:
        _provider().chat(_messages(), model="llama3.2:3b", temperature=0.2, max_tokens=10)
    assert "11434" not in str(excinfo2.value)


def test_provider_http_and_invalid_json_errors_are_generic(monkeypatch):
    monkeypatch.setattr(
        requests, "post", lambda *args, **kwargs: _FakeResponse(404, {"error": "missing"})
    )
    with pytest.raises(LLMModelNotFoundError):
        _provider().chat(_messages(), model="llama3.2:3b", temperature=0.2, max_tokens=10)

    monkeypatch.setattr(
        requests, "post", lambda *args, **kwargs: _FakeResponse(500, {"error": "boom"})
    )
    with pytest.raises(LLMUnavailableError):
        _provider().chat(_messages(), model="llama3.2:3b", temperature=0.2, max_tokens=10)

    monkeypatch.setattr(
        requests, "post", lambda *args, **kwargs: _FakeResponse(200, ValueError("bad json"))
    )
    with pytest.raises(LLMResponseError):
        _provider().chat(_messages(), model="llama3.2:3b", temperature=0.2, max_tokens=10)

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: _FakeResponse(200, {"message": {"content": "   "}}),
    )
    with pytest.raises(LLMResponseError):
        _provider().chat(_messages(), model="llama3.2:3b", temperature=0.2, max_tokens=10)


def test_unsafe_provider_urls_are_rejected():
    with pytest.raises(LLMConfigurationError):
        OllamaChatProvider(base_url="ftp://example.com", timeout_seconds=5)
    with pytest.raises(LLMConfigurationError):
        OllamaChatProvider(
            base_url="http://user:password@example.com", timeout_seconds=5
        )


def test_prompt_content_is_never_logged(monkeypatch, caplog):
    secret_prompt = "CONFIDENTIAL-CUSTOMER-MESSAGE-123"
    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: _FakeResponse(
            200, {"message": {"content": "safe answer"}, "model": "llama3.2:3b"}
        ),
    )
    with caplog.at_level(logging.INFO):
        _provider().chat(
            [ChatMessage("user", secret_prompt)],
            model="llama3.2:3b",
            temperature=0.2,
            max_tokens=10,
        )
    assert secret_prompt not in caplog.text
    assert "safe answer" not in caplog.text


class _FakeStreamResponse:
    def __init__(self, status_code: int, lines):
        self.status_code = status_code
        self._lines = lines
        self.closed = False

    def iter_lines(self, decode_unicode: bool = False):
        for line in self._lines:
            yield line

    def close(self):
        self.closed = True


def test_ollama_stream_emits_deltas_until_done_and_closes_response(monkeypatch):
    captured = {}
    response = _FakeStreamResponse(
        200,
        [
            json.dumps({"message": {"content": "Hel"}}),
            json.dumps({"message": {"content": "lo"}, "done": True}),
            json.dumps({"message": {"content": "ignored after done"}}),
        ],
    )

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return response

    monkeypatch.setattr(requests, "post", fake_post)
    chunks = list(
        _provider().chat_stream(
            _messages(), model="llama3.2:3b", temperature=0.2, max_tokens=16
        )
    )
    assert chunks == ["Hel", "lo"]
    assert captured["url"].endswith("/api/chat")
    assert captured["json"]["stream"] is True
    assert captured["json"]["messages"][1] == {"role": "user", "content": "Hello"}
    assert response.closed is True


def test_ollama_stream_rejects_partial_stream_without_done(monkeypatch):
    response = _FakeStreamResponse(
        200, [json.dumps({"message": {"content": "Partial"}})]
    )
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: response)
    stream = _provider().chat_stream(
        _messages(), model="llama3.2:3b", temperature=0.2, max_tokens=16
    )
    assert next(stream) == "Partial"
    with pytest.raises(LLMResponseError) as excinfo:
        next(stream)
    assert "before completion" in str(excinfo.value)
    assert response.closed is True


def test_ollama_stream_rejects_empty_and_error_payloads(monkeypatch):
    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: _FakeStreamResponse(
            200, [json.dumps({"message": {"content": ""}, "done": True})]
        ),
    )
    with pytest.raises(LLMResponseError):
        list(
            _provider().chat_stream(
                _messages(), model="llama3.2:3b", temperature=0.2, max_tokens=16
            )
        )

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: _FakeStreamResponse(
            200, [json.dumps({"error": "model failed"})]
        ),
    )
    with pytest.raises(LLMUnavailableError):
        list(
            _provider().chat_stream(
                _messages(), model="llama3.2:3b", temperature=0.2, max_tokens=16
            )
        )

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: _FakeStreamResponse(200, ["not-json"]),
    )
    with pytest.raises(LLMResponseError):
        list(
            _provider().chat_stream(
                _messages(), model="llama3.2:3b", temperature=0.2, max_tokens=16
            )
        )


# -- Gemini provider (public production AI, server-side API key) ----------


def _gemini_provider() -> GeminiChatProvider:
    return GeminiChatProvider(
        api_key="test-gemini-key-secret",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        timeout_seconds=10,
        health_timeout_seconds=2,
    )


def _gemini_chat_payload(text: str = "OK", finish: str = "STOP") -> dict:
    return {
        "candidates": [
            {
                "content": {"role": "model", "parts": [{"text": text}]},
                "finishReason": finish,
            }
        ],
        "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 3},
        "modelVersion": "gemini-3.5-flash-lite",
    }


def test_gemini_requires_server_side_api_key():
    with pytest.raises(LLMConfigurationError):
        GeminiChatProvider(api_key="", timeout_seconds=10)


def test_gemini_list_models_filters_non_chat_models(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _FakeResponse(
            200,
            {
                "models": [
                    {
                        "name": "models/gemini-3.5-flash-lite",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/gemini-embedding-001",
                        "supportedGenerationMethods": ["embedContent", "generateContent"],
                    },
                    {
                        "name": "models/gemini-2.5-flash-image",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {
                        "name": "models/gemini-3.5-flash-preview-tts",
                        "supportedGenerationMethods": ["generateContent"],
                    },
                    {"name": "models/gemini-3.5-flash", "supportedGenerationMethods": ["countTokens"]},
                    {"name": "", "supportedGenerationMethods": ["generateContent"]},
                ]
            },
        )

    monkeypatch.setattr(requests, "get", fake_get)
    models = _gemini_provider().list_models()
    assert [model.name for model in models] == ["gemini-3.5-flash-lite"]
    assert models[0].family == "gemini"
    assert captured["url"].endswith("/models")
    assert captured["headers"]["x-goog-api-key"] == "test-gemini-key-secret"
    assert captured["allow_redirects"] is False


def test_gemini_chat_sends_system_instruction_and_parses_response(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _FakeResponse(200, _gemini_chat_payload("Hello! How can I help?"))

    monkeypatch.setattr(requests, "post", fake_post)
    result = _gemini_provider().chat(
        _messages(),
        model="models/gemini-3.5-flash-lite",
        temperature=0.2,
        max_tokens=128,
    )

    assert captured["url"].endswith("/models/gemini-3.5-flash-lite:generateContent")
    assert captured["headers"]["x-goog-api-key"] == "test-gemini-key-secret"
    assert captured["allow_redirects"] is False
    payload = captured["json"]
    assert payload["systemInstruction"]["parts"][0]["text"] == (
        "You are a support assistant."
    )
    assert payload["contents"] == [{"role": "user", "parts": [{"text": "Hello"}]}]
    assert payload["generationConfig"]["temperature"] == 0.2
    assert payload["generationConfig"]["maxOutputTokens"] == 128
    assert result.content == "Hello! How can I help?"
    assert result.model == "gemini-3.5-flash-lite"
    assert result.provider == "gemini"
    assert result.prompt_tokens == 11
    assert result.completion_tokens == 3


def test_gemini_chat_ignores_thought_parts_and_maps_errors_generically(monkeypatch):
    def fake_post(url, **kwargs):
        return _FakeResponse(
            200,
            {
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"text": "internal reasoning", "thought": True},
                                {"text": "Public answer"},
                            ],
                        },
                        "finishReason": "STOP",
                    }
                ]
            },
        )

    monkeypatch.setattr(requests, "post", fake_post)
    result = _gemini_provider().chat(
        _messages(), model="gemini-3.5-flash-lite", temperature=0.2, max_tokens=10
    )
    assert result.content == "Public answer"

    monkeypatch.setattr(
        requests, "post", lambda *args, **kwargs: _FakeResponse(404, {"error": "gone"})
    )
    with pytest.raises(LLMModelNotFoundError):
        _gemini_provider().chat(
            _messages(), model="gemini-3.5-flash-lite", temperature=0.2, max_tokens=10
        )

    monkeypatch.setattr(
        requests, "post", lambda *args, **kwargs: _FakeResponse(403, {"error": "bad key"})
    )
    with pytest.raises(LLMConfigurationError) as excinfo:
        _gemini_provider().chat(
            _messages(), model="gemini-3.5-flash-lite", temperature=0.2, max_tokens=10
        )
    assert "bad key" not in str(excinfo.value)
    assert "test-gemini-key-secret" not in str(excinfo.value)

    monkeypatch.setattr(
        requests, "post", lambda *args, **kwargs: _FakeResponse(429, {"error": "quota"})
    )
    with pytest.raises(LLMUnavailableError):
        _gemini_provider().chat(
            _messages(), model="gemini-3.5-flash-lite", temperature=0.2, max_tokens=10
        )

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: _FakeResponse(
            200,
            {
                "promptFeedback": {"blockReason": "SAFETY"},
                "candidates": [],
            },
        ),
    )
    with pytest.raises(LLMResponseError):
        _gemini_provider().chat(
            _messages(), model="gemini-3.5-flash-lite", temperature=0.2, max_tokens=10
        )

    monkeypatch.setattr(
        requests,
        "post",
        lambda *args, **kwargs: _FakeResponse(200, _gemini_chat_payload("Partial", "MAX_TOKENS")),
    )
    with pytest.raises(LLMResponseError):
        _gemini_provider().chat(
            _messages(), model="gemini-3.5-flash-lite", temperature=0.2, max_tokens=10
        )


def test_gemini_stream_emits_sse_deltas_and_requires_completion(monkeypatch):
    captured = {}
    response = _FakeStreamResponse(
        200,
        [
            "data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": "Hel"}]}}]}),
            "",
            ": keep-alive",
            "data: "
            + json.dumps(
                {
                    "candidates": [
                        {
                            "content": {"parts": [{"text": "lo"}]},
                            "finishReason": "STOP",
                        }
                    ]
                }
            ),
            "data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": "ignored"}]}}]}),
        ],
    )

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return response

    monkeypatch.setattr(requests, "post", fake_post)
    chunks = list(
        _gemini_provider().chat_stream(
            _messages(), model="gemini-3.5-flash-lite", temperature=0.2, max_tokens=16
        )
    )
    assert chunks == ["Hel", "lo"]
    assert captured["url"].endswith("/models/gemini-3.5-flash-lite:streamGenerateContent")
    assert captured["params"] == {"alt": "sse"}
    assert captured["stream"] is True
    assert response.closed is True

    partial = _FakeStreamResponse(
        200,
        [
            "data: "
            + json.dumps({"candidates": [{"content": {"parts": [{"text": "Partial"}]}}]})
        ],
    )
    monkeypatch.setattr(requests, "post", lambda *args, **kwargs: partial)
    stream = _gemini_provider().chat_stream(
        _messages(), model="gemini-3.5-flash-lite", temperature=0.2, max_tokens=16
    )
    assert next(stream) == "Partial"
    with pytest.raises(LLMResponseError):
        next(stream)
    assert partial.closed is True


def test_gemini_service_status_and_key_are_never_exposed(monkeypatch, caplog):
    key = "test-gemini-key-secret"
    monkeypatch.setattr(
        requests,
        "get",
        lambda url, **kwargs: _FakeResponse(
            200,
            {
                "models": [
                    {
                        "name": "models/gemini-3.5-flash-lite",
                        "supportedGenerationMethods": ["generateContent"],
                    }
                ]
            },
        ),
    )
    monkeypatch.setattr(
        requests,
        "post",
        lambda url, **kwargs: _FakeResponse(200, _gemini_chat_payload("Hi")),
    )
    service = LLMService(
        config=Settings(
            llm_provider="gemini",
            gemini_api_key=key,
            gemini_model="gemini-3.5-flash-lite",
        )
    )
    status = service.status()
    assert status.available is True
    assert status.provider == "gemini"
    assert status.model == "gemini-3.5-flash-lite"
    assert status.detail == "AI provider is reachable."
    public = status.as_public_dict()
    assert key not in str(public)
    assert "generativelanguage" not in str(public)

    with caplog.at_level(logging.DEBUG):
        answer = service.chat([ChatMessage("user", "Hello")])
    assert answer.content == "Hi"
    assert answer.provider == "gemini"
    assert key not in caplog.text

    missing = LLMService(
        config=Settings(llm_provider="gemini", gemini_api_key="")
    ).status()
    assert missing.available is False
    assert missing.provider == "gemini"
    assert "generativelanguage" not in str(missing.as_public_dict())
