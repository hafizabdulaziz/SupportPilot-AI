"""Company-customer relationships, company-specific customer codes and purchases.

A customer code identifies a relationship; it is never an authentication
secret. Every lookup also filters by the authenticated customer account, so one
customer can never read another customer's records, and a code from one company
can never retrieve another company's data.
"""

from __future__ import annotations

import logging
import re
import secrets
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy.exc import IntegrityError

from app.models import (
    Company,
    Customer,
    CustomerAccount,
    CustomerCompanyRelationship,
    CustomerPurchase,
)

logger = logging.getLogger(__name__)

_KNOWN_PREFIXES = {
    "webora-digital": "WEB",
    "motionova-studios": "MOT",
    "brandora-group": "BRA",
    "nexora-technologies": "NEX",
    "elevanta-consulting": "ELE",
}


class CustomerRelationshipError(Exception):
    def __init__(self, message: str, status_code: int = 404) -> None:
        super().__init__(message)
        self.status_code = status_code


def company_prefix(company: Company) -> str:
    slug = (company.slug or "").strip().lower()
    if slug in _KNOWN_PREFIXES:
        return _KNOWN_PREFIXES[slug]
    letters = re.sub(r"[^A-Za-z0-9]", "", (company.name or slug or "CUS")).upper()
    return (letters[:3] or "CUS").ljust(3, "X")


def _generate_customer_code(db, company: Company, prefix: str) -> str:
    for _ in range(20):
        code = f"{prefix}-{secrets.randbelow(9000) + 1000}"
        exists = (
            db.query(CustomerCompanyRelationship.id)
            .filter(
                CustomerCompanyRelationship.company_id == company.id,
                CustomerCompanyRelationship.customer_code == code,
            )
            .first()
        )
        if exists is None:
            return code
    raise CustomerRelationshipError(
        "Could not allocate a customer code. Please try again.", 503
    )


def get_relationship(
    db, account: CustomerAccount, company_id: int
) -> Optional[CustomerCompanyRelationship]:
    return (
        db.query(CustomerCompanyRelationship)
        .filter(
            CustomerCompanyRelationship.customer_account_id == account.id,
            CustomerCompanyRelationship.company_id == company_id,
            CustomerCompanyRelationship.status == "active",
        )
        .first()
    )


def get_or_create_relationship(
    db, account: CustomerAccount, company: Company
) -> CustomerCompanyRelationship:
    existing = get_relationship(db, account, company.id)
    if existing is not None:
        return existing

    prefix = company_prefix(company)
    customer_id = f"{prefix}-CUST-{uuid.uuid4().hex[:8].upper()}"
    customer = Customer(company_id=company.id, customer_id=customer_id, name=account.full_name)
    db.add(customer)
    db.flush()
    relationship = CustomerCompanyRelationship(
        customer_account_id=account.id,
        company_id=company.id,
        company_customer_id=customer_id,
        customer_code=_generate_customer_code(db, company, prefix),
        status="active",
    )
    db.add(relationship)
    try:
        db.commit()
    except IntegrityError:
        # Concurrent creation: keep the winner, never create duplicate rows.
        db.rollback()
        existing = get_relationship(db, account, company.id)
        if existing is None:
            raise
        return existing
    db.refresh(relationship)
    logger.info(
        "customer.relationship.created company_id=%s customer_account_id=%s",
        company.id,
        account.id,
    )
    return relationship


def verify_customer_code(
    db,
    account: CustomerAccount,
    company_id: int,
    customer_code: str,
    *,
    mark_verified: bool = False,
) -> Optional[CustomerCompanyRelationship]:
    """Returns the relationship only when code, company AND owner all match.

    ``mark_verified`` records the explicit verification timestamp so later
    support requests can rely on the persisted state without resending the
    code. A relationship existing on its own never implies verification.
    """
    code = " ".join((customer_code or "").split()).upper()
    if not code:
        return None
    relationship = (
        db.query(CustomerCompanyRelationship)
        .filter(
            CustomerCompanyRelationship.customer_account_id == account.id,
            CustomerCompanyRelationship.company_id == company_id,
            CustomerCompanyRelationship.customer_code == code,
            CustomerCompanyRelationship.status == "active",
        )
        .first()
    )
    if relationship is not None and mark_verified and relationship.code_verified_at is None:
        relationship.code_verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
        try:
            db.commit()
        except Exception as exc:
            db.rollback()
            # Fail closed: never report a code as verified unless the explicit
            # verification timestamp was actually persisted.
            logger.warning(
                "customer.relationship.verify_persist_failed customer_id=%s company_id=%s error_type=%s",
                account.id,
                company_id,
                type(exc).__name__,
            )
            return None
    return relationship


def is_code_verified(relationship: Optional[CustomerCompanyRelationship]) -> bool:
    return relationship is not None and relationship.code_verified_at is not None


def relationship_purchases(db, relationship: CustomerCompanyRelationship) -> List[CustomerPurchase]:
    if not relationship.company_customer_id:
        return []
    return (
        db.query(CustomerPurchase)
        .filter(
            CustomerPurchase.company_id == relationship.company_id,
            CustomerPurchase.customer_id == relationship.company_customer_id,
        )
        .order_by(CustomerPurchase.purchased_at.desc(), CustomerPurchase.id.desc())
        .all()
    )


def list_relationships(db, account: CustomerAccount) -> List[CustomerCompanyRelationship]:
    return (
        db.query(CustomerCompanyRelationship)
        .filter(CustomerCompanyRelationship.customer_account_id == account.id)
        .order_by(CustomerCompanyRelationship.created_at.asc())
        .all()
    )
