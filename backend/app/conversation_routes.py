"""Authenticated, user- and company-scoped conversation and memory APIs.

Every query is constrained by the company and user id from the verified
session. No endpoint accepts a browser-supplied owner or company selector.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.config import settings
from app.conversations import service
from app.database import get_db
from app.limiter import limiter
from app.schemas import (
    ConversationCreateRequest,
    ConversationDetailOut,
    ConversationListResponse,
    ConversationMessageOut,
    ConversationOut,
    ConversationUpdateRequest,
    UserMemoryCreateRequest,
    UserMemoryListResponse,
    UserMemoryOut,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/conversations", tags=["Conversations"])
memory_router = APIRouter(prefix="/api/memory", tags=["Memory"])


def _scope(context: dict) -> tuple[int, int]:
    return int(context["company"].id), int(context["user"].id)


def _conversation_out(
    conversation,
    *,
    message_count: int = 0,
    last_message_preview: str | None = None,
) -> ConversationOut:
    return ConversationOut(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        message_count=message_count,
        last_message_preview=last_message_preview,
    )


def _not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found."
    )


@router.get("", response_model=ConversationListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_conversations(
    request: Request,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0, le=5000),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id, user_id = _scope(context)
    summaries, has_more = service.list_conversations(
        db,
        company_id=company_id,
        user_id=user_id,
        limit=limit,
        offset=offset,
    )
    return ConversationListResponse(
        conversations=[
            _conversation_out(
                summary.conversation,
                message_count=summary.message_count,
                last_message_preview=summary.last_message_preview,
            )
            for summary in summaries
        ],
        has_more=has_more,
    )


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def create_conversation(
    request: Request,
    payload: ConversationCreateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id, user_id = _scope(context)
    conversation = service.create_conversation(
        db,
        company_id=company_id,
        user_id=user_id,
        title=payload.title,
    )
    return _conversation_out(conversation)


@router.get("/{conversation_id}", response_model=ConversationDetailOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_conversation(
    request: Request,
    conversation_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id, user_id = _scope(context)
    try:
        conversation = service.get_owned_conversation(
            db, conversation_id, company_id=company_id, user_id=user_id
        )
    except service.ConversationNotFoundError:
        raise _not_found()
    messages = service.conversation_messages(db, conversation)
    return ConversationDetailOut(
        **_conversation_out(
            conversation,
            message_count=len(messages),
            last_message_preview=(
                service.preview_text(messages[-1].content) if messages else None
            ),
        ).model_dump(),
        messages=[
            ConversationMessageOut(
                id=message.id,
                role=message.role,
                content=message.content,
                agent_id=message.agent_id,
                execution_id=message.execution_id,
                created_at=message.created_at,
            )
            for message in messages
        ],
    )


@router.patch("/{conversation_id}", response_model=ConversationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def rename_conversation(
    request: Request,
    conversation_id: str,
    payload: ConversationUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id, user_id = _scope(context)
    try:
        conversation = service.get_owned_conversation(
            db, conversation_id, company_id=company_id, user_id=user_id
        )
        service.rename_conversation(db, conversation, payload.title)
    except service.ConversationNotFoundError:
        raise _not_found()
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return _conversation_out(conversation)


@router.delete("/{conversation_id}")
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def delete_conversation(
    request: Request,
    conversation_id: str,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id, user_id = _scope(context)
    try:
        conversation = service.get_owned_conversation(
            db, conversation_id, company_id=company_id, user_id=user_id
        )
    except service.ConversationNotFoundError:
        raise _not_found()
    service.delete_conversation(db, conversation)
    return {"success": True}


# ---------------------------------------------------------------------------
# Explicit long-term memory
# ---------------------------------------------------------------------------


def _memory_out(entry) -> UserMemoryOut:
    return UserMemoryOut(
        id=entry.id,
        key=entry.key,
        value=entry.value,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


@memory_router.get("", response_model=UserMemoryListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_memory(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id, user_id = _scope(context)
    return UserMemoryListResponse(
        memories=[
            _memory_out(entry)
            for entry in service.list_memories(
                db, company_id=company_id, user_id=user_id
            )
        ]
    )


@memory_router.post("", response_model=UserMemoryOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def save_memory(
    request: Request,
    payload: UserMemoryCreateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id, user_id = _scope(context)
    entry = service.upsert_memory(
        db,
        company_id=company_id,
        user_id=user_id,
        key=payload.key,
        value=payload.value,
    )
    return _memory_out(entry)


@memory_router.delete("/{memory_id}")
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def delete_memory(
    request: Request,
    memory_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    company_id, user_id = _scope(context)
    try:
        service.delete_memory(
            db, memory_id, company_id=company_id, user_id=user_id
        )
    except service.MemoryNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Memory entry not found."
        )
    return {"success": True}
