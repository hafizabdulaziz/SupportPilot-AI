"""LLM service: provider selection, runtime model resolution and bounded chat.

Model choice is based on what is actually installed in the local runtime, not
on an assumption that a particular model exists. If no suitable model is
available the service fails honestly; it never fabricates an AI answer.
"""

from __future__ import annotations

import logging
import time
from typing import List, Optional, Sequence

from app.config import Settings, settings as app_settings
from app.llm.contracts import ChatMessage, LLMResponse, LLMStatus, ModelInfo
from app.llm.errors import (
    LLMConfigurationError,
    LLMError,
    LLMModelNotFoundError,
    LLMResponseError,
)
from app.llm.providers import BaseChatProvider, create_chat_provider

logger = logging.getLogger(__name__)

_MODEL_CACHE_SECONDS = 30.0
_MAX_INSTALLED_MODELS = 50


def _preference_list(raw: str) -> List[str]:
    return [entry.strip() for entry in (raw or "").split(",") if entry.strip()]


def is_embedding_model(model: ModelInfo) -> bool:
    name = model.name.lower()
    return "embed" in name or "bert" in (model.family or "").lower()


class LLMService:
    def __init__(self, config: Optional[Settings] = None) -> None:
        self.config = config or app_settings
        self._provider: Optional[BaseChatProvider] = None
        self._models: List[ModelInfo] = []
        self._models_at: float = 0.0
        self.last_stream_model: Optional[str] = None

    # -- provider lifecycle -------------------------------------------

    def provider(self) -> BaseChatProvider:
        if self._provider is None:
            provider_name = (self.config.llm_provider or "").strip().lower()
            base_url = (
                self.config.gemini_base_url
                if provider_name == "gemini"
                else self.config.ollama_base_url
            )
            self._provider = create_chat_provider(
                provider_name=provider_name,
                base_url=base_url,
                timeout_seconds=self.config.llm_timeout_seconds,
                health_timeout_seconds=self.config.llm_health_timeout_seconds,
                keep_alive=self.config.llm_keep_alive,
                api_key=self.config.gemini_api_key,
            )
        return self._provider

    def invalidate_models(self) -> None:
        self._models = []
        self._models_at = 0.0

    def installed_models(self, *, force: bool = False) -> List[ModelInfo]:
        now = time.monotonic()
        if (
            not force
            and self._models
            and now - self._models_at < _MODEL_CACHE_SECONDS
        ):
            return list(self._models)
        models = self.provider().list_models()
        self._models = list(models)
        self._models_at = now
        return list(models)

    # -- model selection ----------------------------------------------

    def resolve_model(self, models: Sequence[ModelInfo]) -> str:
        by_name = {model.name: model for model in models}
        configured = (self.config.llm_model or "").strip()
        if configured:
            if configured in by_name:
                return configured
            # A configured but missing model must not silently masquerade as
            # available; fall through to the strongest installed alternative
            # and log only the model names.
            logger.warning(
                "llm.model.configured_missing configured=%s installed=%s",
                configured,
                ",".join(sorted(by_name))[:400],
            )

        provider_name = (self.config.llm_provider or "").strip().lower()
        if provider_name == "gemini":
            preferences = _preference_list(self.config.gemini_model_preferences)
            gemini_default = (self.config.gemini_model or "").strip()
            if gemini_default:
                preferences = [gemini_default] + [
                    item for item in preferences if item != gemini_default
                ]
        else:
            preferences = _preference_list(self.config.llm_model_preferences)
        for preference in preferences:
            if preference in by_name:
                return preference
            base = preference.split(":", 1)[0]
            for model in models:
                if model.base_name == base:
                    return model.name

        max_parameters = float(self.config.llm_max_parameters_b or 8.0)
        candidates = [
            model
            for model in models
            if not is_embedding_model(model)
            and (model.parameter_billions is None or model.parameter_billions <= max_parameters)
        ]
        if not candidates:
            raise LLMModelNotFoundError("No suitable AI chat model is available.")
        candidates.sort(
            key=lambda model: (
                model.parameter_billions or 0.0,
                model.size_bytes,
                model.name,
            ),
            reverse=True,
        )
        return candidates[0].name

    def status(self) -> LLMStatus:
        provider_name = (self.config.llm_provider or "").strip().lower() or "unknown"
        try:
            models = self.installed_models(force=True)
            if not models:
                return LLMStatus(
                    provider=provider_name,
                    available=False,
                    installed_models=(),
                    error_code="llm_no_models",
                    detail="No AI models are available.",
                )
            selected = self.resolve_model(models)
            is_local = provider_name == "ollama"
            return LLMStatus(
                provider=provider_name,
                available=True,
                model=selected,
                installed_models=tuple(model.name for model in models[:_MAX_INSTALLED_MODELS]),
                detail=(
                    "Local AI provider is reachable."
                    if is_local
                    else "AI provider is reachable."
                ),
            )
        except LLMError as exc:
            return LLMStatus(
                provider=provider_name,
                available=False,
                installed_models=(),
                error_code=exc.error_code,
                detail=str(exc),
            )

    # -- chat ----------------------------------------------------------

    def _generation_options(
        self,
        *,
        temperature: Optional[float],
        max_tokens: Optional[int],
    ) -> tuple[float, int]:
        try:
            temperature_value = (
                float(temperature)
                if temperature is not None
                else float(self.config.llm_temperature)
            )
        except (TypeError, ValueError):
            temperature_value = 0.3
        try:
            token_limit = (
                int(max_tokens)
                if max_tokens is not None
                else int(self.config.llm_max_output_tokens)
            )
        except (TypeError, ValueError):
            token_limit = 512
        return temperature_value, token_limit

    def _resolve_chat_model(self, model: Optional[str]) -> str:
        models = self.installed_models()
        selected = (model or "").strip() or self.resolve_model(models)
        installed_names = {item.name for item in models}
        if installed_names and selected not in installed_names:
            raise LLMModelNotFoundError("The configured AI model is not available.")
        return selected

    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ) -> LLMResponse:
        if not messages:
            raise LLMConfigurationError("At least one chat message is required.")
        selected = self._resolve_chat_model(model)
        temperature_value, token_limit = self._generation_options(
            temperature=temperature, max_tokens=max_tokens
        )
        response = self.provider().chat(
            messages,
            model=selected,
            temperature=temperature_value,
            max_tokens=token_limit,
            timeout_seconds=timeout_seconds,
        )
        if not isinstance(response, LLMResponse) or not response.content.strip():
            raise LLMResponseError("AI provider returned an empty response.")
        return response

    def chat_stream(
        self,
        messages: Sequence[ChatMessage],
        *,
        model: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
    ):
        """Yields content deltas. Falls back to a single non-streaming answer
        when the configured provider does not implement streaming."""
        if not messages:
            raise LLMConfigurationError("At least one chat message is required.")
        selected = self._resolve_chat_model(model)
        temperature_value, token_limit = self._generation_options(
            temperature=temperature, max_tokens=max_tokens
        )
        provider = self.provider()
        self.last_stream_model = selected
        stream_method = getattr(provider, "chat_stream", None)
        if not callable(stream_method):
            response = provider.chat(
                messages,
                model=selected,
                temperature=temperature_value,
                max_tokens=token_limit,
                timeout_seconds=timeout_seconds,
            )
            if not response.content.strip():
                raise LLMResponseError("AI provider returned an empty response.")
            yield response.content
            return
        emitted = 0
        for piece in stream_method(
            messages,
            model=selected,
            temperature=temperature_value,
            max_tokens=token_limit,
            timeout_seconds=timeout_seconds,
        ):
            if piece:
                emitted += len(piece)
                yield piece
        if emitted == 0:
            raise LLMResponseError("AI provider returned an empty response.")


llm_service = LLMService()
