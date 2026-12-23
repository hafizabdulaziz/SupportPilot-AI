"""Authenticated company profile and team/membership administration.

Company context is always derived from the verified access token membership
(``get_auth_context``); no endpoint accepts a browser-supplied company id.
All membership mutations are company-scoped queries with role checks and
final-owner protection.
"""

import json
import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.automation.audit import sanitize_metadata
from app.company_access import CompanyAccessError, set_company_access_code
from app.config import settings
from app.database import get_db
from app.limiter import limiter
from app.models import Company, CompanyAuditEvent, CompanyMembership, User
from app.schemas import (
    CompanyAccessCodeResponse,
    CompanyAccessCodeUpdateRequest,
    CompanyInvitationListResponse,
    CompanyInvitationOut,
    CompanyMemberInviteRequest,
    CompanyMemberListResponse,
    CompanyMemberOut,
    CompanyMemberUpdateRequest,
    CompanyProfileOut,
    CompanyProfileUpdateRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/company", tags=["Company"])

COMPANY_READ_ROLES = frozenset({"owner", "admin", "agent", "analyst"})
COMPANY_MANAGE_ROLES = frozenset({"owner", "admin"})
TEAM_MANAGE_ROLES = frozenset({"owner", "admin"})
ACCESS_CODE_MANAGE_ROLES = frozenset({"owner"})

MANAGEABLE_MEMBER_ROLES = {
    "owner": frozenset({"owner", "admin", "agent", "analyst"}),
    "admin": frozenset({"agent", "analyst"}),
}
ASSIGNABLE_ROLES = {
    "owner": frozenset({"owner", "admin", "agent", "analyst"}),
    # Admins cannot mint other admins/owners; only an owner can.
    "admin": frozenset({"agent", "analyst"}),
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _require_role(context: dict, allowed: frozenset[str], action: str) -> None:
    membership = context["membership"]
    if membership.role not in allowed:
        logger.warning(
            "company.access.denied user_id=%s company_id=%s role=%s action=%s",
            context["user"].id,
            context["company"].id,
            membership.role,
            action,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for this company operation.",
        )


def record_company_audit(
    db: Session,
    *,
    company_id: int,
    actor_user_id: Optional[int],
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    status: Optional[str] = None,
    metadata: Optional[dict] = None,
) -> CompanyAuditEvent:
    """Records a safe company/membership audit event (no secrets or payloads)."""
    clean = sanitize_metadata(metadata)
    event = CompanyAuditEvent(
        company_id=int(company_id),
        actor_user_id=actor_user_id,
        action=str(action)[:64],
        resource_type=str(resource_type)[:32],
        resource_id=str(resource_id)[:128] if resource_id is not None else None,
        status=str(status)[:32] if status is not None else None,
        metadata_json=json.dumps(clean, separators=(",", ":"), sort_keys=True),
    )
    db.add(event)
    return event


def _profile_out(db: Session, context: dict) -> CompanyProfileOut:
    company = context["company"]
    membership = context["membership"]
    member_count = (
        db.query(func.count(CompanyMembership.id))
        .filter(CompanyMembership.company_id == company.id)
        .scalar()
        or 0
    )
    return CompanyProfileOut(
        id=company.id,
        name=company.name,
        slug=company.slug,
        status=company.status,
        created_at=company.created_at,
        updated_at=company.updated_at,
        my_membership_id=membership.id,
        my_role=membership.role,
        my_membership_status=membership.status,
        member_count=int(member_count),
        access_code_configured=bool(company.access_code_hash),
    )


def _member_out(membership: CompanyMembership, *, self_user_id: int) -> CompanyMemberOut:
    user = membership.user
    return CompanyMemberOut(
        membership_id=membership.id,
        user_id=membership.user_id,
        email=user.email if user is not None else "",
        role=membership.role,
        status=membership.status,
        is_self=membership.user_id == self_user_id,
        created_at=membership.created_at,
        updated_at=membership.updated_at,
    )


def _invitation_out(membership: CompanyMembership) -> CompanyInvitationOut:
    company = membership.company
    return CompanyInvitationOut(
        membership_id=membership.id,
        company_id=membership.company_id,
        company_name=company.name if company is not None else "",
        role=membership.role,
        status=membership.status,
        invited_at=membership.created_at,
    )


def _active_owner_count(
    db: Session, company_id: int, *, exclude_membership_id: Optional[int] = None
) -> int:
    query = db.query(func.count(CompanyMembership.id)).filter(
        CompanyMembership.company_id == company_id,
        CompanyMembership.role == "owner",
        CompanyMembership.status == "active",
    )
    if exclude_membership_id is not None:
        query = query.filter(CompanyMembership.id != exclude_membership_id)
    return int(query.scalar() or 0)


def _enforce_final_owner(
    db: Session,
    target: CompanyMembership,
    *,
    new_role: Optional[str],
    new_status: Optional[str],
) -> None:
    is_active_owner = target.role == "owner" and target.status == "active"
    if not is_active_owner:
        return
    stays_owner = (new_role if new_role is not None else target.role) == "owner"
    stays_active = (new_status if new_status is not None else target.status) == "active"
    if stays_owner and stays_active:
        return
    if _active_owner_count(db, target.company_id, exclude_membership_id=target.id) < 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A company must keep at least one active owner.",
        )


# ---------------------------------------------------------------------------
# Company profile
# ---------------------------------------------------------------------------


@router.get("", response_model=CompanyProfileOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_company_profile(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, COMPANY_READ_ROLES, "profile_read")
    return _profile_out(db, context)


@router.put("", response_model=CompanyProfileOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_company_profile(
    request: Request,
    payload: CompanyProfileUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, COMPANY_MANAGE_ROLES, "profile_update")
    company = context["company"]
    actor_id = int(context["user"].id)
    changed = []

    if payload.slug is not None and payload.slug != company.slug:
        existing = (
            db.query(Company)
            .filter(Company.slug == payload.slug, Company.id != company.id)
            .first()
        )
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That company slug is already in use.",
            )
        company.slug = payload.slug
        changed.append("slug")

    if payload.name is not None and payload.name != company.name:
        company.name = payload.name
        changed.append("name")

    if not changed:
        db.refresh(company)
        return _profile_out(db, context)

    try:
        record_company_audit(
            db,
            company_id=company.id,
            actor_user_id=actor_id,
            action="company.profile_updated",
            resource_type="company",
            resource_id=str(company.id),
            status="active",
            metadata={"fields": changed},
        )
        db.commit()
        db.refresh(company)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That company slug is already in use.",
        )
    except Exception:
        db.rollback()
        logger.error("company.profile.update_failed company_id=%s", company.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info("company.profile.updated company_id=%s fields=%s", company.id, changed)
    return _profile_out(db, context)


@router.put("/access-code", response_model=CompanyAccessCodeResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_company_access_code(
    request: Request,
    payload: CompanyAccessCodeUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Rotates the company employee access code (owner only).

    The supplied code is hashed immediately and is never stored, logged or
    returned. Employees must use the new code on their next sign-in.
    """
    _require_role(context, ACCESS_CODE_MANAGE_ROLES, "access_code_update")
    company = context["company"]
    actor_id = int(context["user"].id)
    try:
        set_company_access_code(company, payload.access_code)
        record_company_audit(
            db,
            company_id=company.id,
            actor_user_id=actor_id,
            action="company.access_code_rotated",
            resource_type="company",
            resource_id=str(company.id),
            status="active",
            metadata={"configured": True},
        )
        db.commit()
    except CompanyAccessError as exc:
        db.rollback()
        raise HTTPException(status_code=exc.status_code, detail=str(exc))
    except Exception:
        db.rollback()
        logger.error("company.access_code.rotate_failed company_id=%s", company.id)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not update the company access code. Please try again.",
        )
    logger.info("company.access_code.rotated company_id=%s", company.id)
    return CompanyAccessCodeResponse(success=True)


# ---------------------------------------------------------------------------
# Team memberships
# ---------------------------------------------------------------------------


@router.get("/members", response_model=CompanyMemberListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_company_members(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, COMPANY_READ_ROLES, "members_read")
    company_id = int(context["company"].id)
    self_id = int(context["user"].id)
    rows = (
        db.query(CompanyMembership)
        .filter(CompanyMembership.company_id == company_id)
        .order_by(CompanyMembership.id.asc())
        .limit(500)
        .all()
    )
    return CompanyMemberListResponse(
        members=[_member_out(row, self_user_id=self_id) for row in rows]
    )


@router.post("/members", response_model=CompanyMemberOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def invite_company_member(
    request: Request,
    payload: CompanyMemberInviteRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Creates a pending invitation for an existing SupportPilot user.

    No email is sent: the invited user accepts the invitation from their own
    authenticated Team view. Documented limitation - there is no email delivery
    service and no self-service signup in this deployment.
    """
    _require_role(context, TEAM_MANAGE_ROLES, "member_invite")
    company_id = int(context["company"].id)
    actor_id = int(context["user"].id)
    actor_role = context["membership"].role
    if payload.role == "admin" and actor_role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an owner can invite an admin.",
        )
    email = payload.email.strip().lower()
    if email == str(context["user"].email).lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot invite yourself.",
        )
    target_user = db.query(User).filter(func.lower(User.email) == email).first()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                "No SupportPilot account exists for that email. "
                "The user must have an account before being invited."
            ),
        )
    if not target_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="That user account is inactive.",
        )
    existing = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.user_id == target_user.id,
            CompanyMembership.company_id == company_id,
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "That user already has a membership for this company "
                f"(status: {existing.status}). Update it instead."
            ),
        )

    membership = CompanyMembership(
        user_id=target_user.id,
        company_id=company_id,
        role=payload.role,
        status="pending_invite",
    )
    try:
        db.add(membership)
        db.flush()
        record_company_audit(
            db,
            company_id=company_id,
            actor_user_id=actor_id,
            action="membership.invited",
            resource_type="membership",
            resource_id=str(membership.id),
            status="pending_invite",
            metadata={"role": payload.role, "invited_user_id": target_user.id},
        )
        db.commit()
        db.refresh(membership)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That user already has a membership for this company.",
        )
    except Exception:
        db.rollback()
        logger.error("company.member.invite_failed company_id=%s", company_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "company.member.invited company_id=%s membership_id=%s role=%s",
        company_id,
        membership.id,
        payload.role,
    )
    return _member_out(membership, self_user_id=actor_id)


@router.put("/members/{membership_id}", response_model=CompanyMemberOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_company_member(
    request: Request,
    membership_id: int,
    payload: CompanyMemberUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_role(context, TEAM_MANAGE_ROLES, "member_update")
    company_id = int(context["company"].id)
    actor_id = int(context["user"].id)
    actor_role = context["membership"].role
    target = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.id == membership_id,
            CompanyMembership.company_id == company_id,
        )
        .first()
    )
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Membership not found."
        )
    if target.user_id == actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot change your own membership.",
        )

    manageable = MANAGEABLE_MEMBER_ROLES.get(actor_role, frozenset())
    if target.role not in manageable:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot manage a member with that role.",
        )
    if payload.role is not None and payload.role not in ASSIGNABLE_ROLES.get(
        actor_role, frozenset()
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot assign that role.",
        )

    _enforce_final_owner(db, target, new_role=payload.role, new_status=payload.status)

    previous_role = target.role
    previous_status = target.status
    if payload.role is not None:
        target.role = payload.role
    if payload.status is not None:
        target.status = payload.status

    try:
        record_company_audit(
            db,
            company_id=company_id,
            actor_user_id=actor_id,
            action="membership.updated",
            resource_type="membership",
            resource_id=str(target.id),
            status=target.status,
            metadata={
                "previous_role": previous_role,
                "new_role": target.role,
                "previous_status": previous_status,
                "new_status": target.status,
            },
        )
        db.commit()
        db.refresh(target)
    except Exception:
        db.rollback()
        logger.error("company.member.update_failed company_id=%s", company_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "company.member.updated company_id=%s membership_id=%s role=%s status=%s",
        company_id,
        target.id,
        target.role,
        target.status,
    )
    return _member_out(target, self_user_id=actor_id)


@router.delete("/members/{membership_id}", response_model=CompanyMemberOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def revoke_company_member(
    request: Request,
    membership_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Revokes a membership (row preserved for audit; access ends immediately)."""
    _require_role(context, TEAM_MANAGE_ROLES, "member_revoke")
    company_id = int(context["company"].id)
    actor_id = int(context["user"].id)
    actor_role = context["membership"].role
    target = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.id == membership_id,
            CompanyMembership.company_id == company_id,
        )
        .first()
    )
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Membership not found."
        )
    if target.user_id == actor_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot revoke your own membership.",
        )
    if target.role not in MANAGEABLE_MEMBER_ROLES.get(actor_role, frozenset()):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot revoke a member with that role.",
        )
    if target.status == "revoked":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Membership is already revoked.",
        )
    _enforce_final_owner(db, target, new_role=target.role, new_status="revoked")

    target.status = "revoked"
    try:
        record_company_audit(
            db,
            company_id=company_id,
            actor_user_id=actor_id,
            action="membership.revoked",
            resource_type="membership",
            resource_id=str(target.id),
            status="revoked",
            metadata={"previous_role": target.role},
        )
        db.commit()
        db.refresh(target)
    except Exception:
        db.rollback()
        logger.error("company.member.revoke_failed company_id=%s", company_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "company.member.revoked company_id=%s membership_id=%s", company_id, target.id
    )
    return _member_out(target, self_user_id=actor_id)


# ---------------------------------------------------------------------------
# Invitations addressed to the authenticated user (user-scoped, not company)
# ---------------------------------------------------------------------------


@router.get("/invitations", response_model=CompanyInvitationListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_my_invitations(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    user_id = int(context["user"].id)
    rows = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.user_id == user_id,
            CompanyMembership.status == "pending_invite",
        )
        .order_by(CompanyMembership.id.desc())
        .limit(50)
        .all()
    )
    return CompanyInvitationListResponse(
        invitations=[_invitation_out(row) for row in rows]
    )


def _decide_invitation(
    db: Session,
    context: dict,
    membership_id: int,
    *,
    accept: bool,
) -> CompanyInvitationOut:
    user_id = int(context["user"].id)
    membership = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.id == membership_id,
            CompanyMembership.user_id == user_id,
        )
        .first()
    )
    if membership is None or membership.status != "pending_invite":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation not found.",
        )
    company = membership.company
    if accept and (company is None or company.status != "active"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The inviting company is not active.",
        )
    membership.status = "active" if accept else "revoked"
    try:
        record_company_audit(
            db,
            company_id=membership.company_id,
            actor_user_id=user_id,
            action="invitation.accepted" if accept else "invitation.declined",
            resource_type="invitation",
            resource_id=str(membership.id),
            status=membership.status,
            metadata={"role": membership.role},
        )
        db.commit()
        db.refresh(membership)
    except Exception:
        db.rollback()
        logger.error(
            "company.invitation.decision_failed membership_id=%s", membership_id
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "company.invitation.%s membership_id=%s user_id=%s",
        "accepted" if accept else "declined",
        membership.id,
        user_id,
    )
    return _invitation_out(membership)


@router.post("/invitations/{membership_id}/accept", response_model=CompanyInvitationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def accept_invitation(
    request: Request,
    membership_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    return _decide_invitation(db, context, membership_id, accept=True)


@router.post("/invitations/{membership_id}/decline", response_model=CompanyInvitationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def decline_invitation(
    request: Request,
    membership_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    return _decide_invitation(db, context, membership_id, accept=False)
