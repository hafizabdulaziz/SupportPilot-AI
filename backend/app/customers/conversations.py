"""Persistent multi-conversation storage for customer chat.

Every conversation belongs to exactly one authenticated customer account.
Company support conversations additionally reference one company (and
optionally the customer's relationship row); general assistant conversations
have ``company_id = NULL``. Ownership is always derived from the authenticated
customer session, never from a client-supplied customer id.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.customers.conversation_titles import (
    DEFAULT_CONVERSATION_TITLE,
    generate_conversation_title,
    redact_sensitive_text,
)
from app.models import (
    Company,
    CustomerAccount,
    CustomerCompanyRelationship,
    CustomerConversation,
    CustomerConversationMessage,
    CustomerOrder,
)

ASSISTANT_GENERAL = "general"
ASSISTANT_COMPANY_SUPPORT = "company_support"
ASSISTANT_TYPES = (ASSISTANT_GENERAL, ASSISTANT_COMPANY_SUPPORT)
ACTIVE_STATUS = "active"

SUMMARY_TRIGGER_MESSAGES = 12
SUMMARY_RECENT_MESSAGES = 8
SUMMARY_MAX_CHARS = 1800
MAX_MESSAGE_CHARS = 8000


class ConversationError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _title_is_untouched(title: Optional[str]) -> bool:
    return not (title or "").strip() or title == DEFAULT_CONVERSATION_TITLE


def create_conversation(
    db: Session,
    account: CustomerAccount,
    *,
    assistant_type: str = ASSISTANT_GENERAL,
    company: Optional[Company] = None,
    relationship: Optional[CustomerCompanyRelationship] = None,
    commit: bool = True,
) -> CustomerConversation:
    if assistant_type not in ASSISTANT_TYPES:
        raise ConversationError(422, "Unsupported assistant type.")
    if assistant_type == ASSISTANT_COMPANY_SUPPORT and company is None:
        raise ConversationError(422, "A company is required for company support.")
    if assistant_type == ASSISTANT_GENERAL and company is not None:
        raise ConversationError(422, "General assistant conversations cannot be company-scoped.")
    if relationship is not None and company is not None and relationship.company_id != company.id:
        raise ConversationError(422, "Relationship does not belong to this company.")
    now = utc_now()
    conversation = CustomerConversation(
        id=uuid.uuid4().hex,
        customer_account_id=account.id,
        company_id=company.id if company is not None else None,
        relationship_id=relationship.id if relationship is not None else None,
        assistant_type=assistant_type,
        title=DEFAULT_CONVERSATION_TITLE,
        status=ACTIVE_STATUS,
        created_at=now,
        updated_at=now,
        last_message_at=None,
    )
    db.add(conversation)
    if commit:
        db.commit()
        db.refresh(conversation)
    else:
        db.flush()
    return conversation


def get_conversation_for_account(
    db: Session,
    account: CustomerAccount,
    conversation_id: str,
) -> Optional[CustomerConversation]:
    if not conversation_id:
        return None
    return (
        db.query(CustomerConversation)
        .filter(
            CustomerConversation.id == conversation_id,
            CustomerConversation.customer_account_id == account.id,
            CustomerConversation.status == ACTIVE_STATUS,
        )
        .first()
    )


def require_company_conversation(
    db: Session,
    account: CustomerAccount,
    company: Company,
    conversation_id: str,
) -> CustomerConversation:
    conversation = get_conversation_for_account(db, account, conversation_id)
    if (
        conversation is None
        or conversation.assistant_type != ASSISTANT_COMPANY_SUPPORT
        or conversation.company_id != company.id
    ):
        # Never disclose whether a conversation exists for another customer or
        # company.
        raise ConversationError(404, "Conversation not found.")
    return conversation


def require_general_conversation(
    db: Session,
    account: CustomerAccount,
    conversation_id: str,
) -> CustomerConversation:
    conversation = get_conversation_for_account(db, account, conversation_id)
    if (
        conversation is None
        or conversation.assistant_type != ASSISTANT_GENERAL
        or conversation.company_id is not None
    ):
        raise ConversationError(404, "Conversation not found.")
    return conversation


def latest_company_conversation(
    db: Session,
    account: CustomerAccount,
    company: Company,
) -> Optional[CustomerConversation]:
    return (
        db.query(CustomerConversation)
        .filter(
            CustomerConversation.customer_account_id == account.id,
            CustomerConversation.company_id == company.id,
            CustomerConversation.assistant_type == ASSISTANT_COMPANY_SUPPORT,
            CustomerConversation.status == ACTIVE_STATUS,
        )
        .order_by(
            func.coalesce(
                CustomerConversation.last_message_at,
                CustomerConversation.updated_at,
                CustomerConversation.created_at,
            ).desc(),
            CustomerConversation.created_at.desc(),
        )
        .first()
    )


def _conversation_filters(
    account: CustomerAccount,
    *,
    assistant_type: Optional[str] = None,
    company_id: Optional[int] = None,
    search: Optional[str] = None,
) -> list:
    filters = [
        CustomerConversation.customer_account_id == account.id,
        CustomerConversation.status == ACTIVE_STATUS,
    ]
    if assistant_type:
        filters.append(CustomerConversation.assistant_type == assistant_type)
    if company_id is not None:
        filters.append(CustomerConversation.company_id == company_id)
    term = (search or "").strip()
    if term:
        escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        filters.append(CustomerConversation.title.ilike(f"%{escaped}%", escape="\\"))
    return filters


def list_conversations(
    db: Session,
    account: CustomerAccount,
    *,
    assistant_type: Optional[str] = None,
    company_id: Optional[int] = None,
    search: Optional[str] = None,
    limit: int = 30,
    offset: int = 0,
) -> Tuple[List[Dict[str, Any]], int, bool]:
    limit = max(1, min(int(limit or 30), 100))
    offset = max(0, int(offset or 0))
    filters = _conversation_filters(
        account,
        assistant_type=assistant_type,
        company_id=company_id,
        search=search,
    )
    total = (
        db.query(func.count(CustomerConversation.id))
        .filter(*filters)
        .scalar()
        or 0
    )
    rows = (
        db.query(CustomerConversation, Company.name)
        .outerjoin(Company, Company.id == CustomerConversation.company_id)
        .filter(*filters)
        .order_by(
            func.coalesce(
                CustomerConversation.last_message_at,
                CustomerConversation.updated_at,
                CustomerConversation.created_at,
            ).desc(),
            CustomerConversation.created_at.desc(),
            CustomerConversation.id.desc(),
        )
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    has_more = len(rows) > limit
    items = [
        serialize_conversation(conversation, company_name)
        for conversation, company_name in rows[:limit]
    ]
    return items, int(total), has_more


def serialize_conversation(
    conversation: CustomerConversation,
    company_name: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "id": conversation.id,
        "title": conversation.title or DEFAULT_CONVERSATION_TITLE,
        "assistant_type": conversation.assistant_type or ASSISTANT_COMPANY_SUPPORT,
        "company_id": conversation.company_id,
        "company_name": company_name,
        "status": conversation.status or ACTIVE_STATUS,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
        "last_message_at": conversation.last_message_at,
    }


def serialize_message(message: CustomerConversationMessage) -> Dict[str, Any]:
    return {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "created_at": message.created_at,
        "intent": message.intent,
        "order_ref": message.order_ref,
    }


def conversation_messages_page(
    db: Session,
    conversation: CustomerConversation,
    *,
    limit: int = 30,
    before_id: Optional[int] = None,
) -> Dict[str, Any]:
    limit = max(1, min(int(limit or 30), 100))
    query = db.query(CustomerConversationMessage).filter(
        CustomerConversationMessage.conversation_id == conversation.id
    )
    if before_id is not None:
        query = query.filter(CustomerConversationMessage.id < before_id)
    rows = (
        query.order_by(CustomerConversationMessage.id.desc())
        .limit(limit + 1)
        .all()
    )
    has_more = len(rows) > limit
    page = list(reversed(rows[:limit]))
    total = (
        db.query(func.count(CustomerConversationMessage.id))
        .filter(CustomerConversationMessage.conversation_id == conversation.id)
        .scalar()
        or 0
    )
    return {
        "messages": [serialize_message(row) for row in page],
        "has_more": has_more,
        "next_before_id": page[0].id if has_more and page else None,
        "total_messages": int(total),
    }


def all_messages_ascending(
    db: Session,
    conversation: CustomerConversation,
) -> List[CustomerConversationMessage]:
    return (
        db.query(CustomerConversationMessage)
        .filter(CustomerConversationMessage.conversation_id == conversation.id)
        .order_by(CustomerConversationMessage.id.asc())
        .all()
    )


def recent_messages_for_context(
    db: Session,
    conversation: CustomerConversation,
    *,
    limit: int = 10,
) -> List[CustomerConversationMessage]:
    rows = (
        db.query(CustomerConversationMessage)
        .filter(CustomerConversationMessage.conversation_id == conversation.id)
        .order_by(CustomerConversationMessage.id.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(rows))


def _refresh_summary(db: Session, conversation: CustomerConversation) -> None:
    total = (
        db.query(func.count(CustomerConversationMessage.id))
        .filter(CustomerConversationMessage.conversation_id == conversation.id)
        .scalar()
        or 0
    )
    if total <= SUMMARY_TRIGGER_MESSAGES:
        return
    rows = all_messages_ascending(db, conversation)
    older = rows[:-SUMMARY_RECENT_MESSAGES]
    lines: List[str] = []
    for row in older[-40:]:
        text = redact_sensitive_text(" ".join((row.content or "").split()))
        if not text:
            continue
        speaker = "User" if row.role == "user" else "Assistant"
        lines.append(f"{speaker}: {text[:220]}")
    summary = "\n".join(lines)[-SUMMARY_MAX_CHARS:]
    if summary and conversation.summary != summary:
        conversation.summary = summary


def record_message(
    db: Session,
    conversation: CustomerConversation,
    *,
    role: str,
    content: str,
    intent: Optional[str] = None,
    order_ref: Optional[str] = None,
    commit: bool = False,
    generate_title: bool = True,
) -> Optional[CustomerConversationMessage]:
    """Persists one message and updates conversation metadata atomically."""
    if role not in ("user", "assistant"):
        raise ValueError("Unsupported message role.")
    text = (content or "").strip()
    if not text:
        return None
    text = text[:MAX_MESSAGE_CHARS]
    if (
        role == "user"
        and generate_title
        and _title_is_untouched(conversation.title)
    ):
        prior_user_messages = (
            db.query(func.count(CustomerConversationMessage.id))
            .filter(
                CustomerConversationMessage.conversation_id == conversation.id,
                CustomerConversationMessage.role == "user",
            )
            .scalar()
            or 0
        )
        if prior_user_messages == 0:
            conversation.title = generate_conversation_title(text)
    now = utc_now()
    message = CustomerConversationMessage(
        conversation_id=conversation.id,
        company_id=conversation.company_id,
        role=role,
        content=text,
        intent=intent,
        order_ref=(order_ref or None),
        created_at=now,
    )
    db.add(message)
    conversation.updated_at = now
    conversation.last_message_at = now
    db.flush()
    _refresh_summary(db, conversation)
    if commit:
        db.commit()
    return message


def rename_conversation(
    db: Session,
    conversation: CustomerConversation,
    title: str,
) -> CustomerConversation:
    conversation.title = title
    conversation.updated_at = utc_now()
    db.commit()
    db.refresh(conversation)
    return conversation


def delete_conversation(
    db: Session,
    account: CustomerAccount,
    conversation_id: str,
) -> CustomerConversation:
    conversation = get_conversation_for_account(db, account, conversation_id)
    if conversation is None:
        raise ConversationError(404, "Conversation not found.")
    # Deleting chat history must never delete orders, quotes or accounts. The
    # FK is ON DELETE SET NULL, and we clear it explicitly for SQLite parity.
    db.query(CustomerOrder).filter(
        CustomerOrder.conversation_id == conversation.id,
        CustomerOrder.customer_account_id == account.id,
    ).update({CustomerOrder.conversation_id: None}, synchronize_session=False)
    db.query(CustomerConversationMessage).filter(
        CustomerConversationMessage.conversation_id == conversation.id
    ).delete(synchronize_session=False)
    db.delete(conversation)
    db.commit()
    return conversation


def general_history_for_llm(
    db: Session,
    conversation: CustomerConversation,
    *,
    limit: int = 10,
) -> List[Dict[str, str]]:
    rows = recent_messages_for_context(db, conversation, limit=limit)
    history: List[Dict[str, str]] = []
    for row in rows:
        if row.role not in ("user", "assistant"):
            continue
        content = redact_sensitive_text((row.content or "").strip())[:1500]
        if content:
            history.append({"role": row.role, "content": content})
    return history
