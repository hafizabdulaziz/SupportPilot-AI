"""Knowledge Base & RAG Platform package (Phase 7)."""

from app.knowledge.embeddings import (
    EmbeddingProvider,
    EmbeddingResult,
    HashingEmbeddingProvider,
    OllamaEmbeddingProvider,
    create_embedding_provider,
)
from app.knowledge.errors import (
    KnowledgeConflictError,
    KnowledgeError,
    KnowledgeNotFoundError,
    KnowledgePermissionError,
    KnowledgeValidationError,
)
from app.knowledge.retrieval import (
    RetrievedChunk,
    SearchOutcome,
    create_retrieval_log,
    search_knowledge,
)

__all__ = [
    "EmbeddingProvider",
    "EmbeddingResult",
    "HashingEmbeddingProvider",
    "OllamaEmbeddingProvider",
    "create_embedding_provider",
    "KnowledgeConflictError",
    "KnowledgeError",
    "KnowledgeNotFoundError",
    "KnowledgePermissionError",
    "KnowledgeValidationError",
    "RetrievedChunk",
    "SearchOutcome",
    "create_retrieval_log",
    "search_knowledge",
]
