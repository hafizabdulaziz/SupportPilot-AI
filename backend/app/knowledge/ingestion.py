"""Document ingestion lifecycle: validation, extraction, chunking, embeddings,
persistence, failure handling and safe cleanup."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.knowledge.chunker import chunk_document
from app.knowledge.embeddings import EmbeddingProvider, create_embedding_provider
from app.knowledge.errors import (
    InvalidDocumentContentError,
    KnowledgeConflictError,
    KnowledgeError,
    KnowledgeStorageError,
    UnsupportedDocumentError,
    UploadTooLargeError,
)
from app.knowledge.extractor import (
    ALLOWED_EXTENSIONS,
    ExtractedDocument,
    extract_document,
    file_extension,
    sanitize_filename,
)
from app.knowledge.storage import (
    delete_document_bytes,
    read_document_bytes,
    save_document_bytes,
)
from app.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _mark_failed(
    db: Session,
    *,
    document_id: int,
    company_id: int,
    error_code: str,
    safe_message: str,
) -> KnowledgeDocument | None:
    try:
        db.rollback()
        db.query(KnowledgeChunk).filter(
            KnowledgeChunk.document_id == document_id,
            KnowledgeChunk.company_id == company_id,
        ).delete(synchronize_session=False)
        row = (
            db.query(KnowledgeDocument)
            .filter(
                KnowledgeDocument.id == document_id,
                KnowledgeDocument.company_id == company_id,
            )
            .first()
        )
        if row is None:
            db.commit()
            return None
        row.status = "failed"
        row.error_code = error_code[:64]
        row.error_message = safe_message[:500]
        row.page_count = 0
        row.chunk_count = 0
        row.embedding_provider = None
        row.embedding_model = None
        row.embedding_dimension = None
        row.processed_at = None
        db.commit()
        db.refresh(row)
        return row
    except Exception:
        db.rollback()
        logger.error(
            "knowledge.ingestion.failure_state_persist_failed document_id=%s company_id=%s",
            document_id,
            company_id,
        )
        return None


def process_document(
    db: Session,
    document: KnowledgeDocument,
    raw_bytes: bytes,
    *,
    extracted: ExtractedDocument | None = None,
    provider: EmbeddingProvider | None = None,
) -> KnowledgeDocument:
    """Runs extraction/chunking/embedding and replaces document chunks atomically.

    Validation errors that should reject an upload before a document row exists
    are raised by the caller. Errors during processing are captured on the
    document as a safe status/error so the UI can show and retry them.
    """

    company_id = int(document.company_id)
    document_id = int(document.id)
    try:
        extension = file_extension(document.filename)
        if extracted is None:
            extracted = extract_document(raw_bytes, extension)
        chunks = chunk_document(extracted)
        embedding_provider = provider or create_embedding_provider()
        embedding = embedding_provider.embed([chunk.content for chunk in chunks])
        if len(embedding.vectors) != len(chunks):
            raise KnowledgeError(
                "Embedding provider returned an unexpected number of vectors.",
                error_code="embedding_count_mismatch",
                http_status=502,
            )
        expected_dimension = embedding.dimension
        for vector in embedding.vectors:
            if len(vector) != expected_dimension:
                raise KnowledgeError(
                    "Embedding provider returned inconsistent vector dimensions.",
                    error_code="embedding_dimension_mismatch",
                    http_status=502,
                )

        db.query(KnowledgeChunk).filter(
            KnowledgeChunk.document_id == document_id,
            KnowledgeChunk.company_id == company_id,
        ).delete(synchronize_session=False)

        for index, (chunk, vector) in enumerate(zip(chunks, embedding.vectors)):
            db.add(
                KnowledgeChunk(
                    company_id=company_id,
                    knowledge_base_id=int(document.knowledge_base_id),
                    document_id=document_id,
                    chunk_index=index,
                    page_number=chunk.page_number,
                    section=(chunk.section or None),
                    content=chunk.content,
                    char_count=len(chunk.content),
                    embedding_provider=embedding.provider,
                    embedding_model=embedding.model,
                    embedding_dimension=expected_dimension,
                    embedding_json=json.dumps(vector, separators=(",", ":")),
                )
            )

        document.status = "completed"
        document.error_code = None
        document.error_message = None
        document.page_count = int(extracted.page_count)
        document.chunk_count = len(chunks)
        document.embedding_provider = embedding.provider
        document.embedding_model = embedding.model
        document.embedding_dimension = expected_dimension
        document.processed_at = _utcnow()
        db.commit()
        db.refresh(document)
        logger.info(
            "knowledge.document.processed document_id=%s company_id=%s chunks=%s pages=%s provider=%s model=%s dimension=%s",
            document_id,
            company_id,
            len(chunks),
            extracted.page_count,
            embedding.provider,
            embedding.model,
            expected_dimension,
        )
        return document
    except KnowledgeError as exc:
        logger.warning(
            "knowledge.document.processing_failed document_id=%s company_id=%s error_code=%s",
            document_id,
            company_id,
            exc.error_code,
        )
        failed = _mark_failed(
            db,
            document_id=document_id,
            company_id=company_id,
            error_code=exc.error_code,
            safe_message=exc.safe_message,
        )
        if failed is not None:
            return failed
        raise
    except Exception as exc:
        logger.error(
            "knowledge.document.processing_unexpected document_id=%s company_id=%s error_type=%s",
            document_id,
            company_id,
            type(exc).__name__,
        )
        failed = _mark_failed(
            db,
            document_id=document_id,
            company_id=company_id,
            error_code="ingestion_failed",
            safe_message="Document processing failed. Please try reprocessing the document.",
        )
        if failed is not None:
            return failed
        raise KnowledgeError("Document processing failed.") from exc


def create_document(
    db: Session,
    *,
    company_id: int,
    knowledge_base: KnowledgeBase,
    uploaded_by_user_id: int | None,
    filename: str | None,
    content_type: str | None,
    data: bytes,
    provider: EmbeddingProvider | None = None,
) -> KnowledgeDocument:
    if knowledge_base.is_archived:
        raise KnowledgeConflictError(
            "Knowledge base is archived and cannot receive documents.",
            error_code="knowledge_base_archived",
        )
    if not data:
        raise InvalidDocumentContentError("The uploaded file is empty.", error_code="empty_file")
    safe_name = sanitize_filename(filename)
    extension = file_extension(safe_name)
    if extension not in ALLOWED_EXTENSIONS:
        raise UnsupportedDocumentError(
            "Unsupported document format. Allowed formats: PDF, DOCX, TXT, Markdown, CSV.",
            error_code="unsupported_file_type",
        )
    max_bytes = max(1024, int(settings.knowledge_max_upload_bytes))
    if len(data) > max_bytes:
        raise UploadTooLargeError(
            "The uploaded file exceeds the maximum allowed size.",
            error_code="document_too_large",
        )

    sha256 = hashlib.sha256(data).hexdigest()
    duplicate = (
        db.query(KnowledgeDocument.id)
        .filter(
            KnowledgeDocument.company_id == company_id,
            KnowledgeDocument.knowledge_base_id == knowledge_base.id,
            KnowledgeDocument.sha256 == sha256,
        )
        .first()
    )
    if duplicate is not None:
        raise KnowledgeConflictError(
            "A document with identical content already exists in this knowledge base.",
            error_code="duplicate_document",
        )

    # Validate format/extraction before storing bytes or creating a document row.
    extracted = extract_document(data, extension)
    storage_key = save_document_bytes(company_id, data)
    document = KnowledgeDocument(
        company_id=company_id,
        knowledge_base_id=knowledge_base.id,
        filename=safe_name,
        storage_key=storage_key,
        content_type=(content_type or "")[:120] or None,
        file_size=len(data),
        sha256=sha256,
        status="processing",
        uploaded_by_user_id=uploaded_by_user_id,
    )
    try:
        db.add(document)
        db.commit()
        db.refresh(document)
    except IntegrityError as exc:
        db.rollback()
        try:
            delete_document_bytes(company_id, storage_key)
        except KnowledgeStorageError:
            pass
        raise KnowledgeConflictError(
            "A document with identical content already exists in this knowledge base.",
            error_code="duplicate_document",
        ) from exc
    except Exception as exc:
        db.rollback()
        try:
            delete_document_bytes(company_id, storage_key)
        except KnowledgeStorageError:
            pass
        logger.error(
            "knowledge.document.create_failed company_id=%s error_type=%s",
            company_id,
            type(exc).__name__,
        )
        raise KnowledgeError("Could not create the document record.") from exc

    logger.info(
        "knowledge.document.created document_id=%s company_id=%s knowledge_base_id=%s size_bytes=%s",
        document.id,
        company_id,
        knowledge_base.id,
        len(data),
    )
    return process_document(
        db, document, data, extracted=extracted, provider=provider
    )


def reprocess_document(
    db: Session,
    document: KnowledgeDocument,
    *,
    provider: EmbeddingProvider | None = None,
) -> KnowledgeDocument:
    if document.status == "processing":
        raise KnowledgeConflictError(
            "Document is already being processed.",
            error_code="document_processing_in_progress",
        )
    try:
        raw_bytes = read_document_bytes(int(document.company_id), document.storage_key)
    except KnowledgeStorageError as exc:
        logger.warning(
            "knowledge.document.reprocess_missing_file document_id=%s company_id=%s",
            document.id,
            document.company_id,
        )
        raise KnowledgeConflictError(
            "The original document file is not available for reprocessing.",
            error_code="original_file_unavailable",
        ) from exc
    document.status = "processing"
    document.error_code = None
    document.error_message = None
    try:
        db.commit()
        db.refresh(document)
    except Exception as exc:
        db.rollback()
        raise KnowledgeError("Could not start document reprocessing.") from exc
    logger.info(
        "knowledge.document.reprocess_started document_id=%s company_id=%s",
        document.id,
        document.company_id,
    )
    return process_document(db, document, raw_bytes, provider=provider)


def delete_document(db: Session, document: KnowledgeDocument) -> None:
    company_id = int(document.company_id)
    document_id = int(document.id)
    storage_key = document.storage_key
    try:
        db.query(KnowledgeChunk).filter(
            KnowledgeChunk.document_id == document_id,
            KnowledgeChunk.company_id == company_id,
        ).delete(synchronize_session=False)
        db.delete(document)
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error(
            "knowledge.document.delete_failed document_id=%s company_id=%s error_type=%s",
            document_id,
            company_id,
            type(exc).__name__,
        )
        raise KnowledgeError("Could not delete the document.") from exc
    try:
        delete_document_bytes(company_id, storage_key)
    except KnowledgeStorageError:
        # Database records/chunks are already removed. The file name is opaque
        # and inaccessible through the API; log for operator cleanup.
        logger.warning(
            "knowledge.document.orphan_file_cleanup_failed document_id=%s company_id=%s",
            document_id,
            company_id,
        )
    logger.info(
        "knowledge.document.deleted document_id=%s company_id=%s",
        document_id,
        company_id,
    )


def archive_knowledge_base(db: Session, knowledge_base: KnowledgeBase) -> KnowledgeBase:
    try:
        knowledge_base.is_archived = True
        knowledge_base.is_enabled = False
        db.commit()
        db.refresh(knowledge_base)
    except Exception as exc:
        db.rollback()
        raise KnowledgeError("Could not archive the knowledge base.") from exc
    logger.info(
        "knowledge.base.archived knowledge_base_id=%s company_id=%s",
        knowledge_base.id,
        knowledge_base.company_id,
    )
    return knowledge_base
