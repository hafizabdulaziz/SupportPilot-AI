"""Staff order and quotation management.

Every query is scoped to the company id derived from the verified staff access
token; no endpoint accepts a browser-supplied company id. Read access follows
the standard company read roles; mutations require owner/admin/agent.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.config import settings
from app.customers import orders as orders_module
from app.database import get_db
from app.limiter import limiter
from app.schemas import (
    StaffOrderListOut,
    StaffOrderNotesRequest,
    StaffOrderOut,
    StaffOrderQuotationRequest,
    StaffOrderStatusUpdateRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/orders", tags=["Orders"])

ORDER_READ_ROLES = frozenset({"owner", "admin", "agent", "analyst"})
ORDER_MANAGE_ROLES = frozenset({"owner", "admin", "agent"})


def _require_role(context: dict, allowed: frozenset[str], action: str) -> None:
    membership = context["membership"]
    if membership.role not in allowed:
        logger.warning(
            "orders.access.denied user_id=%s company_id=%s role=%s action=%s",
            context["user"].id,
            context["company"].id,
            membership.role,
            action,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for this order operation.",
        )


def _raise_order_error(exc: orders_module.OrderError):
    raise HTTPException(status_code=exc.status_code, detail=str(exc))


def _staff_order_out(db: Session, order) -> StaffOrderOut:
    data = orders_module.serialize_order(db, order)
    data["internal_notes"] = order.internal_notes
    return StaffOrderOut(**data)


@router.get("", response_model=StaffOrderListOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_orders(
    request: Request,
    status_filter: Optional[str] = None,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, ORDER_READ_ROLES, "orders.list")
    company = context["company"]
    if status_filter and status_filter not in orders_module.ORDER_STATUSES:
        raise HTTPException(status_code=400, detail="Unknown order status filter.")
    rows = orders_module.list_company_orders(
        db, company.id, status_filter=status_filter
    )
    return StaffOrderListOut(orders=[_staff_order_out(db, row) for row in rows])


@router.get("/{order_id}", response_model=StaffOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_order(
    request: Request,
    order_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, ORDER_READ_ROLES, "orders.read")
    company = context["company"]
    order = orders_module.get_company_order(db, company.id, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    return _staff_order_out(db, order)


@router.post("/{order_id}/status", response_model=StaffOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_order_status(
    request: Request,
    order_id: int,
    payload: StaffOrderStatusUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, ORDER_MANAGE_ROLES, "orders.status")
    company = context["company"]
    order = orders_module.get_company_order(db, company.id, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        orders_module.staff_update_status(
            db,
            company_id=company.id,
            staff_user_id=context["user"].id,
            order=order,
            new_status=payload.status,
            note=payload.note,
        )
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    logger.info(
        "orders.staff.status_changed company_id=%s order_ref=%s status=%s user_id=%s",
        company.id,
        order.order_ref,
        order.status,
        context["user"].id,
    )
    return _staff_order_out(db, order)


@router.post("/{order_id}/quotation", response_model=StaffOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def send_order_quotation(
    request: Request,
    order_id: int,
    payload: StaffOrderQuotationRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, ORDER_MANAGE_ROLES, "orders.quotation")
    company = context["company"]
    order = orders_module.get_company_order(db, company.id, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        orders_module.send_quotation(
            db,
            company_id=company.id,
            staff_user_id=context["user"].id,
            order=order,
            amount_cents=payload.quotation_amount_cents,
            notes=payload.quotation_notes,
            send=payload.send,
        )
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    logger.info(
        "orders.staff.quotation company_id=%s order_ref=%s status=%s user_id=%s",
        company.id,
        order.order_ref,
        order.status,
        context["user"].id,
    )
    return _staff_order_out(db, order)


@router.put("/{order_id}/notes", response_model=StaffOrderOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_order_notes(
    request: Request,
    order_id: int,
    payload: StaffOrderNotesRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, ORDER_MANAGE_ROLES, "orders.notes")
    company = context["company"]
    order = orders_module.get_company_order(db, company.id, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    try:
        orders_module.staff_update_internal_notes(
            db,
            company_id=company.id,
            order=order,
            internal_notes=payload.internal_notes,
        )
    except orders_module.OrderError as exc:
        db.rollback()
        _raise_order_error(exc)
    return _staff_order_out(db, order)
