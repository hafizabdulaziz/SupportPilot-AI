"""Authenticated self-service profile, avatar and password management.

Every operation applies only to the user identified by the verified access
token. Company context comes from the active membership; no user or company id
is accepted from the browser.
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.auth_routes import _clear_refresh_cookie, get_auth_context
from app.config import settings
from app.database import get_db
from app.limiter import limiter
from app.models import Company, CompanyMembership, User
from app.refresh_tokens import revoke_access_tokens_for_user, revoke_user_tokens
from app.schemas import (
    CompanyMembershipOut,
    PasswordChangeRequest,
    PasswordChangeResponse,
    ProfileOut,
    ProfileUpdateRequest,
)
from app.security import hash_password, verify_password

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/profile", tags=["Profile"])

MAX_AVATAR_BYTES = 1024 * 1024  # 1 MiB
ALLOWED_AVATAR_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _profile_out(db: Session, context: dict) -> ProfileOut:
    user = context["user"]
    company = context["company"]
    membership = context["membership"]
    membership_rows = (
        db.query(CompanyMembership, Company.name)
        .join(Company, CompanyMembership.company_id == Company.id)
        .filter(CompanyMembership.user_id == user.id)
        .order_by(CompanyMembership.id.asc())
        .all()
    )
    return ProfileOut(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        has_avatar=bool(user.avatar_data),
        avatar_updated_at=user.avatar_updated_at,
        is_active=bool(user.is_active),
        created_at=user.created_at,
        company_id=company.id,
        company_name=company.name,
        role=membership.role,
        memberships=[
            CompanyMembershipOut(
                id=row.id,
                user_id=row.user_id,
                company_id=row.company_id,
                company_name=company_name,
                role=row.role,
                status=row.status,
            )
            for row, company_name in membership_rows
        ],
    )


def _detect_image_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.get("", response_model=ProfileOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_profile(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    return _profile_out(db, context)


@router.patch("", response_model=ProfileOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def update_profile(
    request: Request,
    payload: ProfileUpdateRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    user: User = context["user"]
    user.display_name = payload.display_name
    try:
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        logger.error("profile.update.failed user_id=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info("profile.update.succeeded user_id=%s", user.id)
    return _profile_out(db, context)


@router.post("/password", response_model=PasswordChangeResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def change_password(
    request: Request,
    payload: PasswordChangeRequest,
    response: Response,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    user: User = context["user"]
    if not verify_password(payload.current_password, user.hashed_password):
        logger.warning("profile.password.current_invalid user_id=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    try:
        user.hashed_password = hash_password(payload.new_password)
        db.flush()
        # Password changes end every existing session, including this one.
        revoke_user_tokens(db, user.id, commit=False)
        revoke_access_tokens_for_user(db, user.id, commit=False)
        db.commit()
    except Exception:
        db.rollback()
        logger.error("profile.password.change_failed user_id=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    _clear_refresh_cookie(response)
    logger.info("profile.password.changed user_id=%s sessions_revoked=true", user.id)
    return PasswordChangeResponse(success=True, sessions_revoked=True)


@router.post("/avatar", response_model=ProfileOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def upload_avatar(
    request: Request,
    file: UploadFile = File(...),
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    user: User = context["user"]
    declared = (file.content_type or "").strip().lower()
    if declared == "image/jpg":
        declared = "image/jpeg"
    if declared not in ALLOWED_AVATAR_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Avatar must be a PNG, JPEG or WebP image.",
        )
    data = file.file.read(MAX_AVATAR_BYTES + 1)
    if len(data) > MAX_AVATAR_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Avatar must be 1 MiB or smaller.",
        )
    detected = _detect_image_type(data)
    if detected is None or detected != declared:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Avatar content does not match a supported image type.",
        )
    user.avatar_data = data
    user.avatar_content_type = detected
    user.avatar_updated_at = _utcnow()
    try:
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        logger.error("profile.avatar.update_failed user_id=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info("profile.avatar.updated user_id=%s bytes=%s", user.id, len(data))
    return _profile_out(db, context)


@router.delete("/avatar", response_model=ProfileOut)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def delete_avatar(
    request: Request,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    user: User = context["user"]
    user.avatar_data = None
    user.avatar_content_type = None
    user.avatar_updated_at = _utcnow()
    try:
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        logger.error("profile.avatar.delete_failed user_id=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error.",
        )
    logger.info("profile.avatar.deleted user_id=%s", user.id)
    return _profile_out(db, context)


@router.get("/avatar")
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def get_avatar(
    request: Request,
    context: dict = Depends(get_auth_context),
):
    user: User = context["user"]
    if not user.avatar_data or not user.avatar_content_type:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Avatar not found."
        )
    return Response(
        content=user.avatar_data,
        media_type=user.avatar_content_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline",
        },
    )
