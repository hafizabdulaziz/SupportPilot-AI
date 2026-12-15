"""Safe, structured errors for the Knowledge Base & RAG Platform.

Messages returned to clients are generic and never contain internal paths,
document contents, provider URLs, secrets or raw exception text.
"""

from __future__ import annotations

from typing import Optional


class KnowledgeError(Exception):
    error_code = "knowledge_error"
    http_status = 500

    def __init__(
        self,
        message: Optional[str] = None,
        *,
        error_code: Optional[str] = None,
        http_status: Optional[int] = None,
    ) -> None:
        self.safe_message = message or "Knowledge operation failed."
        super().__init__(self.safe_message)
        if error_code:
            self.error_code = error_code
        if http_status is not None:
            self.http_status = http_status


class KnowledgeNotFoundError(KnowledgeError):
    error_code = "knowledge_not_found"
    http_status = 404


class KnowledgeConflictError(KnowledgeError):
    error_code = "knowledge_conflict"
    http_status = 409


class KnowledgePermissionError(KnowledgeError):
    error_code = "knowledge_permission_denied"
    http_status = 403


class KnowledgeValidationError(KnowledgeError):
    error_code = "knowledge_invalid_request"
    http_status = 422


class UnsupportedDocumentError(KnowledgeError):
    error_code = "unsupported_document_type"
    http_status = 415


class UploadTooLargeError(KnowledgeError):
    error_code = "document_too_large"
    http_status = 413


class InvalidDocumentContentError(KnowledgeError):
    error_code = "invalid_document_content"
    http_status = 422


class DocumentExtractionError(KnowledgeError):
    error_code = "document_extraction_failed"
    http_status = 422


class DocumentChunkLimitError(KnowledgeError):
    error_code = "chunk_limit_exceeded"
    http_status = 422


class KnowledgeStorageError(KnowledgeError):
    error_code = "document_storage_failed"
    http_status = 500


class EmbeddingError(KnowledgeError):
    error_code = "embedding_failed"
    http_status = 502


class EmbeddingConfigurationError(EmbeddingError):
    error_code = "embedding_configuration_error"
    http_status = 503


class EmbeddingTimeoutError(EmbeddingError):
    error_code = "embedding_timeout"
    http_status = 504


class EmbeddingResponseError(EmbeddingError):
    error_code = "embedding_invalid_response"
    http_status = 502


class EmbeddingDimensionMismatchError(EmbeddingError):
    error_code = "embedding_dimension_mismatch"
    http_status = 502
