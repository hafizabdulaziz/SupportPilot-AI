"""Concrete LLM providers.

Only the local Ollama chat API is implemented today. Provider code is
server-side only: it never runs in the browser and never returns its base URL
or upstream error text to callers.
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Iterator, List, Optional, Sequence
from urllib.parse import urlparse

import requests

from app.llm.contracts import ChatMessage, LLMResponse, ModelInfo
from app.llm.errors import (
    LLMConfigurationError,
    LLMModelNotFoundError,
    LLMResponseError,
    LLMTimeoutError,
    LLMUnavailableError,
)

logger = logging.getLogger(__name__)

_MODEL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$")
_PARAM_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*([BM])", re.IGNORECASE)
_MAX_MODELS = 200


def _validate_base_url(raw: str) -> str:
    value = (raw or "").strip().rstrip("/")
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise LLMConfigurationError("AI provider URL is not configured correctly.")
    if parsed.username or parsed.password:
        raise LLMConfigurationError("AI provider URL is not configured correctly.")
    return value


def parse_parameter_billions(details: object) -> Optional[float]:
    if not isinstance(details, dict):
        return None
    raw = details.get("parameter_size")
    if not isinstance(raw, str):
        return None
    match = _PARAM_RE.search(raw)
    if match is None:
        return None
    try:
        value = float(match.group(1))
    except (TypeError, ValueError):
        return None
    if match.group(2).upper() == "M":
        value = value / 1000.0
    if value <= 0 or value > 10000:
        return None
    return value


class BaseChatProvider:
    provider_id = "base"

    def list_models(self) -> List[ModelInfo]:  # pragma: no cover - interface
        raise NotImplementedError

    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        timeout_seconds: Optional[float] = None,
    ) -> LLMResponse:  # pragma: no cover - interface
        raise NotImplementedError

    def chat_stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        timeout_seconds: Optional[float] = None,
    ) -> Iterator[str]:  # pragma: no cover - interface
        raise NotImplementedError


class OllamaChatProvider(BaseChatProvider):
    """Local Ollama chat provider using ``POST /api/chat`` (non-streaming)."""

    provider_id = "ollama"

    def __init__(
        self,
        *,
        base_url: str,
        timeout_seconds: float,
        health_timeout_seconds: float = 5.0,
        keep_alive: str = "30m",
    ) -> None:
        self.base_url = _validate_base_url(base_url)
        # Ollama accepts a duration ("30m") or a number of seconds. Only pass
        # through a conservative duration/number shape.
        cleaned_keep_alive = (keep_alive or "").strip()
        self.keep_alive = (
            cleaned_keep_alive
            if re.match(r"^-?\d+(ms|s|m|h)?$", cleaned_keep_alive)
            else ""
        )
        try:
            timeout = float(timeout_seconds)
        except (TypeError, ValueError) as exc:
            raise LLMConfigurationError("AI request timeout is invalid.") from exc
        if timeout <= 0:
            raise LLMConfigurationError("AI request timeout must be positive.")
        self.timeout_seconds = min(timeout, 300.0)
        try:
            health_timeout = float(health_timeout_seconds)
        except (TypeError, ValueError):
            health_timeout = 5.0
        self.health_timeout_seconds = max(1.0, min(health_timeout, 30.0))

    # -- inventory -----------------------------------------------------

    def list_models(self) -> List[ModelInfo]:
        try:
            response = requests.get(
                f"{self.base_url}/api/tags",
                headers={"Accept": "application/json"},
                timeout=self.health_timeout_seconds,
                allow_redirects=False,
            )
        except requests.Timeout as exc:
            raise LLMTimeoutError("AI provider timed out.") from exc
        except requests.RequestException as exc:
            raise LLMUnavailableError("AI provider is unavailable.") from exc
        if response.status_code < 200 or response.status_code >= 300:
            raise LLMUnavailableError("AI provider returned an error.")
        try:
            payload = response.json()
        except ValueError as exc:
            raise LLMResponseError("AI provider returned invalid JSON.") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
            raise LLMResponseError("AI provider model inventory is invalid.")

        models: List[ModelInfo] = []
        for item in payload["models"][:_MAX_MODELS]:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not _MODEL_NAME_RE.match(name.strip()):
                continue
            details = item.get("details") if isinstance(item.get("details"), dict) else {}
            family = details.get("family") if isinstance(details.get("family"), str) else None
            size = item.get("size")
            models.append(
                ModelInfo(
                    name=name.strip(),
                    size_bytes=int(size) if isinstance(size, (int, float)) else 0,
                    parameter_billions=parse_parameter_billions(details),
                    family=family,
                )
            )
        return models

    # -- chat ----------------------------------------------------------

    def _effective_timeout(self, timeout_seconds: Optional[float]) -> float:
        if timeout_seconds is None:
            return self.timeout_seconds
        try:
            value = float(timeout_seconds)
        except (TypeError, ValueError):
            return self.timeout_seconds
        if value <= 0:
            return self.timeout_seconds
        return min(value, 300.0)

    def _request_payload(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        stream: bool,
    ) -> dict:
        clean_model = (model or "").strip()
        if not _MODEL_NAME_RE.match(clean_model):
            raise LLMModelNotFoundError("The configured AI model is not available.")
        normalized = list(messages)
        if not normalized:
            raise LLMConfigurationError("At least one chat message is required.")
        try:
            temperature_value = max(0.0, min(float(temperature), 2.0))
        except (TypeError, ValueError):
            temperature_value = 0.3
        try:
            token_limit = max(1, min(int(max_tokens), 4096))
        except (TypeError, ValueError):
            token_limit = 512
        payload = {
            "model": clean_model,
            "messages": [message.as_dict() for message in normalized],
            "stream": stream,
            "options": {
                "temperature": temperature_value,
                "num_predict": token_limit,
            },
        }
        if self.keep_alive:
            payload["keep_alive"] = self.keep_alive
        return payload

    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        timeout_seconds: Optional[float] = None,
    ) -> LLMResponse:
        payload = self._request_payload(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=False,
        )
        clean_model = payload["model"]
        started = time.monotonic()
        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                headers={"Accept": "application/json"},
                timeout=self._effective_timeout(timeout_seconds),
                allow_redirects=False,
            )
        except requests.Timeout as exc:
            raise LLMTimeoutError("AI provider timed out.") from exc
        except requests.RequestException as exc:
            raise LLMUnavailableError("AI provider is unavailable.") from exc

        duration_ms = int((time.monotonic() - started) * 1000)
        if response.status_code == 404:
            raise LLMModelNotFoundError("The configured AI model is not available.")
        if response.status_code < 200 or response.status_code >= 300:
            raise LLMUnavailableError("AI provider returned an error.")
        try:
            data = response.json()
        except ValueError as exc:
            raise LLMResponseError("AI provider returned invalid JSON.") from exc
        if not isinstance(data, dict):
            raise LLMResponseError("AI provider returned an invalid response.")
        message = data.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LLMResponseError("AI provider returned an empty response.")

        returned_model = data.get("model")
        prompt_tokens = data.get("prompt_eval_count")
        completion_tokens = data.get("eval_count")
        result = LLMResponse(
            content=content.strip(),
            model=returned_model if isinstance(returned_model, str) and returned_model else clean_model,
            provider=self.provider_id,
            duration_ms=duration_ms,
            prompt_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
            completion_tokens=completion_tokens if isinstance(completion_tokens, int) else None,
        )
        logger.info(
            "llm.chat.completed provider=%s model=%s duration_ms=%s prompt_tokens=%s completion_tokens=%s",
            result.provider,
            result.model,
            result.duration_ms,
            result.prompt_tokens,
            result.completion_tokens,
        )
        return result

    def chat_stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        timeout_seconds: Optional[float] = None,
    ) -> Iterator[str]:
        """Streams NDJSON chat deltas from Ollama with an overall deadline."""
        payload = self._request_payload(
            messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            stream=True,
        )
        clean_model = payload["model"]
        timeout_value = self._effective_timeout(timeout_seconds)
        started = time.monotonic()
        deadline = started + timeout_value
        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json=payload,
                headers={"Accept": "application/x-ndjson"},
                timeout=timeout_value,
                stream=True,
                allow_redirects=False,
            )
        except requests.Timeout as exc:
            raise LLMTimeoutError("AI provider timed out.") from exc
        except requests.RequestException as exc:
            raise LLMUnavailableError("AI provider is unavailable.") from exc

        emitted = 0
        done_received = False
        try:
            if response.status_code == 404:
                raise LLMModelNotFoundError("The configured AI model is not available.")
            if response.status_code < 200 or response.status_code >= 300:
                raise LLMUnavailableError("AI provider returned an error.")
            for raw_line in response.iter_lines(decode_unicode=True):
                if time.monotonic() > deadline:
                    raise LLMTimeoutError("AI provider timed out.")
                if not raw_line:
                    continue
                try:
                    data = json.loads(raw_line)
                except (TypeError, ValueError) as exc:
                    raise LLMResponseError("AI provider returned invalid JSON.") from exc
                if not isinstance(data, dict):
                    raise LLMResponseError("AI provider returned an invalid response.")
                if data.get("error"):
                    raise LLMUnavailableError("AI provider returned an error.")
                message = data.get("message")
                piece = message.get("content") if isinstance(message, dict) else None
                if isinstance(piece, str) and piece:
                    emitted += len(piece)
                    yield piece
                if data.get("done") is True:
                    done_received = True
                    break
            if emitted == 0:
                raise LLMResponseError("AI provider returned an empty response.")
            if not done_received:
                # A dropped connection can close the NDJSON iterator early.
                # Never present a partial answer as if the model completed it.
                raise LLMResponseError("AI provider ended the stream before completion.")
        except requests.Timeout as exc:
            raise LLMTimeoutError("AI provider timed out.") from exc
        except requests.RequestException as exc:
            raise LLMUnavailableError("AI provider is unavailable.") from exc
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # pragma: no cover - best-effort cleanup
                    pass
        logger.info(
            "llm.chat_stream.completed provider=%s model=%s duration_ms=%s chars=%s",
            self.provider_id,
            clean_model,
            int((time.monotonic() - started) * 1000),
            emitted,
        )


def create_chat_provider(
    *,
    provider_name: str,
    base_url: str,
    timeout_seconds: float,
    health_timeout_seconds: float,
    keep_alive: str = "30m",
) -> BaseChatProvider:
    name = (provider_name or "").strip().lower()
    if name == "ollama":
        return OllamaChatProvider(
            base_url=base_url,
            timeout_seconds=timeout_seconds,
            health_timeout_seconds=health_timeout_seconds,
            keep_alive=keep_alive,
        )
    raise LLMConfigurationError("Configured AI provider is not supported.")
