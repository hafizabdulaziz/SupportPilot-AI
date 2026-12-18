"""Secure, single-use company access invitations.

The raw invitation token is returned once to an owner/admin and only its
SHA-256 digest is stored. Tokens are never logged, never placed in a URL by the
backend API, and are validated by the backend on every use.

Public endpoints accept the token in a JSON body (not the URL path) so the
request-correlation middleware never records it in access logs.
"""

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth_routes import get_auth_context
from app.company_routes import record_company_audit
from app.config import settings
from app.database import get_db
from app.limiter import limiter
from app.models import (
    Company,
    CompanyAccessInvitation,
    CompanyMembership,
    User,
)
from app.schemas import (
    AccessInvitationCreateRequest,
    AccessInvitationCreatedOut,
    AccessInvitationListResponse,
    AccessInvitationOut,
    AccessInvitationPublicOut,
    AccessInvitationRegisterRequest,
    InvitationAcceptanceResponse,
    InvitationRegistrationResponse,
    InvitationTokenRequest,
)
from app.security import hash_password

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/invitations", tags=["Invitations"])

MANAGE_ROLES = frozenset({"owner", "admin"})
_ADMIN_INVITABLE = frozenset({"agent", "analyst"})
_OWNER_INVITABLE = frozenset({"admin", "agent", "analyst"})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _mask_email(email: str) -> str:
    local, _, domain = (email or "").partition("@")
    if not domain:
        return "***"
    visible = local[:1] if local else ""
    return f"{visible}***@{domain}"


def _require_manage(context: dict) -> None:
    if context["membership"].role not in MANAGE_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions for this company operation.",
        )


def _out(row: CompanyAccessInvitation, company_name: str) -> AccessInvitationOut:
    return AccessInvitationOut(
        id=row.id,
        company_id=row.company_id,
        company_name=company_name,
        email=row.email,
        role=row.role,
        status=row.status,
        created_at=row.created_at,
        expires_at=row.expires_at,
        accepted_at=row.accepted_at,
    )


def _get_valid_invitation(
    db: Session, raw_token: str, *, lock: bool = False
) -> CompanyAccessInvitation:
    query = db.query(CompanyAccessInvitation).filter(
        CompanyAccessInvitation.token_hash == _hash_token(raw_token)
    )
    if lock:
        query = query.with_for_update()
    row = query.first()
    if row is None or row.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation is invalid or has already been used.",
        )
    if row.expires_at is not None and row.expires_at <= _utcnow():
        row.status = "expired"
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation is invalid or has expired.",
        )
    company = db.query(Company).filter(Company.id == row.company_id).first()
    if company is None or company.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The inviting company is not active.",
        )
    return row


@router.post("", response_model=AccessInvitationCreatedOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def create_access_invitation(
    request: Request,
    payload: AccessInvitationCreateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_manage(context)
    company: Company = context["company"]
    actor_role = context["membership"].role
    if payload.role == "admin" and actor_role != "owner":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an owner can invite an admin.",
        )
    allowed = _OWNER_INVITABLE if actor_role == "owner" else _ADMIN_INVITABLE
    if payload.role not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot invite that role.",
        )
    email = payload.email.strip().lower()
    if email == str(context["user"].email).lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot invite yourself.",
        )

    target_user = db.query(User).filter(User.email == email).first()
    if target_user is not None:
        existing = (
            db.query(CompanyMembership)
            .filter(
                CompanyMembership.user_id == target_user.id,
                CompanyMembership.company_id == company.id,
                CompanyMembership.status == "active",
            )
            .first()
        )
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="That user is already an active member of this company.",
            )

    now = _utcnow()
    # Only one live invitation per company + email.
    db.query(CompanyAccessInvitation).filter(
        CompanyAccessInvitation.company_id == company.id,
        CompanyAccessInvitation.email == email,
        CompanyAccessInvitation.status == "pending",
    ).update(
        {
            CompanyAccessInvitation.status: "revoked",
            CompanyAccessInvitation.revoked_at: now,
        },
        synchronize_session=False,
    )

    raw_token = secrets.token_urlsafe(32)
    ttl_hours = max(1, min(int(settings.invitation_ttl_hours or 168), 720))
    row = CompanyAccessInvitation(
        company_id=company.id,
        email=email,
        role=payload.role,
        token_hash=_hash_token(raw_token),
        status="pending",
        invited_by_user_id=int(context["user"].id),
        created_at=now,
        expires_at=now + timedelta(hours=ttl_hours),
    )
    try:
        db.add(row)
        db.flush()
        record_company_audit(
            db,
            company_id=company.id,
            actor_user_id=int(context["user"].id),
            action="invitation.access_created",
            resource_type="invitation",
            resource_id=str(row.id),
            status="pending",
            metadata={
                "role": payload.role,
                "target_user_id": target_user.id if target_user is not None else None,
            },
        )
        db.commit()
        db.refresh(row)
    except Exception:
        db.rollback()
        logger.error("invitation.create_failed company_id=%s", company.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "invitation.created company_id=%s invitation_id=%s role=%s",
        company.id,
        row.id,
        row.role,
    )
    return AccessInvitationCreatedOut(
        **_out(row, company.name).model_dump(), invite_token=raw_token
    )


@router.get("", response_model=AccessInvitationListResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def list_access_invitations(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_manage(context)
    company: Company = context["company"]
    rows = (
        db.query(CompanyAccessInvitation)
        .filter(CompanyAccessInvitation.company_id == company.id)
        .order_by(CompanyAccessInvitation.id.desc())
        .limit(100)
        .all()
    )
    return AccessInvitationListResponse(
        invitations=[_out(row, company.name) for row in rows]
    )


@router.delete("/{invitation_id}", response_model=AccessInvitationOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def revoke_access_invitation(
    request: Request,
    invitation_id: int,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _require_manage(context)
    company: Company = context["company"]
    row = (
        db.query(CompanyAccessInvitation)
        .filter(
            CompanyAccessInvitation.id == invitation_id,
            CompanyAccessInvitation.company_id == company.id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found."
        )
    if row.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only a pending invitation can be revoked.",
        )
    row.status = "revoked"
    row.revoked_at = _utcnow()
    record_company_audit(
        db,
        company_id=company.id,
        actor_user_id=int(context["user"].id),
        action="invitation.access_revoked",
        resource_type="invitation",
        resource_id=str(row.id),
        status="revoked",
        metadata={"role": row.role},
    )
    db.commit()
    db.refresh(row)
    return _out(row, company.name)


@router.post("/inspect", response_model=AccessInvitationPublicOut)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def inspect_access_invitation(
    request: Request,
    payload: InvitationTokenRequest,
    db: Session = Depends(get_db),
):
    row = _get_valid_invitation(db, payload.token)
    company = db.query(Company).filter(Company.id == row.company_id).first()
    existing_user = db.query(User).filter(User.email == row.email).first()
    return AccessInvitationPublicOut(
        company_name=company.name if company is not None else "",
        role=row.role,
        email_hint=_mask_email(row.email),
        expires_at=row.expires_at,
        requires_registration=existing_user is None,
    )


@router.post("/register", response_model=InvitationRegistrationResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def register_with_invitation(
    request: Request,
    payload: AccessInvitationRegisterRequest,
    db: Session = Depends(get_db),
):
    row = _get_valid_invitation(db, payload.token, lock=True)
    company = db.query(Company).filter(Company.id == row.company_id).first()
    if company is None or company.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The inviting company is not active.",
        )
    existing_user = db.query(User).filter(User.email == row.email).first()
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account already exists for this invitation. Sign in to accept it.",
        )

    now = _utcnow()
    try:
        user = User(
            email=row.email,
            hashed_password=hash_password(payload.password),
            display_name=payload.display_name,
            is_active=True,
        )
        db.add(user)
        db.flush()
        membership = CompanyMembership(
            user_id=user.id,
            company_id=company.id,
            role=row.role,
            status="active",
        )
        db.add(membership)
        db.flush()
        row.status = "accepted"
        row.accepted_at = now
        row.accepted_by_user_id = user.id
        record_company_audit(
            db,
            company_id=company.id,
            actor_user_id=user.id,
            action="invitation.access_registered",
            resource_type="invitation",
            resource_id=str(row.id),
            status="accepted",
            metadata={"role": row.role, "membership_id": membership.id},
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That account or membership already exists.",
        )
    except Exception:
        db.rollback()
        logger.error("invitation.register_failed company_id=%s", row.company_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )

    logger.info(
        "invitation.registered company_id=%s invitation_id=%s user_id=%s",
        company.id,
        row.id,
        user.id,
    )
    return InvitationRegistrationResponse(
        success=True,
        email=row.email,
        company_id=company.id,
        company_name=company.name,
    )


@router.post("/accept", response_model=InvitationAcceptanceResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def accept_access_invitation(
    request: Request,
    payload: InvitationTokenRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    user: User = context["user"]
    row = _get_valid_invitation(db, payload.token, lock=True)
    if str(user.email).lower() != str(row.email).lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invitation belongs to a different account.",
        )
    company = db.query(Company).filter(Company.id == row.company_id).first()
    if company is None or company.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The inviting company is not active.",
        )

    membership = (
        db.query(CompanyMembership)
        .filter(
            CompanyMembership.user_id == user.id,
            CompanyMembership.company_id == company.id,
        )
        .first()
    )
    if membership is not None and membership.status == "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You are already an active member of this company.",
        )
    if membership is not None and membership.status in ("suspended", "revoked"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Your membership is not active. Contact a company administrator.",
        )

    now = _utcnow()
    try:
        if membership is None:
            membership = CompanyMembership(
                user_id=user.id,
                company_id=company.id,
                role=row.role,
                status="active",
            )
            db.add(membership)
        else:
            membership.role = row.role
            membership.status = "active"
        db.flush()
        row.status = "accepted"
        row.accepted_at = now
        row.accepted_by_user_id = user.id
        record_company_audit(
            db,
            company_id=company.id,
            actor_user_id=user.id,
            action="invitation.access_accepted",
            resource_type="invitation",
            resource_id=str(row.id),
            status="accepted",
            metadata={"role": row.role, "membership_id": membership.id},
        )
        db.commit()
        db.refresh(membership)
    except Exception:
        db.rollback()
        logger.error("invitation.accept_failed company_id=%s", row.company_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info(
        "invitation.accepted company_id=%s invitation_id=%s user_id=%s",
        company.id,
        row.id,
        user.id,
    )
    return InvitationAcceptanceResponse(
        membership_id=membership.id,
        company_id=company.id,
        company_name=company.name,
        role=membership.role,
        status=membership.status,
    )
