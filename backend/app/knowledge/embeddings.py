"""Replaceable embedding provider abstraction.

Built-in providers:
  * ``hashing``: fully local, deterministic lexical vector hashing. No model
    download and no external service; useful as a safe default and for tests.
  * ``ollama``: calls a local Ollama server's ``/api/embed`` endpoint with the
    configured embedding model (for example ``nomic-embed-text``). The model
    must be installed by the operator first; it is never assumed to exist.

Providers validate input and output strictly, preserve dimension consistency,
enforce timeouts, and never log document text or vectors.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import time
from dataclasses import dataclass
from typing import List, Optional, Sequence

import requests

from app.config import Settings, settings as app_settings
from app.knowledge.errors import (
    EmbeddingConfigurationError,
    EmbeddingDimensionMismatchError,
    EmbeddingError,
    EmbeddingResponseError,
    EmbeddingTimeoutError,
)

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "our",
        "the",
        "this",
        "to",
        "was",
        "we",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "you",
        "your",
    }
)
_MAX_EMBED_INPUT_CHARS = 8000
_MAX_BATCH_SIZE = 64
_MIN_DIMENSION = 32
_MAX_DIMENSION = 4096


@dataclass(frozen=True)
class EmbeddingResult:
    vectors: List[List[float]]
    provider: str
    model: str
    dimension: int


class EmbeddingProvider:
    """Interface implemented by all embedding providers."""

    provider_name: str = "base"

    def __init__(self, model_id: str) -> None:
        if not model_id or not model_id.strip():
            raise EmbeddingConfigurationError(
                "Embedding model is not configured.",
                error_code="embedding_configuration_error",
            )
        self.model_id = model_id.strip()

    def embed(self, texts: Sequence[str]) -> EmbeddingResult:  # pragma: no cover
        raise NotImplementedError

    def _validate_inputs(self, texts: Sequence[str]) -> List[str]:
        if texts is None or not isinstance(texts, Sequence) or isinstance(texts, (str, bytes)):
            raise EmbeddingError(
                "Embedding input must be a list of non-empty strings.",
                error_code="embedding_invalid_input",
                http_status=422,
            )
        cleaned: List[str] = []
        for text in texts:
            if not isinstance(text, str):
                raise EmbeddingError(
                    "Embedding input must contain strings only.",
                    error_code="embedding_invalid_input",
                    http_status=422,
                )
            value = " ".join(text.split())
            if not value:
                raise EmbeddingError(
                    "Embedding input cannot be blank.",
                    error_code="embedding_invalid_input",
                    http_status=422,
                )
            if len(value) > _MAX_EMBED_INPUT_CHARS:
                value = value[:_MAX_EMBED_INPUT_CHARS]
            cleaned.append(value)
        if not cleaned:
            raise EmbeddingError(
                "No text was provided for embedding.",
                error_code="embedding_invalid_input",
                http_status=422,
            )
        return cleaned

    @staticmethod
    def _validate_vectors(
        vectors: object,
        *,
        expected_count: int,
        provider: str,
        model: str,
    ) -> EmbeddingResult:
        if not isinstance(vectors, list) or len(vectors) != expected_count:
            raise EmbeddingResponseError("Embedding provider returned an invalid result.")
        dimension: Optional[int] = None
        normalized: List[List[float]] = []
        for raw in vectors:
            if not isinstance(raw, (list, tuple)) or not raw or len(raw) > _MAX_DIMENSION:
                raise EmbeddingResponseError("Embedding provider returned an invalid vector.")
            if dimension is None:
                dimension = len(raw)
            elif len(raw) != dimension:
                raise EmbeddingDimensionMismatchError(
                    "Embedding provider returned inconsistent vector dimensions."
                )
            vector: List[float] = []
            for component in raw:
                if isinstance(component, bool) or not isinstance(component, (int, float)):
                    raise EmbeddingResponseError("Embedding provider returned non-numeric values.")
                value = float(component)
                if not math.isfinite(value):
                    raise EmbeddingResponseError("Embedding provider returned invalid numbers.")
                vector.append(round(value, 8))
            if not any(vector):
                raise EmbeddingResponseError("Embedding provider returned an empty vector.")
            normalized.append(vector)
        if dimension is None or dimension < _MIN_DIMENSION:
            raise EmbeddingResponseError("Embedding provider returned an unusable dimension.")
        return EmbeddingResult(
            vectors=normalized,
            provider=provider,
            model=model,
            dimension=dimension,
        )


class HashingEmbeddingProvider(EmbeddingProvider):
    """Deterministic local lexical embedding based on hashed tokens/bigrams.

    This is not a neural semantic model, but it is a real, free, fully local
    embedding implementation that supports offline RAG and deterministic tests.
    """

    provider_name = "hashing"

    def __init__(self, model_id: str, dimension: int) -> None:
        super().__init__(model_id)
        try:
            dim = int(dimension)
        except (TypeError, ValueError) as exc:
            raise EmbeddingConfigurationError(
                "Hashing embedding dimension is invalid."
            ) from exc
        if dim < _MIN_DIMENSION or dim > _MAX_DIMENSION:
            raise EmbeddingConfigurationError(
                f"Hashing embedding dimension must be between {_MIN_DIMENSION} and {_MAX_DIMENSION}."
            )
        self.dimension = dim

    @staticmethod
    def _features(text: str) -> List[str]:
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            return text.lower().split()
        features: List[str] = list(tokens)
        # Word bigrams improve phrase sensitivity for short queries.
        for idx in range(len(tokens) - 1):
            features.append(f"{tokens[idx]}_{tokens[idx + 1]}")
        return features[:4000]

    def _embed_one(self, text: str) -> List[float]:
        vector = [0.0] * self.dimension
        raw_tokens = _TOKEN_RE.findall(text.lower())
        tokens = [token for token in raw_tokens if token not in _STOPWORDS] or raw_tokens
        features: List[str] = []
        for token in tokens:
            features.append("w:" + token)
        for idx in range(len(tokens) - 1):
            features.append("b:" + tokens[idx] + "_" + tokens[idx + 1])
        if not features:
            features = ["raw:" + " ".join(text.lower().split())[:200]]
        for feature in features[:4000]:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "little") % self.dimension
            sign = 1.0 if (digest[4] & 1) else -1.0
            # Bigrams receive a smaller weight than unigrams.
            weight = 0.5 if feature.startswith("b:") else 1.0
            vector[bucket] += sign * weight
        norm = math.sqrt(math.fsum(v * v for v in vector))
        if norm > 0:
            vector = [v / norm for v in vector]
        else:
            vector = [0.0] * self.dimension
            vector[0] = 1.0
        return [round(value, 8) for value in vector]

    def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        cleaned = self._validate_inputs(texts)
        started = time.monotonic()
        vectors = [self._embed_one(text) for text in cleaned]
        result = EmbeddingResult(
            vectors=vectors,
            provider=self.provider_name,
            model=self.model_id,
            dimension=self.dimension,
        )
        logger.info(
            "knowledge.embedding.completed provider=%s model=%s count=%s dimension=%s duration_ms=%s",
            result.provider,
            result.model,
            len(cleaned),
            result.dimension,
            int((time.monotonic() - started) * 1000),
        )
        return result


class OllamaEmbeddingProvider(EmbeddingProvider):
    """Local Ollama embedding provider using ``POST /api/embed``."""

    provider_name = "ollama"

    def __init__(
        self,
        model_id: str,
        *,
        base_url: str,
        timeout_seconds: float,
        batch_size: int,
    ) -> None:
        super().__init__(model_id)
        base = (base_url or "").strip().rstrip("/")
        if not base or not (base.startswith("http://") or base.startswith("https://")):
            raise EmbeddingConfigurationError(
                "Ollama embedding base URL is not configured correctly."
            )
        try:
            timeout = float(timeout_seconds)
        except (TypeError, ValueError) as exc:
            raise EmbeddingConfigurationError(
                "Embedding timeout is not configured correctly."
            ) from exc
        if timeout <= 0:
            raise EmbeddingConfigurationError("Embedding timeout must be positive.")
        self.base_url = base
        self.timeout_seconds = min(timeout, 120.0)
        try:
            batch = int(batch_size)
        except (TypeError, ValueError) as exc:
            raise EmbeddingConfigurationError("Embedding batch size is invalid.") from exc
        self.batch_size = max(1, min(batch, 64, _MAX_BATCH_SIZE))

    def _embed_batch(self, batch: List[str]) -> List[List[float]]:
        try:
            response = requests.post(
                f"{self.base_url}/api/embed",
                json={"model": self.model_id, "input": batch},
                timeout=self.timeout_seconds,
            )
        except requests.Timeout as exc:
            raise EmbeddingTimeoutError("Embedding provider timed out.") from exc
        except requests.RequestException as exc:
            raise EmbeddingError("Embedding provider is unavailable.") from exc
        if response.status_code == 404:
            raise EmbeddingError(
                "Configured embedding model is not installed on the embedding server.",
                error_code="embedding_model_unavailable",
                http_status=502,
            )
        if response.status_code < 200 or response.status_code >= 300:
            raise EmbeddingResponseError("Embedding provider returned an error.")
        try:
            data = response.json()
        except ValueError as exc:
            raise EmbeddingResponseError("Embedding provider returned invalid JSON.") from exc
        if not isinstance(data, dict) or "embeddings" not in data:
            raise EmbeddingResponseError("Embedding provider response is missing embeddings.")
        vectors = data.get("embeddings")
        checked = self._validate_vectors(
            vectors,
            expected_count=len(batch),
            provider=self.provider_name,
            model=self.model_id,
        )
        return checked.vectors

    def embed(self, texts: Sequence[str]) -> EmbeddingResult:
        cleaned = self._validate_inputs(texts)
        started = time.monotonic()
        vectors: List[List[float]] = []
        dimension: Optional[int] = None
        for start in range(0, len(cleaned), self.batch_size):
            batch = cleaned[start : start + self.batch_size]
            batch_vectors = self._embed_batch(batch)
            for vector in batch_vectors:
                if dimension is None:
                    dimension = len(vector)
                elif len(vector) != dimension:
                    raise EmbeddingDimensionMismatchError(
                        "Embedding provider returned inconsistent vector dimensions."
                    )
            vectors.extend(batch_vectors)
        assert dimension is not None
        result = EmbeddingResult(
            vectors=vectors,
            provider=self.provider_name,
            model=self.model_id,
            dimension=dimension,
        )
        logger.info(
            "knowledge.embedding.completed provider=%s model=%s count=%s dimension=%s duration_ms=%s",
            result.provider,
            result.model,
            len(cleaned),
            result.dimension,
            int((time.monotonic() - started) * 1000),
        )
        return result


def create_embedding_provider(config: Optional[Settings] = None) -> EmbeddingProvider:
    """Creates the configured embedding provider (no network call is made here)."""

    cfg = config or app_settings
    provider_name = (cfg.embedding_provider or "").strip().lower()
    model = (cfg.embedding_model or "").strip()
    if provider_name == "hashing":
        return HashingEmbeddingProvider(model, cfg.hashing_embedding_dimension)
    if provider_name == "ollama":
        return OllamaEmbeddingProvider(
            model,
            base_url=cfg.ollama_base_url,
            timeout_seconds=cfg.embedding_timeout_seconds,
            batch_size=cfg.embedding_batch_size,
        )
    raise EmbeddingConfigurationError(
        "Configured embedding provider is not supported.",
        error_code="embedding_provider_unsupported",
    )
