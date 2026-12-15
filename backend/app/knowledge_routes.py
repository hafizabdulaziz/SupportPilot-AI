"""Authenticated, tenant-scoped FastAPI endpoints for Knowledge Base & RAG."""

import logging
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.config import settings
from app.database import get_db
from app.knowledge.errors import (
    KnowledgeConflictError,
    KnowledgeError,
    KnowledgeNotFoundError,
    UploadTooLargeError,
)
from app.knowledge.ingestion import (
    archive_knowledge_base,
    create_document,
    delete_document,
    reprocess_document,
)
from app.knowledge.retrieval import create_retrieval_log, search_knowledge
from app.limiter import limiter
from app.models import KnowledgeBase, KnowledgeDocument
from app.schemas import (
    KnowledgeBaseCreateRequest,
    KnowledgeBaseListResponse,
    KnowledgeBaseOut,
    KnowledgeBaseUpdateRequest,
    KnowledgeDocumentListResponse,
    KnowledgeDocumentOut,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
    KnowledgeSearchResultOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/knowledge", tags=["Knowledge"])

KNOWLEDGE_READ_ROLES = frozenset({"owner", "admin", "agent", "analyst"})
KNOWLEDGE_MANAGE_ROLES = frozenset({"owner", "admin", "agent"})


def _require_role(context: dict, allowed: frozenset[str], action: str) -> None:
    membership = context["membership"]
    if membership.role not in allowed:
        logger.warning(
            "knowledge.access.denied user_id=%s company_id=%s role=%s action=%s",
            context["user"].id,
            context["company"].id,
            membership.role,
            action,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for this knowledge operation.",
        )


def _map_error(exc: KnowledgeError, *, company_id: int) -> HTTPException:
    if exc.http_status >= 500:
        logger.error(
            "knowledge.request.failed company_id=%s error_code=%s status=%s",
            company_id,
            exc.error_code,
            exc.http_status,
        )
        detail = "Internal server error." if exc.http_status >= 500 and exc.error_code in (
            "knowledge_error",
            "document_storage_failed",
        ) else exc.safe_message
    else:
        logger.info(
            "knowledge.request.rejected company_id=%s error_code=%s status=%s",
            company_id,
            exc.error_code,
            exc.http_status,
        )
        detail = exc.safe_message
    return HTTPException(status_code=exc.http_status, detail=detail)


def _get_kb(db: Session, company_id: int, kb_id: int) -> KnowledgeBase:
    base = (
        db.query(KnowledgeBase)
        .filter(
            KnowledgeBase.id == kb_id,
            KnowledgeBase.company_id == company_id,
        )
        .first()
    )
    if base is None:
        raise KnowledgeNotFoundError("Knowledge base not found.")
    return base


def _get_document(db: Session, company_id: int, document_id: int) -> KnowledgeDocument:
    document = (
        db.query(KnowledgeDocument)
        .filter(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.company_id == company_id,
        )
        .first()
    )
    if document is None:
        raise KnowledgeNotFoundError("Document not found.")
    return document


def _counts_for_bases(
    db: Session, company_id: int, kb_ids: List[int]
) -> dict[int, tuple[int, int]]:
    if not kb_ids:
        return {}
    rows = (
        db.query(
            KnowledgeDocument.knowledge_base_id,
            func.count(KnowledgeDocument.id),
            func.sum(
                case((KnowledgeDocument.status == "completed", 1), else_=0)
            ),
        )
        .filter(
            KnowledgeDocument.company_id == company_id,
            KnowledgeDocument.knowledge_base_id.in_(kb_ids),
        )
        .group_by(KnowledgeDocument.knowledge_base_id)
        .all()
    )
    return {
        int(row[0]): (int(row[1] or 0), int(row[2] or 0))
        for row in rows
    }


def _kb_out(
    kb: KnowledgeBase, counts: tuple[int, int] = (0, 0)
) -> KnowledgeBaseOut:
    return KnowledgeBaseOut(
        id=kb.id,
        name=kb.name,
        description=kb.description,
        is_enabled=bool(kb.is_enabled),
        is_archived=bool(kb.is_archived),
        document_count=counts[0],
        ready_document_count=counts[1],
        created_at=kb.created_at,
        updated_at=kb.updated_at,
    )


def _doc_out(doc: KnowledgeDocument) -> KnowledgeDocumentOut:
    return KnowledgeDocumentOut(
        id=doc.id,
        knowledge_base_id=doc.knowledge_base_id,
        filename=doc.filename,
        content_type=doc.content_type,
        file_size=int(doc.file_size or 0),
        status=doc.status,
        error_code=doc.error_code,
        error_message=doc.error_message,
        page_count=int(doc.page_count or 0),
        chunk_count=int(doc.chunk_count or 0),
        embedding_provider=doc.embedding_provider,
        embedding_model=doc.embedding_model,
        embedding_dimension=doc.embedding_dimension,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        processed_at=doc.processed_at,
    )


@router.get("/bases", response_model=KnowledgeBaseListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_knowledge_bases(
    request: Request,
    include_archived: bool = Query(False),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_READ_ROLES, "list_bases")
    company_id = int(context["company"].id)
    query = db.query(KnowledgeBase).filter(KnowledgeBase.company_id == company_id)
    if not include_archived:
        query = query.filter(KnowledgeBase.is_archived.is_(False))
    rows = query.order_by(KnowledgeBase.id.desc()).limit(200).all()
    counts = _counts_for_bases(db, company_id, [row.id for row in rows])
    return KnowledgeBaseListResponse(
        knowledge_bases=[
            _kb_out(row, counts.get(row.id, (0, 0))) for row in rows
        ]
    )


@router.post("/bases", response_model=KnowledgeBaseOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def create_knowledge_base(
    request: Request,
    payload: KnowledgeBaseCreateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_MANAGE_ROLES, "create_base")
    company_id = int(context["company"].id)
    base = KnowledgeBase(
        company_id=company_id,
        name=payload.name,
        description=(payload.description.strip() if payload.description else None),
        is_enabled=True,
        is_archived=False,
        created_by_user_id=int(context["user"].id),
    )
    try:
        db.add(base)
        db.commit()
        db.refresh(base)
    except Exception as exc:
        db.rollback()
        logger.error(
            "knowledge.base.create_failed company_id=%s error_type=%s",
            company_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "knowledge.base.created knowledge_base_id=%s company_id=%s",
        base.id,
        company_id,
    )
    return _kb_out(base, (0, 0))


@router.get("/bases/{kb_id}", response_model=KnowledgeBaseOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_knowledge_base(
    request: Request,
    kb_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_READ_ROLES, "get_base")
    company_id = int(context["company"].id)
    try:
        base = _get_kb(db, company_id, kb_id)
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)
    counts = _counts_for_bases(db, company_id, [base.id]).get(base.id, (0, 0))
    return _kb_out(base, counts)


@router.put("/bases/{kb_id}", response_model=KnowledgeBaseOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_knowledge_base(
    request: Request,
    kb_id: int,
    payload: KnowledgeBaseUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_MANAGE_ROLES, "update_base")
    company_id = int(context["company"].id)
    try:
        base = _get_kb(db, company_id, kb_id)
        if base.is_archived:
            raise KnowledgeConflictError(
                "Archived knowledge bases cannot be modified.",
                error_code="knowledge_base_archived",
            )
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)
    fields_set = payload.model_fields_set
    if "name" in fields_set and payload.name is not None:
        base.name = payload.name
    if "description" in fields_set:
        base.description = payload.description.strip() if payload.description else None
    if payload.is_enabled is not None:
        base.is_enabled = bool(payload.is_enabled)
    try:
        db.commit()
        db.refresh(base)
    except Exception as exc:
        db.rollback()
        logger.error(
            "knowledge.base.update_failed knowledge_base_id=%s company_id=%s error_type=%s",
            kb_id,
            company_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    counts = _counts_for_bases(db, company_id, [base.id]).get(base.id, (0, 0))
    logger.info(
        "knowledge.base.updated knowledge_base_id=%s company_id=%s enabled=%s",
        base.id,
        company_id,
        base.is_enabled,
    )
    return _kb_out(base, counts)


@router.delete("/bases/{kb_id}", response_model=KnowledgeBaseOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def delete_knowledge_base(
    request: Request,
    kb_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_MANAGE_ROLES, "archive_base")
    company_id = int(context["company"].id)
    try:
        base = _get_kb(db, company_id, kb_id)
        base = archive_knowledge_base(db, base)
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)
    counts = _counts_for_bases(db, company_id, [base.id]).get(base.id, (0, 0))
    return _kb_out(base, counts)


@router.get("/bases/{kb_id}/documents", response_model=KnowledgeDocumentListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_documents(
    request: Request,
    kb_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_READ_ROLES, "list_documents")
    company_id = int(context["company"].id)
    try:
        _get_kb(db, company_id, kb_id)
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)
    rows = (
        db.query(KnowledgeDocument)
        .filter(
            KnowledgeDocument.company_id == company_id,
            KnowledgeDocument.knowledge_base_id == kb_id,
        )
        .order_by(KnowledgeDocument.id.desc())
        .limit(200)
        .all()
    )
    return KnowledgeDocumentListResponse(documents=[_doc_out(row) for row in rows])


@router.post(
    "/bases/{kb_id}/documents",
    response_model=KnowledgeDocumentOut,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def upload_document(
    request: Request,
    kb_id: int,
    file: UploadFile = File(...),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_MANAGE_ROLES, "upload_document")
    company_id = int(context["company"].id)
    try:
        base = _get_kb(db, company_id, kb_id)
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)

    max_bytes = max(1024, int(settings.knowledge_max_upload_bytes))
    try:
        data = file.file.read(max_bytes + 1)
    except Exception as exc:
        logger.warning(
            "knowledge.document.upload_read_failed company_id=%s knowledge_base_id=%s error_type=%s",
            company_id,
            kb_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not read the uploaded file.",
        )
    finally:
        try:
            file.file.close()
        except Exception:
            pass
    if len(data) > max_bytes:
        exc = UploadTooLargeError("The uploaded file exceeds the maximum allowed size.")
        raise _map_error(exc, company_id=company_id)
    original_name = file.filename
    content_type = file.content_type
    try:
        document = create_document(
            db,
            company_id=company_id,
            knowledge_base=base,
            uploaded_by_user_id=int(context["user"].id),
            filename=original_name,
            content_type=content_type,
            data=data,
        )
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)
    except Exception as exc:
        logger.error(
            "knowledge.document.upload_failed company_id=%s knowledge_base_id=%s error_type=%s",
            company_id,
            kb_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    return _doc_out(document)


@router.get("/documents/{document_id}", response_model=KnowledgeDocumentOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_document(
    request: Request,
    document_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_READ_ROLES, "get_document")
    company_id = int(context["company"].id)
    try:
        document = _get_document(db, company_id, document_id)
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)
    return _doc_out(document)


@router.post(
    "/documents/{document_id}/reprocess",
    response_model=KnowledgeDocumentOut,
)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def reprocess_document_endpoint(
    request: Request,
    document_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_MANAGE_ROLES, "reprocess_document")
    company_id = int(context["company"].id)
    try:
        document = _get_document(db, company_id, document_id)
        base = _get_kb(db, company_id, int(document.knowledge_base_id))
        if base.is_archived:
            raise KnowledgeConflictError(
                "Documents in archived knowledge bases cannot be reprocessed.",
                error_code="knowledge_base_archived",
            )
        document = reprocess_document(db, document)
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)
    except Exception as exc:
        logger.error(
            "knowledge.document.reprocess_failed document_id=%s company_id=%s error_type=%s",
            document_id,
            company_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    return _doc_out(document)


@router.delete("/documents/{document_id}")
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def delete_document_endpoint(
    request: Request,
    document_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_MANAGE_ROLES, "delete_document")
    company_id = int(context["company"].id)
    try:
        document = _get_document(db, company_id, document_id)
        delete_document(db, document)
    except KnowledgeError as exc:
        raise _map_error(exc, company_id=company_id)
    except Exception as exc:
        logger.error(
            "knowledge.document.delete_unexpected document_id=%s company_id=%s error_type=%s",
            document_id,
            company_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    return {"success": True}


@router.post("/search", response_model=KnowledgeSearchResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def search_knowledge_endpoint(
    request: Request,
    payload: KnowledgeSearchRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, KNOWLEDGE_READ_ROLES, "search")
    company = context["company"]
    user = context["user"]
    company_id = int(company.id)
    if payload.company_id is not None and payload.company_id != company_id:
        logger.warning(
            "knowledge.search.company_mismatch user_id=%s session_company=%s requested_company=%s",
            user.id,
            company_id,
            payload.company_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Company context mismatch.",
        )
    kb_ids = payload.knowledge_base_ids
    if kb_ids:
        owned = (
            db.query(KnowledgeBase.id)
            .filter(
                KnowledgeBase.company_id == company_id,
                KnowledgeBase.id.in_(kb_ids),
                KnowledgeBase.is_archived.is_(False),
            )
            .all()
        )
        found = {int(row[0]) for row in owned}
        if any(kb_id not in found for kb_id in kb_ids):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Knowledge base not found.",
            )
    try:
        outcome = search_knowledge(
            db,
            company_id=company_id,
            query=payload.query,
            knowledge_base_ids=kb_ids,
            top_k=payload.top_k,
            min_score=payload.min_score,
        )
    except KnowledgeError as exc:
        try:
            db.add(
                create_retrieval_log(
                    company_id=company_id,
                    user_id=int(user.id),
                    execution_id=None,
                    source="search_api",
                    knowledge_base_ids=kb_ids,
                    top_k=payload.top_k or settings.knowledge_retrieval_default_top_k,
                    result_count=0,
                    status=exc.error_code,
                    duration_ms=0,
                )
            )
            db.commit()
        except Exception:
            db.rollback()
        raise _map_error(exc, company_id=company_id)
    except Exception as exc:
        logger.error(
            "knowledge.search.failed company_id=%s error_type=%s",
            company_id,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )

    try:
        db.add(
            create_retrieval_log(
                company_id=company_id,
                user_id=int(user.id),
                execution_id=None,
                source="search_api",
                knowledge_base_ids=kb_ids,
                top_k=payload.top_k or settings.knowledge_retrieval_default_top_k,
                result_count=len(outcome.results),
                status=outcome.status,
                duration_ms=outcome.duration_ms,
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        logger.warning("knowledge.search.audit_persist_failed company_id=%s", company_id)

    results = [
        KnowledgeSearchResultOut(
            chunk_id=item.chunk_id,
            document_id=item.document_id,
            knowledge_base_id=item.knowledge_base_id,
            knowledge_base_name=item.knowledge_base_name,
            filename=item.filename,
            page_number=item.page_number,
            chunk_index=item.chunk_index,
            section=item.section,
            score=item.score,
            content=item.content,
        )
        for item in outcome.results
    ]
    return KnowledgeSearchResponse(
        query=payload.query,
        status=outcome.status,
        knowledge_used=bool(results),
        results=results,
        total=len(results),
        embedding_provider=outcome.provider,
        embedding_model=outcome.model,
        embedding_dimension=outcome.dimension,
    )
