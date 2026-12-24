"""Tenant- and user-scoped conversation memory services."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Conversation, ConversationMessage, UserMemory

_MAX_MESSAGE_CHARS = 32000
_MAX_TITLE_CHARS = 200
_MAX_PREVIEW_CHARS = 160


class ConversationNotFoundError(Exception):
    pass


class MemoryNotFoundError(Exception):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _title_from_message(message: str) -> str:
    text = " ".join((message or "").split())
    if not text:
        return "New conversation"
    if len(text) > 80:
        return text[:77].rstrip() + "..."
    return text


def preview_text(message: str) -> str:
    text = " ".join((message or "").split())
    if len(text) > _MAX_PREVIEW_CHARS:
        return text[: _MAX_PREVIEW_CHARS - 3].rstrip() + "..."
    return text


def create_conversation(
    db: Session,
    *,
    company_id: int,
    user_id: int,
    title: Optional[str] = None,
) -> Conversation:
    now = _utcnow()
    conversation = Conversation(
        id=str(uuid.uuid4()),
        company_id=int(company_id),
        user_id=int(user_id),
        title=(title or "New conversation").strip()[:_MAX_TITLE_CHARS]
        or "New conversation",
        created_at=now,
        updated_at=now,
    )
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    return conversation


def get_owned_conversation(
    db: Session,
    conversation_id: str,
    *,
    company_id: int,
    user_id: int,
) -> Conversation:
    conversation = (
        db.query(Conversation)
        .filter(
            Conversation.id == (conversation_id or "").strip(),
            Conversation.company_id == int(company_id),
            Conversation.user_id == int(user_id),
        )
        .first()
    )
    if conversation is None:
        raise ConversationNotFoundError("Conversation not found.")
    return conversation


def append_message(
    db: Session,
    conversation: Conversation,
    *,
    role: str,
    content: str,
    user_id: Optional[int] = None,
    agent_id: Optional[str] = None,
    execution_id: Optional[str] = None,
    metadata: Optional[dict] = None,
    commit: bool = True,
    flush: bool = True,
) -> ConversationMessage:
    normalized_role = (role or "").strip().lower()
    if normalized_role not in ("user", "assistant"):
        raise ValueError("Unsupported conversation message role.")
    text = (content or "").strip()
    if not text:
        raise ValueError("Conversation message cannot be blank.")
    text = text[:_MAX_MESSAGE_CHARS]

    if (
        normalized_role == "user"
        and conversation.title in ("New conversation", "New Support Chat")
    ):
        prior_count = (
            db.query(func.count(ConversationMessage.id))
            .filter(
                ConversationMessage.conversation_id == conversation.id,
                ConversationMessage.company_id == conversation.company_id,
            )
            .scalar()
            or 0
        )
        if int(prior_count) == 0:
            conversation.title = _title_from_message(text)

    now = _utcnow()
    message = ConversationMessage(
        conversation_id=conversation.id,
        company_id=conversation.company_id,
        user_id=user_id,
        role=normalized_role,
        content=text,
        agent_id=agent_id,
        execution_id=execution_id,
        metadata_json=(
            json.dumps(metadata, separators=(",", ":"), sort_keys=True)
            if metadata
            else None
        ),
        created_at=now,
    )
    conversation.updated_at = now
    db.add(message)
    if not commit:
        # Callers persisting a complete turn commit once so a failed request
        # can never leave an orphaned user message in the transcript.
        if flush:
            db.flush()
        return message
    db.commit()
    db.refresh(message)
    return message


@dataclass(frozen=True)
class ConversationSummary:
    conversation: Conversation
    message_count: int
    last_message_preview: Optional[str]


def list_conversations(
    db: Session,
    *,
    company_id: int,
    user_id: int,
    limit: int = 30,
    offset: int = 0,
) -> Tuple[List[ConversationSummary], bool]:
    bounded_limit = max(1, min(int(limit), 100))
    bounded_offset = max(0, min(int(offset), 5000))
    query = (
        db.query(Conversation)
        .filter(
            Conversation.company_id == int(company_id),
            Conversation.user_id == int(user_id),
            Conversation.archived_at.is_(None),
        )
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
    )
    rows = query.offset(bounded_offset).limit(bounded_limit + 1).all()
    has_more = len(rows) > bounded_limit
    page = rows[:bounded_limit]
    ids = [row.id for row in page]
    if not ids:
        return [], has_more

    counts: Dict[str, int] = {
        conversation_id: int(count)
        for conversation_id, count in db.query(
            ConversationMessage.conversation_id, func.count(ConversationMessage.id)
        )
        .filter(ConversationMessage.conversation_id.in_(ids))
        .group_by(ConversationMessage.conversation_id)
        .all()
    }
    latest_ids = (
        select(func.max(ConversationMessage.id))
        .where(ConversationMessage.conversation_id.in_(ids))
        .group_by(ConversationMessage.conversation_id)
        .scalar_subquery()
    )
    previews: Dict[str, str] = {
        row.conversation_id: preview_text(row.content)
        for row in db.query(ConversationMessage)
        .filter(ConversationMessage.id.in_(latest_ids))
        .all()
    }
    return (
        [
            ConversationSummary(
                conversation=row,
                message_count=counts.get(row.id, 0),
                last_message_preview=previews.get(row.id),
            )
            for row in page
        ],
        has_more,
    )


def conversation_messages(
    db: Session, conversation: Conversation, *, limit: int = 500
) -> List[ConversationMessage]:
    return (
        db.query(ConversationMessage)
        .filter(
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.company_id == conversation.company_id,
        )
        .order_by(ConversationMessage.id.asc())
        .limit(max(1, min(int(limit), 1000)))
        .all()
    )


def recent_history(
    db: Session,
    conversation: Conversation,
    *,
    max_messages: int,
    max_chars: int,
) -> Tuple[Tuple[str, str], ...]:
    """Returns oldest-to-newest user/assistant turns within a hard budget."""
    rows = (
        db.query(ConversationMessage)
        .filter(
            ConversationMessage.conversation_id == conversation.id,
            ConversationMessage.company_id == conversation.company_id,
            ConversationMessage.role.in_(("user", "assistant")),
        )
        .order_by(ConversationMessage.id.desc())
        .limit(max(1, min(int(max_messages), 100)))
        .all()
    )
    selected: List[Tuple[str, str]] = []
    used = 0
    budget = max(500, int(max_chars))
    for row in rows:  # newest first
        text = " ".join((row.content or "").split())
        if not text:
            continue
        if used + len(text) > budget and selected:
            break
        selected.append((row.role, text[:budget]))
        used += len(text)
    selected.reverse()
    return tuple(selected)


def rename_conversation(db: Session, conversation: Conversation, title: str) -> Conversation:
    clean = " ".join((title or "").split())[:_MAX_TITLE_CHARS]
    if not clean:
        raise ValueError("Conversation title cannot be blank.")
    conversation.title = clean
    conversation.updated_at = _utcnow()
    db.commit()
    db.refresh(conversation)
    return conversation


def delete_conversation(db: Session, conversation: Conversation) -> None:
    db.delete(conversation)
    db.commit()


# ---------------------------------------------------------------------------
# Explicit user memory
# ---------------------------------------------------------------------------


def list_memories(db: Session, *, company_id: int, user_id: int) -> List[UserMemory]:
    return (
        db.query(UserMemory)
        .filter(
            UserMemory.company_id == int(company_id),
            UserMemory.user_id == int(user_id),
        )
        .order_by(UserMemory.updated_at.desc(), UserMemory.id.desc())
        .limit(200)
        .all()
    )


def upsert_memory(
    db: Session,
    *,
    company_id: int,
    user_id: int,
    key: str,
    value: str,
    source_conversation_id: Optional[str] = None,
) -> UserMemory:
    clean_key = (key or "").strip().lower()
    clean_value = (value or "").strip()
    if not clean_key or not clean_value:
        raise ValueError("Memory key and value are required.")
    entry = (
        db.query(UserMemory)
        .filter(
            UserMemory.company_id == int(company_id),
            UserMemory.user_id == int(user_id),
            UserMemory.key == clean_key,
        )
        .first()
    )
    if entry is None:
        entry = UserMemory(
            company_id=int(company_id),
            user_id=int(user_id),
            key=clean_key,
            value=clean_value[:2000],
            source_conversation_id=source_conversation_id,
        )
        db.add(entry)
    else:
        entry.value = clean_value[:2000]
        if source_conversation_id:
            entry.source_conversation_id = source_conversation_id
        entry.updated_at = _utcnow()
    db.commit()
    db.refresh(entry)
    return entry


def delete_memory(db: Session, memory_id: int, *, company_id: int, user_id: int) -> None:
    entry = (
        db.query(UserMemory)
        .filter(
            UserMemory.id == int(memory_id),
            UserMemory.company_id == int(company_id),
            UserMemory.user_id == int(user_id),
        )
        .first()
    )
    if entry is None:
        raise MemoryNotFoundError("Memory entry not found.")
    db.delete(entry)
    db.commit()


def memory_context(db: Session, *, company_id: int, user_id: int) -> Tuple[str, ...]:
    entries = list_memories(db, company_id=company_id, user_id=user_id)[:20]
    return tuple(f"{entry.key}: {entry.value[:300]}" for entry in entries)
