import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Security, status
from slowapi import Limiter
from slowapi.util import get_remote_address
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import jwt_utils
from app.config import settings
from app.database import get_db
from app.membership import MembershipError, resolve_company_membership
from app.models import CompanyMembership, User
from app.refresh_tokens import (
    InvalidRefreshTokenError,
    RefreshTokenReplayError,
    get_refresh_token_by_raw,
    issue_refresh_token,
    register_access_token,
    revoke_access_tokens_for_user,
    revoke_user_tokens,
    rotate_refresh_token,
)
from app.security import verify_password
from app.schemas import (
    AuthMeResponse,
    CompanyMembershipOut,
    LoginRequest,
    LoginResponse,
    RefreshResponse,
    SwitchCompanyRequest,
)

logger = logging.getLogger(__name__)

# Dedicated limiter for sensitive auth endpoints (login/refresh/logout).
auth_limiter = Limiter(key_func=get_remote_address)

router = APIRouter()

bearer_scheme = HTTPBearer(auto_error=False, scheme_name="Bearer")


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------

def get_bearer_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
) -> str:
    """Extracts the Bearer token from the Authorization header."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated.")
    return credentials.credentials


def _require_csrf(request: Request) -> None:
    """
    CSRF protection for cookie-authenticated state changes.
    If an Origin header is present it must match the configured allowed origins.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return
    allowed = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origin not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin not allowed.")


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    """Sets the refresh token cookie: HttpOnly, path=/, configurable Secure/SameSite."""
    response.set_cookie(
        key=settings.refresh_token_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_same_site,
        path="/",
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.set_cookie(
        key=settings.refresh_token_cookie_name,
        value="",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_same_site,
        path="/",
        max_age=0,
    )


def get_auth_context(
    db: Session = Depends(get_db),
    token: str = Depends(get_bearer_token),
) -> dict:
    """
    Authenticates an access token and validates the token's company context:
      - signature/expiry/type/revocation checks (verify_access_token with db)
      - user must be active
      - token's `cid` claim must match an active membership of that user
      - company must be active
    """
    try:
        claims = jwt_utils.verify_access_token(token, db=db)
    except jwt_utils.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token.")

    cid = claims.get("cid")
    if cid is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Access token has no company context.")

    user_id = int(claims["sub"])
    try:
        user, membership, company = resolve_company_membership(db, user_id, company_id=int(cid))
    except MembershipError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access token context is not valid.")

    return {"user": user, "membership": membership, "company": company, "claims": claims}


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/api/auth/login", response_model=LoginResponse)
@auth_limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def login(request: Request, response: Response, payload: LoginRequest, db: Session = Depends(get_db)):
    """
    Authenticates a user with email + password (Argon2id verification).
    Issues an access token (with company context cid) and a refresh token
    (set as HttpOnly cookie). Never returns the refresh token in the body.
    """
    email = payload.email.strip().lower()
    user = db.query(User).filter(func.lower(User.email) == email).first()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")

    try:
        # Requires at least one active membership; also validates user is active.
        user, membership, company = resolve_company_membership(db, user.id)
    except MembershipError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User has no active company membership.")

    access_token = jwt_utils.create_access_token(
        subject=user.id,
        extra_claims={"cid": company.id},
    )
    register_access_token(db, access_token, user_id=user.id)

    refresh_raw = issue_refresh_token(db, user.id)
    _set_refresh_cookie(response, refresh_raw)

    return LoginResponse(access_token=access_token, company_id=company.id)


@router.post("/api/auth/refresh", response_model=RefreshResponse)
@auth_limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    """Rotates the refresh token (HttpOnly cookie) and issues a new access token."""
    _require_csrf(request)

    raw = request.cookies.get(settings.refresh_token_cookie_name)
    if not raw:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token required.")

    try:
        new_raw = rotate_refresh_token(db, raw)
    except (InvalidRefreshTokenError, RefreshTokenReplayError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    row = get_refresh_token_by_raw(db, new_raw)
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    try:
        # Re-validate user, active membership and active company context.
        user, membership, company = resolve_company_membership(db, row.user_id)
    except MembershipError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account context invalid.")

    access_token = jwt_utils.create_access_token(
        subject=row.user_id,
        extra_claims={"cid": company.id},
    )
    register_access_token(db, access_token, user_id=row.user_id)

    _set_refresh_cookie(response, new_raw)
    return RefreshResponse(access_token=access_token, company_id=company.id)


@router.post("/api/auth/logout")
@auth_limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def logout(
    request: Request,
    response: Response,
    token: str = Depends(get_bearer_token),
    db: Session = Depends(get_db),
):
    """
    Revokes all refresh-token families and access-token records for the
    token's user, and clears the refresh token cookie.
    Idempotent: can be called repeatedly with the same (already revoked) token.
    """
    # Verify signature/claims only (no revocation check) so logout is idempotent.
    try:
        claims = jwt_utils.verify_access_token(token)
    except jwt_utils.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid access token.")

    user_id = int(claims["sub"])
    revoke_user_tokens(db, user_id)
    revoke_access_tokens_for_user(db, user_id)
    _clear_refresh_cookie(response)
    return {"success": True}


@router.get("/api/auth/me", response_model=AuthMeResponse)
def me(context: dict = Depends(get_auth_context), db: Session = Depends(get_db)):
    """Returns the current user's safe profile with their memberships."""
    user = context["user"]
    membership = context["membership"]
    company = context["company"]

    memberships = db.query(CompanyMembership).filter(
        CompanyMembership.user_id == user.id
    ).all()

    return AuthMeResponse(
        user_id=user.id,
        email=user.email,
        company_id=company.id,
        company_name=company.name,
        role=membership.role,
        memberships=[
            CompanyMembershipOut(
                id=m.id,
                user_id=m.user_id,
                company_id=m.company_id,
                role=m.role,
                status=m.status,
            )
            for m in memberships
        ],
    )


@router.post("/api/auth/switch-company", response_model=LoginResponse)
@auth_limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def switch_company(
    request: Request,
    payload: SwitchCompanyRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """
    Switches the access-token company context to a company for which the
    current user has an active membership. The target company must be active.
    Client-supplied company_id is never trusted without membership verification.
    """
    user = context["user"]

    try:
        user, membership, company = resolve_company_membership(db, user.id, company_id=payload.company_id)
    except MembershipError:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="No active membership for the requested company.")

    access_token = jwt_utils.create_access_token(
        subject=user.id,
        extra_claims={"cid": company.id},
    )
    register_access_token(db, access_token, user_id=user.id)

    return LoginResponse(access_token=access_token, company_id=company.id)
