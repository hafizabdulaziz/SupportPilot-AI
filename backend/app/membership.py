import logging
from typing import Optional, Tuple

from sqlalchemy.orm import Session

from app.models import Company, CompanyMembership, User

logger = logging.getLogger(__name__)


class MembershipError(Exception):
    """Raised when a user or membership is invalid (inactive, missing, suspended, pending)."""


def get_active_user(db: Session, user_id: int) -> User:
    """Loads a user and requires it to exist and be active."""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise MembershipError("User not found.")
    if not user.is_active:
        raise MembershipError("User account is inactive.")
    return user


def get_active_company(db: Session, company_id: int) -> Company:
    """Loads a company and requires it to exist and be active."""
    company = db.query(Company).filter(Company.id == company_id).first()
    if company is None:
        raise MembershipError("Company not found.")
    if company.status != "active":
        raise MembershipError("Company is not active.")
    return company


def resolve_company_membership(
    db: Session,
    user_id: int,
    company_id: Optional[int] = None,
) -> Tuple[User, CompanyMembership, Company]:
    """
    Validates the user's access to a company context.

    Rules:
      - the user must exist and be active;
      - if company_id is provided, the company must exist and be active,
        and the user must hold an ACTIVE membership for that company
        (suspended/pending memberships are rejected);
      - if company_id is None, the user must hold at least one active membership.

    The company context is always derived from verified membership data;
    caller-supplied company ids are never trusted without this check.
    """
    user = get_active_user(db, user_id)

    if company_id is not None:
        company = get_active_company(db, company_id)
        membership = (
            db.query(CompanyMembership)
            .filter(
                CompanyMembership.user_id == user_id,
                CompanyMembership.company_id == company_id,
                CompanyMembership.status == "active",
            )
            .first()
        )
        if membership is None:
            # Covers: no membership at all, suspended membership, pending invite.
            raise MembershipError(
                "User does not have an active membership for the requested company."
            )
        return user, membership, company

    membership = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.user_id == user_id,
            CompanyMembership.status == "active",
        )
        # Deterministic default selection: oldest active membership. Auth flows
        # persist the chosen company on the session so refresh never re-derives
        # it implicitly.
        .order_by(CompanyMembership.id.asc())
        .first()
    )
    if membership is None:
        raise MembershipError(
            "User has no active company membership."
        )
    company = membership.company
    if company is None or company.status != "active":
        raise MembershipError("User's company is not active.")
    return user, membership, company
