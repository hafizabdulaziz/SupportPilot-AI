"""Customer order and quotation workflow.

Orders are created only from persisted company catalogue rows, always start as
a ``draft`` and move forward only after an explicit customer confirmation. All
prices are recomputed on the server from the selected package; browser-supplied
prices are never accepted. Every query is scoped to the authenticated customer
account (and company for staff operations).

No payment gateway exists. Payment states are honest manual/offline states;
nothing in this module ever claims that a card was charged or a payment
succeeded.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.discovery.service import format_price
from app.models import (
    Company,
    CompanyPackage,
    CompanyService,
    CustomerAccount,
    CustomerCompanyRelationship,
    CustomerOrder,
    CustomerOrderEvent,
    CustomerOrderItem,
)
from app.customers.catalogue import json_list

logger = logging.getLogger(__name__)

ORDER_STATUSES = (
    "draft",
    "quotation_requested",
    "quotation_sent",
    "pending_payment",
    "in_progress",
    "completed",
    "cancelled",
)

# Staff status changes that do not go through the dedicated quotation endpoint.
_STAFF_TRANSITIONS: Dict[str, set[str]] = {
    "pending_payment": {"in_progress", "cancelled"},
    "in_progress": {"completed", "cancelled"},
    "quotation_requested": {"cancelled"},
    "quotation_sent": {"cancelled"},
    "draft": {"cancelled"},
}
_CUSTOMER_CANCELLABLE = {
    "draft",
    "quotation_requested",
    "quotation_sent",
    "pending_payment",
}
_TERMINAL_STATUSES = {"completed", "cancelled"}

_MAX_REQUIREMENTS_CHARS = 6000
_MAX_REQUIREMENT_ITEMS = 25
_MAX_REQUIREMENT_KEY_CHARS = 60
_MAX_REQUIREMENT_VALUE_CHARS = 1500


class OrderError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _dump_list(values: List[str]) -> str:
    return json.dumps([str(v) for v in values], ensure_ascii=False)


def sanitize_requirements(raw: Any) -> Dict[str, Any]:
    """Bounds and validates customer-supplied requirement answers."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise OrderError("Requirements must be an object of answers.", 400)
    if len(raw) > _MAX_REQUIREMENT_ITEMS:
        raise OrderError("Too many requirement fields.", 400)
    clean: Dict[str, Any] = {}
    for key, value in raw.items():
        if not isinstance(key, str):
            raise OrderError("Invalid requirement field.", 400)
        clean_key = key.strip()[:_MAX_REQUIREMENT_KEY_CHARS]
        if not clean_key:
            continue
        if isinstance(value, str):
            clean_value: Any = value.strip()[:_MAX_REQUIREMENT_VALUE_CHARS]
        elif isinstance(value, (int, float, bool)):
            clean_value = value
        elif isinstance(value, list):
            items = []
            for item in value[:_MAX_REQUIREMENT_ITEMS]:
                if isinstance(item, (str, int, float, bool)):
                    items.append(str(item).strip()[:300])
            clean_value = [item for item in items if item]
        else:
            raise OrderError("Requirement answers must be text or lists.", 400)
        clean[clean_key] = clean_value
    encoded = json.dumps(clean, ensure_ascii=False)
    if len(encoded) > _MAX_REQUIREMENTS_CHARS:
        raise OrderError("Requirements are too long. Please shorten your answers.", 400)
    return clean


def payment_status_for(status: str) -> str:
    if status == "pending_payment":
        return "manual_payment_pending"
    if status in {"in_progress", "completed"}:
        return "manual_or_offline"
    return "not_applicable"


def generate_order_ref(db, company: Company) -> str:
    from app.customers.relationships import company_prefix

    prefix = company_prefix(company)
    for _ in range(25):
        candidate = f"{prefix}-ORD-{secrets.randbelow(900000) + 100000}"
        exists = (
            db.query(CustomerOrder.id)
            .filter(CustomerOrder.order_ref == candidate)
            .first()
        )
        if exists is None:
            return candidate
    raise OrderError("Could not allocate an order reference. Please try again.", 503)


def _add_event(
    db,
    order: CustomerOrder,
    *,
    actor_type: str,
    actor_id: Optional[int],
    event_type: str,
    from_status: Optional[str] = None,
    to_status: Optional[str] = None,
    note: Optional[str] = None,
) -> CustomerOrderEvent:
    event = CustomerOrderEvent(
        order_id=order.id,
        company_id=order.company_id,
        actor_type=actor_type,
        actor_id=actor_id,
        event_type=event_type,
        from_status=from_status,
        to_status=to_status,
        note=note,
    )
    db.add(event)
    return event


def _get_active_service(db, company_id: int, service_id: int) -> Optional[CompanyService]:
    return (
        db.query(CompanyService)
        .filter(
            CompanyService.id == service_id,
            CompanyService.company_id == company_id,
            CompanyService.is_active.is_(True),
        )
        .first()
    )


def create_order(
    db,
    *,
    account: CustomerAccount,
    company: Company,
    relationship: Optional[CustomerCompanyRelationship],
    package_id: Optional[int] = None,
    service_id: Optional[int] = None,
    requirements: Optional[dict] = None,
    customer_notes: Optional[str] = None,
    request_quotation: bool = False,
    conversation_id: Optional[str] = None,
) -> CustomerOrder:
    clean_requirements = sanitize_requirements(requirements)
    package: Optional[CompanyPackage] = None
    service: Optional[CompanyService] = None

    if package_id is not None:
        package = (
            db.query(CompanyPackage)
            .filter(
                CompanyPackage.id == package_id,
                CompanyPackage.company_id == company.id,
                CompanyPackage.is_active.is_(True),
            )
            .first()
        )
        if package is None:
            raise OrderError("The selected package is not available for this company.", 404)
        service = _get_active_service(db, company.id, package.service_id)
        if service is None:
            raise OrderError("The selected package is not available for this company.", 404)
    elif service_id is not None:
        service = _get_active_service(db, company.id, service_id)
        if service is None:
            raise OrderError("The selected service is not available for this company.", 404)
    else:
        raise OrderError("Select a company service or package first.", 400)

    if package is not None:
        if package.is_quote_based:
            if package.price_cents is not None:
                raise OrderError(
                    "The selected package does not have a valid fixed price.", 400
                )
        elif package.price_cents is None or int(package.price_cents) <= 0:
            # Never turn an accidental zero/negative paid package into a quote.
            raise OrderError(
                "The selected package does not have a valid fixed price.", 400
            )
        quote_based = bool(request_quotation or package.is_quote_based)
        unit_price = 0 if quote_based else int(package.price_cents)
        currency = package.currency or "USD"
        service_name = service.name
        package_name: Optional[str] = package.name
        duration = package.duration or service.duration
        features = json_list(package.features) or json_list(service.features)
        deliverables = json_list(package.deliverables) or json_list(service.deliverables)
        package_code = package.code
    else:
        # Services without a package are always quote-based because they have
        # no fixed server-side price.
        quote_based = True
        unit_price = 0
        currency = "USD"
        service_name = service.name
        package_name = None
        duration = service.duration
        features = json_list(service.features)
        deliverables = json_list(service.deliverables)
        package_code = service.code

    quantity = 1
    line_total = unit_price * quantity
    order = CustomerOrder(
        order_ref=generate_order_ref(db, company),
        customer_account_id=account.id,
        company_id=company.id,
        relationship_id=relationship.id if relationship is not None else None,
        conversation_id=conversation_id,
        status="draft",
        currency=currency,
        subtotal_cents=line_total,
        total_cents=line_total,
        requirements_json=json.dumps(clean_requirements, ensure_ascii=False),
        customer_notes=(customer_notes or "").strip()[:4000] or None,
    )
    db.add(order)
    db.flush()
    db.add(
        CustomerOrderItem(
            order_id=order.id,
            company_id=company.id,
            service_id=service.id if service is not None else None,
            package_id=package.id if package is not None else None,
            service_name=service_name,
            package_name=package_name,
            quantity=quantity,
            unit_price_cents=unit_price,
            line_total_cents=line_total,
            currency=currency,
            duration=duration,
            features_json=_dump_list(features),
            deliverables_json=_dump_list(deliverables),
            is_quote_based=quote_based,
        )
    )
    _add_event(
        db,
        order,
        actor_type="customer",
        actor_id=account.id,
        event_type="draft_created",
        to_status="draft",
        note=(
            "Draft prepared from the customer request "
            f"({package_code}). Nothing has been ordered or charged yet; "
            "explicit customer confirmation is required."
        ),
    )
    db.commit()
    db.refresh(order)
    logger.info(
        "customer.order.draft_created company_id=%s customer_account_id=%s order_ref=%s quote=%s",
        company.id,
        account.id,
        order.order_ref,
        quote_based,
    )
    return order


def get_customer_order(
    db, account: CustomerAccount, order_id: int, *, company_id: Optional[int] = None
) -> Optional[CustomerOrder]:
    query = db.query(CustomerOrder).filter(
        CustomerOrder.id == order_id,
        CustomerOrder.customer_account_id == account.id,
    )
    if company_id is not None:
        query = query.filter(CustomerOrder.company_id == company_id)
    return query.first()


def get_customer_order_by_ref(
    db, account: CustomerAccount, company_id: int, order_ref: str
) -> Optional[CustomerOrder]:
    ref = (order_ref or "").strip().upper()
    if not ref:
        return None
    return (
        db.query(CustomerOrder)
        .filter(
            CustomerOrder.customer_account_id == account.id,
            CustomerOrder.company_id == company_id,
            CustomerOrder.order_ref == ref,
        )
        .first()
    )


def list_customer_orders(
    db, account: CustomerAccount, *, company_id: Optional[int] = None
) -> List[CustomerOrder]:
    query = db.query(CustomerOrder).filter(
        CustomerOrder.customer_account_id == account.id
    )
    if company_id is not None:
        query = query.filter(CustomerOrder.company_id == company_id)
    return query.order_by(CustomerOrder.created_at.desc(), CustomerOrder.id.desc()).all()


def latest_draft_order(
    db, account: CustomerAccount, company_id: int
) -> Optional[CustomerOrder]:
    return (
        db.query(CustomerOrder)
        .filter(
            CustomerOrder.customer_account_id == account.id,
            CustomerOrder.company_id == company_id,
            CustomerOrder.status == "draft",
        )
        .order_by(CustomerOrder.id.desc())
        .first()
    )


def confirm_customer_order(
    db, account: CustomerAccount, order: CustomerOrder
) -> CustomerOrder:
    if order.customer_account_id != account.id:
        raise OrderError("Order not found.", 404)
    if order.status != "draft":
        raise OrderError("Only draft orders can be confirmed.", 409)
    items = order_items(db, order)
    quote_based = any(bool(item.is_quote_based) for item in items)
    now = _utcnow()
    previous = order.status
    if quote_based:
        order.status = "quotation_requested"
        note = (
            "Customer explicitly confirmed the request. A quotation will be "
            "prepared manually by the company. No payment has been taken."
        )
    else:
        order.status = "pending_payment"
        note = (
            "Customer explicitly confirmed the order. Payment is manual/offline; "
            "no online payment has been taken or confirmed."
        )
    order.submitted_at = now
    order.confirmed_at = now
    _add_event(
        db,
        order,
        actor_type="customer",
        actor_id=account.id,
        event_type="confirmed",
        from_status=previous,
        to_status=order.status,
        note=note,
    )
    db.commit()
    db.refresh(order)
    logger.info(
        "customer.order.confirmed order_ref=%s status=%s", order.order_ref, order.status
    )
    return order


def update_order_requirements(
    db,
    account: CustomerAccount,
    order: CustomerOrder,
    *,
    requirements: dict,
    customer_notes: Optional[str] = None,
) -> CustomerOrder:
    if order.customer_account_id != account.id:
        raise OrderError("Order not found.", 404)
    if order.status not in {"draft", "quotation_requested"}:
        raise OrderError(
            "Requirements can only be changed while the order is a draft or awaiting a quotation.",
            409,
        )
    clean = sanitize_requirements(requirements)
    order.requirements_json = json.dumps(clean, ensure_ascii=False)
    if customer_notes is not None:
        order.customer_notes = customer_notes.strip()[:4000] or None
    _add_event(
        db,
        order,
        actor_type="customer",
        actor_id=account.id,
        event_type="requirements_updated",
        from_status=order.status,
        to_status=order.status,
        note="Customer updated the requirement details.",
    )
    db.commit()
    db.refresh(order)
    return order


def cancel_customer_order(
    db, account: CustomerAccount, order: CustomerOrder, reason: Optional[str] = None
) -> CustomerOrder:
    if order.customer_account_id != account.id:
        raise OrderError("Order not found.", 404)
    if order.status in _TERMINAL_STATUSES:
        raise OrderError("This order is already closed.", 409)
    if order.status not in _CUSTOMER_CANCELLABLE:
        raise OrderError(
            "This order is already in progress. Please contact the company to cancel it.",
            409,
        )
    previous = order.status
    order.status = "cancelled"
    order.cancelled_at = _utcnow()
    note = "Customer cancelled the order."
    if reason and reason.strip():
        note = f"{note} Reason: {reason.strip()[:500]}"
    _add_event(
        db,
        order,
        actor_type="customer",
        actor_id=account.id,
        event_type="cancelled",
        from_status=previous,
        to_status="cancelled",
        note=note,
    )
    db.commit()
    db.refresh(order)
    return order


def accept_quotation(
    db, account: CustomerAccount, order: CustomerOrder
) -> CustomerOrder:
    if order.customer_account_id != account.id:
        raise OrderError("Order not found.", 404)
    if order.status != "quotation_sent":
        raise OrderError("There is no sent quotation to accept for this order.", 409)
    previous = order.status
    order.status = "pending_payment"
    order.confirmed_at = order.confirmed_at or _utcnow()
    _add_event(
        db,
        order,
        actor_type="customer",
        actor_id=account.id,
        event_type="quotation_accepted",
        from_status=previous,
        to_status="pending_payment",
        note=(
            "Customer accepted the manual quotation. Payment remains manual/offline; "
            "no online payment has been taken."
        ),
    )
    db.commit()
    db.refresh(order)
    return order


# ---------------------------------------------------------------------------
# Staff operations (always scoped by the staff member's company id)
# ---------------------------------------------------------------------------


def list_company_orders(
    db,
    company_id: int,
    *,
    status_filter: Optional[str] = None,
    customer_account_id: Optional[int] = None,
) -> List[CustomerOrder]:
    query = db.query(CustomerOrder).filter(CustomerOrder.company_id == company_id)
    if status_filter:
        query = query.filter(CustomerOrder.status == status_filter)
    if customer_account_id is not None:
        query = query.filter(CustomerOrder.customer_account_id == customer_account_id)
    return query.order_by(CustomerOrder.created_at.desc(), CustomerOrder.id.desc()).all()


def get_company_order(db, company_id: int, order_id: int) -> Optional[CustomerOrder]:
    return (
        db.query(CustomerOrder)
        .filter(
            CustomerOrder.id == order_id,
            CustomerOrder.company_id == company_id,
        )
        .first()
    )


def staff_update_status(
    db,
    *,
    company_id: int,
    staff_user_id: int,
    order: CustomerOrder,
    new_status: str,
    note: Optional[str] = None,
) -> CustomerOrder:
    if order.company_id != company_id:
        raise OrderError("Order not found.", 404)
    target = (new_status or "").strip().lower()
    if target not in ORDER_STATUSES:
        raise OrderError("Unknown order status.", 400)
    if target in {"draft", "quotation_requested", "quotation_sent", "pending_payment"}:
        raise OrderError(
            "Use the quotation workflow or customer confirmation for this status.",
            409,
        )
    allowed = _STAFF_TRANSITIONS.get(order.status, set())
    if target not in allowed:
        raise OrderError(
            f"Cannot change an order from {order.status} to {target}.", 409
        )
    previous = order.status
    order.status = target
    now = _utcnow()
    if target == "completed":
        order.completed_at = now
    if target == "cancelled":
        order.cancelled_at = now
    event_note = (note or "").strip()[:2000] or None
    if target == "cancelled" and not event_note:
        event_note = "Order cancelled by the company."
    if target == "in_progress" and not event_note:
        event_note = "Company moved the order into progress."
    if target == "completed" and not event_note:
        event_note = "Company marked the order completed."
    _add_event(
        db,
        order,
        actor_type="staff",
        actor_id=staff_user_id,
        event_type="status_changed",
        from_status=previous,
        to_status=target,
        note=event_note,
    )
    db.commit()
    db.refresh(order)
    return order


def send_quotation(
    db,
    *,
    company_id: int,
    staff_user_id: int,
    order: CustomerOrder,
    amount_cents: int,
    notes: Optional[str] = None,
    send: bool = True,
) -> CustomerOrder:
    if order.company_id != company_id:
        raise OrderError("Order not found.", 404)
    if order.status not in {"quotation_requested", "quotation_sent"}:
        raise OrderError(
            "A quotation can only be prepared for orders awaiting a quotation.", 409
        )
    try:
        amount = int(amount_cents)
    except (TypeError, ValueError) as exc:
        raise OrderError("Enter a valid quotation amount.", 400) from exc
    if amount < 0 or amount > 100_000_000:
        raise OrderError("Enter a valid quotation amount.", 400)
    # Both quote-based and custom orders can receive a final manual quotation.
    previous = order.status
    order.quotation_amount_cents = amount
    order.quotation_notes = (notes or "").strip()[:4000] or None
    order.quotation_ref = f"{order.order_ref.replace('-ORD-', '-QUO-')}"
    if send:
        order.status = "quotation_sent"
        order.quotation_sent_at = _utcnow()
        _add_event(
            db,
            order,
            actor_type="staff",
            actor_id=staff_user_id,
            event_type="quotation_sent",
            from_status=previous,
            to_status="quotation_sent",
            note=(
                f"Manual quotation {order.quotation_ref} sent to the customer. "
                "No payment has been taken or requested online."
            ),
        )
    else:
        _add_event(
            db,
            order,
            actor_type="staff",
            actor_id=staff_user_id,
            event_type="quotation_prepared",
            from_status=previous,
            to_status=order.status,
            note=f"Draft quotation {order.quotation_ref} prepared by staff.",
        )
    db.commit()
    db.refresh(order)
    return order


def staff_update_internal_notes(
    db,
    *,
    company_id: int,
    order: CustomerOrder,
    internal_notes: str,
) -> CustomerOrder:
    if order.company_id != company_id:
        raise OrderError("Order not found.", 404)
    order.internal_notes = (internal_notes or "").strip()[:4000] or None
    db.commit()
    db.refresh(order)
    return order


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def order_items(db, order: CustomerOrder) -> List[CustomerOrderItem]:
    return (
        db.query(CustomerOrderItem)
        .filter(
            CustomerOrderItem.order_id == order.id,
            CustomerOrderItem.company_id == order.company_id,
        )
        .order_by(CustomerOrderItem.id.asc())
        .all()
    )


def order_events(db, order: CustomerOrder) -> List[CustomerOrderEvent]:
    return (
        db.query(CustomerOrderEvent)
        .filter(
            CustomerOrderEvent.order_id == order.id,
            CustomerOrderEvent.company_id == order.company_id,
        )
        .order_by(CustomerOrderEvent.id.asc())
        .all()
    )


def _requirements_dict(order: CustomerOrder) -> dict:
    if not order.requirements_json:
        return {}
    try:
        value = json.loads(order.requirements_json)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def serialize_order(
    db, order: CustomerOrder, *, include_events: bool = True
) -> dict:
    company = db.query(Company).filter(Company.id == order.company_id).first()
    customer = (
        db.query(CustomerAccount)
        .filter(CustomerAccount.id == order.customer_account_id)
        .first()
    )
    items = order_items(db, order)
    data: Dict[str, Any] = {
        "id": order.id,
        "order_ref": order.order_ref,
        "company_id": order.company_id,
        "company_name": company.name if company else "",
        # Staff need to know who requested the order. Customer-facing response
        # models do not include these fields.
        "customer_email": customer.email if customer else "",
        "customer_name": customer.full_name if customer else "",
        "status": order.status,
        "currency": order.currency,
        "subtotal_cents": order.subtotal_cents,
        "total_cents": order.total_cents,
        "requirements": _requirements_dict(order),
        "customer_notes": order.customer_notes,
        "quotation_ref": order.quotation_ref,
        "quotation_amount_cents": order.quotation_amount_cents,
        "quotation_notes": order.quotation_notes,
        "quotation_sent_at": order.quotation_sent_at,
        "payment_status": payment_status_for(order.status),
        "submitted_at": order.submitted_at,
        "confirmed_at": order.confirmed_at,
        "cancelled_at": order.cancelled_at,
        "completed_at": order.completed_at,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
        "items": [
            {
                "id": item.id,
                "service_id": item.service_id,
                "package_id": item.package_id,
                "service_name": item.service_name,
                "package_name": item.package_name,
                "quantity": item.quantity,
                "unit_price_cents": item.unit_price_cents,
                "line_total_cents": item.line_total_cents,
                "currency": item.currency,
                "duration": item.duration,
                "features": json_list(item.features_json),
                "deliverables": json_list(item.deliverables_json),
                "is_quote_based": bool(item.is_quote_based),
            }
            for item in items
        ],
        "events": [],
    }
    if include_events:
        data["events"] = [
            {
                "id": event.id,
                "actor_type": event.actor_type,
                "event_type": event.event_type,
                "from_status": event.from_status,
                "to_status": event.to_status,
                "note": event.note,
                "created_at": event.created_at,
            }
            for event in order_events(db, order)
        ]
    return data


def serialize_order_summary(db, order: CustomerOrder) -> dict:
    full = serialize_order(db, order, include_events=False)
    first = full["items"][0] if full["items"] else None
    if first is None:
        summary = "Order request"
    elif first["package_name"]:
        summary = f"{first['package_name']} ({first['service_name']})"
    else:
        summary = first["service_name"]
    return {
        "id": full["id"],
        "order_ref": full["order_ref"],
        "company_id": full["company_id"],
        "company_name": full["company_name"],
        "status": full["status"],
        "currency": full["currency"],
        "total_cents": full["total_cents"],
        "quotation_amount_cents": full["quotation_amount_cents"],
        "payment_status": full["payment_status"],
        "item_summary": summary,
        "created_at": full["created_at"],
        "updated_at": full["updated_at"],
    }


# ---------------------------------------------------------------------------
# Lightweight, deterministic intent and catalogue matching for chat
# ---------------------------------------------------------------------------

_ORDER_VERB = r"(?:order|buy|purchase|book|start|subscribe(?:\s+to)?|hire|sign\s+up\s+for|get\s+started\s+with)"
_EXPLICIT_CREATE_RE = re.compile(
    rf"\b(?:i(?:'d| would)?\s+like\s+to|i\s+want\s+to|i\s+need\s+to|i\s+wish\s+to|please|can\s+i|could\s+i|let'?s|help\s+me(?:\s+to)?|we\s+want\s+to|we(?:'d| would)?\s+like\s+to)\s+{_ORDER_VERB}\b",
    re.IGNORECASE,
)
_BARE_CREATE_RE = re.compile(rf"^\s*(?:please\s+)?{_ORDER_VERB}\b", re.IGNORECASE)
_STATUS_QUERY_RE = re.compile(
    r"\b(?:where(?:'s|\s+is)?\s+(?:my|the)\s+order|order\s+status|status\s+of\s+(?:my|the)?\s*order|"
    r"track\s+(?:my|the)?\s*order|cancel\s+(?:my|the)\s+order|refund\s+(?:my|the)\s+order|"
    r"what\s+happened\s+to\s+(?:my|the)\s+order)\b",
    re.IGNORECASE,
)
_BARE_STATUS_WORD_RE = re.compile(
    r"\b(?:status|track|tracking|where|cancel|refund|change|modify|update|problem|issue|complain|missing|late|delay|delivered)\b",
    re.IGNORECASE,
)
_QUOTE_RE = re.compile(
    r"(?:\b(?:request|get|need|want|ask\s+for|send\s+me)\b.{0,40}\b(?:quote|quotation|estimate|proposal)\b)"
    r"|(?:\bi(?:'d| would)\s+like\s+(?:a\s+)?(?:quote|quotation|estimate)\b)"
    r"|(?:\b(?:quote|quotation)\s+(?:for|on)\b)",
    re.IGNORECASE,
)
_CONFIRM_RE = re.compile(
    r"^\s*(?:yes[,\s]+)?(?:i\s+)?confirm(?:\s+(?:order|my\s+order))?(?:\s+([A-Za-z]{3}-ORD-\d{4,10}))?\s*[.!]?\s*$",
    re.IGNORECASE,
)
_CONFIRM_REF_RE = re.compile(r"\b([A-Za-z]{3}-ORD-\d{4,10})\b")

_MATCH_STOPWORDS = frozenset(
    {
        "the", "and", "for", "with", "you", "your", "our", "can", "could",
        "would", "need", "want", "please", "help", "have", "has", "that",
        "this", "from", "company", "service", "services", "price", "prices",
        "about", "which", "what", "who", "how", "are", "any", "some", "good",
        "best", "affordable", "package", "packages", "plan", "plans", "order",
        "buy", "purchase", "book", "start", "get", "request", "quote",
        "quotation", "estimate", "proposal", "like", "want", "need", "interested",
        "looking", "give", "send", "me", "my", "our", "i'd", "would", "could",
        "just", "also", "new", "one", "pro", "plus", "basic", "premium",
        "starter", "standard", "complete", "custom", "support", "company's",
    }
)


def detect_order_intent(message: str) -> Optional[str]:
    """Returns ``"quote_request"``, ``"create_order"`` or ``None``.

    Chat messages are only treated as order-creation intent when they contain
    an explicit ordering verb. Status, tracking, refund and cancellation
    questions never match.
    """
    text = (message or "").strip()
    if not text:
        return None
    if _STATUS_QUERY_RE.search(text):
        return None
    if _QUOTE_RE.search(text) and not re.search(r"\b(?:how much|what does|cost of|price of)\b", text, re.IGNORECASE):
        return "quote_request"
    if _EXPLICIT_CREATE_RE.search(text):
        return "create_order"
    if _BARE_CREATE_RE.search(text) and not _BARE_STATUS_WORD_RE.search(text):
        return "create_order"
    return None


def detect_confirmation(message: str) -> Tuple[bool, Optional[str]]:
    """Returns ``(is_confirmation, order_ref_or_None)`` for explicit chat
    confirmations such as ``confirm``, ``yes confirm`` or ``confirm WEB-ORD-123456``."""
    text = (message or "").strip()
    if not text:
        return False, None
    match = _CONFIRM_RE.match(text)
    if not match:
        return False, None
    return True, match.group(1).upper() if match.group(1) else None


def _name_tokens(text: str) -> List[str]:
    words = re.split(r"[^a-z0-9]+", (text or "").lower())
    result: List[str] = []
    for word in words:
        if len(word) < 3 or word in _MATCH_STOPWORDS or word in result:
            continue
        result.append(word)
    return result


def _score_candidate(
    message_lower: str, message_tokens: List[str], *, name: str, code: str
) -> int:
    normalized_name = name.lower()
    normalized_code = code.lower()
    if normalized_name in message_lower:
        return 12 + normalized_name.count(" ")
    if normalized_code and (normalized_code in message_lower or normalized_code.replace("-", " ") in message_lower):
        return 10
    name_tokens = _name_tokens(normalized_name)
    if not name_tokens:
        return 0
    overlap = [token for token in name_tokens if token in message_tokens or token in message_lower]
    if not overlap:
        return 0
    score = len(overlap) * 2
    if len(overlap) == len(name_tokens):
        score += 2
    return score


def match_order_target(
    db, company: Company, message: str
) -> Tuple[Optional[str], Optional[Any], List[Tuple[str, str]]]:
    """Matches the message against this company's active catalogue only.

    Returns ``(kind, row, suggestions)``. ``kind`` is ``"package"`` or
    ``"service"`` when there is a single clear best match, otherwise ``None``
    with human-readable suggestions.
    """
    packages = (
        db.query(CompanyPackage)
        .filter(
            CompanyPackage.company_id == company.id,
            CompanyPackage.is_active.is_(True),
        )
        .order_by(CompanyPackage.sort_order.asc(), CompanyPackage.price_cents.asc())
        .all()
    )
    services = (
        db.query(CompanyService)
        .filter(
            CompanyService.company_id == company.id,
            CompanyService.is_active.is_(True),
        )
        .order_by(CompanyService.sort_order.asc())
        .all()
    )
    service_by_id = {service.id: service for service in services}
    message_lower = (message or "").lower()
    message_tokens = _name_tokens(message_lower)

    scored: List[Tuple[int, str, Any, str, str]] = []
    for package in packages:
        service = service_by_id.get(package.service_id)
        if service is None:
            continue
        label = f"{package.name} ({service.name})"
        score = _score_candidate(
            message_lower,
            message_tokens,
            name=package.name,
            code=package.code,
        )
        if score:
            scored.append((score, "package", package, label, service.name))
    if not scored:
        for service in services:
            label = service.name
            score = _score_candidate(
                message_lower,
                message_tokens,
                name=service.name,
                code=service.code,
            )
            if score:
                scored.append((score, "service", service, label, ""))
    if not scored:
        return None, None, []
    scored.sort(key=lambda item: (-item[0], item[3]))
    top_score = scored[0][0]
    top = scored[0]
    second_score = scored[1][0] if len(scored) > 1 else 0
    # Exact/high-confidence name match wins outright; token-only matches need
    # a clear lead to avoid preparing the wrong package.
    if top_score >= 10 or (top_score >= 4 and top_score > second_score) or (
        top_score >= 2 and second_score == 0
    ):
        return top[1], top[2], []
    suggestions = [item[3] for item in scored[:5]]
    return None, None, suggestions


def package_suggestions(db, company: Company, *, limit: int = 8) -> List[str]:
    packages = (
        db.query(CompanyPackage)
        .filter(
            CompanyPackage.company_id == company.id,
            CompanyPackage.is_active.is_(True),
        )
        .order_by(CompanyPackage.sort_order.asc(), CompanyPackage.price_cents.asc())
        .all()
    )
    service_names = {
        service.id: service.name
        for service in db.query(CompanyService)
        .filter(CompanyService.company_id == company.id)
        .all()
    }
    suggestions = []
    for package in packages:
        if package.is_quote_based:
            if package.price_cents is not None:
                continue
            price = "custom quotation"
        else:
            if package.price_cents is None or int(package.price_cents) <= 0:
                continue
            price = format_price(package.price_cents, package.currency)
        service_name = service_names.get(package.service_id, "")
        suffix = f" - {service_name}" if service_name else ""
        suggestions.append(f"{package.name}{suffix} ({price})")
        if len(suggestions) >= limit:
            break
    if not suggestions:
        suggestions = list(service_names.values())[:limit]
    return suggestions
