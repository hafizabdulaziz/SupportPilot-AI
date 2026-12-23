import hashlib
import logging
import threading
import time
import uuid
from collections import deque
from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request, Response, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func
from sqlalchemy.orm import Session

from app import jwt_utils
from app.company_access import (
    CompanyAccessError,
    require_company_access_code,
    resolve_login_membership,
)
from app.config import settings
from app.database import get_db
from app.limiter import limiter
from app.membership import MembershipError, resolve_company_membership
from app.models import Company, CompanyMembership, RefreshTokenFamily, User
from app.refresh_tokens import (
    InvalidRefreshTokenError,
    RefreshTokenReplayError,
    begin_rotation,
    delete_expired_access_tokens,
    get_refresh_token_by_raw,
    is_token_usable,
    issue_refresh_token,
    register_access_token,
    revoke_access_tokens_for_session,
    revoke_access_tokens_for_user,
    revoke_family,
    revoke_user_tokens,
)
from app.security import hash_password, verify_password
from app.schemas import (
    AuthMeResponse,
    CompanyMembershipOut,
    LoginRequest,
    LoginResponse,
    RefreshResponse,
    SwitchCompanyRequest,
)

logger = logging.getLogger(__name__)

# The whole application shares one limiter (app.state.limiter == this object).
# Kept as an alias for backwards-compatible test helpers.
auth_limiter = limiter

router = APIRouter()

bearer_scheme = HTTPBearer(auto_error=False, scheme_name="Bearer")

# Precomputed Argon2id hash used to equalize login timing for unknown emails.
# This is not a credential: it is never accepted as a password for any user.
_DUMMY_PASSWORD_HASH = hash_password(uuid.uuid4().hex)

# In-memory per-account login throttle. This is intentionally a *secondary*
# control: IP-based slowapi limits remain the primary limiter, and multi-worker
# deployments must configure a shared rate-limit storage backend.
_login_attempts: dict[str, deque] = {}
_login_attempts_lock = threading.Lock()
_LOGIN_WINDOW_SECONDS = 60.0
_MAX_TRACKED_ACCOUNTS = 10000


# ---------------------------------------------------------------------------
# Dependencies and helpers
# ---------------------------------------------------------------------------

def get_bearer_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
) -> str:
    """Extracts the Bearer token from the Authorization header."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise _unauthorized("Not authenticated.")
    return credentials.credentials


def _unauthorized(detail: str = "Invalid access token.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _service_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Authentication temporarily unavailable.",
    )


def _require_csrf(request: Request, *, required: bool) -> None:
    """Origin validation for state-changing authentication requests.

    Policy:
      * ``/refresh`` is authenticated by a cookie, so an Origin header is
        *required* and must match the configured allow-list.
      * ``/login``, ``/logout`` and ``/switch-company`` are bearer/credential
        based; an Origin header is validated when present but not required
        when absent (non-browser clients cannot be CSRF'd via bearer auth).

    Missing, malformed, ``null`` and disallowed origins are rejected whenever
    an Origin header is present. CORS is not treated as a substitute.
    """
    origin = request.headers.get("origin")
    if origin is None:
        if required:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Origin header required.",
            )
        return
    if origin == "null":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin not allowed.")
    parsed = urlparse(origin)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin not allowed.")
    if origin not in settings.allowed_origins():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin not allowed.")


def _cookie_name() -> str:
    if settings.is_production():
        return f"__Host-{settings.refresh_token_cookie_name}"
    return settings.refresh_token_cookie_name


def _cookie_kwargs() -> dict:
    # No Domain is set: host-only cookie. Path=/ is required for the
    # __Host- prefix used in production. Secure is enforced in production by
    # validate_startup_configuration().
    return {
        "httponly": True,
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_same_site,
        "path": "/",
    }


def _set_refresh_cookie(response: Response, raw_token: str) -> None:
    response.set_cookie(
        key=_cookie_name(),
        value=raw_token,
        max_age=settings.jwt_refresh_token_expiry,
        **_cookie_kwargs(),
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.set_cookie(
        key=_cookie_name(),
        value="",
        max_age=0,
        expires=0,
        **_cookie_kwargs(),
    )


def reset_login_throttle() -> None:
    """Test helper: clears the in-memory per-account login counters."""
    with _login_attempts_lock:
        _login_attempts.clear()


def _enforce_account_login_limit(email: str) -> None:
    limit = settings.login_account_rate_limit_per_minute
    if limit <= 0:
        return
    key = hashlib.sha256(email.encode("utf-8")).hexdigest()
    now = time.monotonic()
    with _login_attempts_lock:
        attempts = _login_attempts.get(key)
        if attempts is None:
            attempts = deque()
            _login_attempts[key] = attempts
        while attempts and attempts[0] <= now - _LOGIN_WINDOW_SECONDS:
            attempts.popleft()
        if len(attempts) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many login attempts. Please try again later.",
            )
        attempts.append(now)
        if len(_login_attempts) > _MAX_TRACKED_ACCOUNTS:
            # Opportunistically drop empty/stale buckets.
            for stale_key in list(_login_attempts)[:1000]:
                bucket = _login_attempts.get(stale_key)
                if bucket is None or not bucket or bucket[-1] <= now - _LOGIN_WINDOW_SECONDS:
                    _login_attempts.pop(stale_key, None)


def get_auth_context(
    db: Session = Depends(get_db),
    token: str = Depends(get_bearer_token),
) -> dict:
    """
    Authenticates an access token and validates its session and company context:
      - signature/expiry/type/issuer/audience checks;
      - the token MUST exist in the revocation registry and not be revoked;
      - the token's `sid` MUST identify a live authentication session;
      - the session user/company MUST match the token's `sub`/`cid`;
      - the user must be active, the membership active and the company active.
    """
    try:
        claims = jwt_utils.verify_access_token(token, db=db)
    except jwt_utils.JWTConfigurationError:
        raise _service_unavailable()
    except jwt_utils.InvalidTokenError:
        raise _unauthorized()

    sid = claims.get("sid")
    cid = claims.get("cid")
    if not isinstance(sid, str) or not sid or cid is None:
        raise _unauthorized("Invalid access token context.")
    try:
        user_id = int(claims["sub"])
        company_id = int(cid)
    except (TypeError, ValueError):
        raise _unauthorized("Invalid access token context.")

    family = db.query(RefreshTokenFamily).filter(RefreshTokenFamily.sid == sid).first()
    if (
        family is None
        or family.revoked_at is not None
        or family.user_id != user_id
        or family.company_id != company_id
    ):
        raise _unauthorized("Access token session is no longer valid.")

    try:
        user, membership, company = resolve_company_membership(
            db, user_id, company_id=company_id
        )
    except MembershipError:
        logger.warning(
            "auth.access.context_rejected user_id=%s company_id=%s",
            user_id,
            company_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access token context is not valid.",
        )

    return {
        "user": user,
        "membership": membership,
        "company": company,
        "session": family,
        "claims": claims,
    }


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post("/api/auth/login", response_model=LoginResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def login(request: Request, response: Response, payload: LoginRequest, db: Session = Depends(get_db)):
    """
    Authenticates a user with email + password (Argon2id verification).
    Issues an access token (with company context cid + session sid) and a
    refresh token (set as an HttpOnly cookie). Never returns the refresh token.
    """
    _require_csrf(request, required=False)
    email = payload.email.strip().lower()
    _enforce_account_login_limit(email)

    user = db.query(User).filter(func.lower(User.email) == email).first()
    if user is None:
        # Equalize timing with a real Argon2id verification.
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        logger.warning("auth.login.failed reason=unknown_user")
        raise _unauthorized("Invalid email or password.")
    if not verify_password(payload.password, user.hashed_password):
        logger.warning("auth.login.failed reason=invalid_password user_id=%s", user.id)
        raise _unauthorized("Invalid email or password.")
    if not user.is_active:
        logger.warning("auth.login.failed reason=inactive_user user_id=%s", user.id)
        raise _unauthorized("Invalid email or password.")

    try:
        # The company access code selects and authorizes the employee's
        # company; the chosen context is persisted on the new session below.
        membership, company = resolve_login_membership(
            db, user, payload.company_access_code
        )
    except CompanyAccessError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
            headers={"X-Company-Auth-Code": exc.code},
        )
    except MembershipError:
        logger.warning("auth.login.failed reason=no_active_membership user_id=%s", user.id)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User has no active company membership.",
        )

    sid = uuid.uuid4().hex
    try:
        access_token = jwt_utils.create_access_token(
            subject=user.id,
            extra_claims={"cid": company.id, "sid": sid},
        )
        register_access_token(
            db, access_token, user_id=user.id, session_id=sid, commit=False
        )
        refresh_raw = issue_refresh_token(
            db, user.id, company_id=company.id, sid=sid, commit=False
        )
        delete_expired_access_tokens(db, commit=False)
        db.commit()
    except jwt_utils.JWTConfigurationError:
        db.rollback()
        logger.error("auth.login.failed reason=missing_signing_configuration")
        raise _service_unavailable()
    except Exception:
        db.rollback()
        logger.exception("auth.login.failed reason=token_issue_error user_id=%s", user.id)
        raise _service_unavailable()

    _set_refresh_cookie(response, refresh_raw)
    logger.info("auth.login.succeeded user_id=%s company_id=%s", user.id, company.id)
    return LoginResponse(access_token=access_token, company_id=company.id)


@router.post("/api/auth/refresh", response_model=RefreshResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    """
    Rotates the refresh token (HttpOnly cookie) and issues a new access token.

    The session/company context is validated BEFORE any replacement token is
    persisted, and the rotation is committed together with the new access-token
    registry row. An invalid context revokes the session (fail closed) without
    leaving an orphaned replacement token.
    """
    _require_csrf(request, required=True)

    raw = request.cookies.get(_cookie_name())
    if not raw:
        _clear_refresh_cookie(response)
        raise _unauthorized("Refresh token required.")

    row = get_refresh_token_by_raw(db, raw)
    if row is None:
        _clear_refresh_cookie(response)
        raise _unauthorized("Invalid refresh token.")

    family = db.query(RefreshTokenFamily).filter(
        RefreshTokenFamily.id == row.family_id
    ).first()
    if (
        row.token_type != "refresh"
        or family is None
        or not family.sid
        or family.company_id is None
        or family.revoked_at is not None
    ):
        if family is not None:
            revoke_family(db, family.id)
        logger.warning("auth.refresh.invalid_session user_id=%s", row.user_id)
        _clear_refresh_cookie(response)
        raise _unauthorized("Invalid refresh token.")

    if row.revoked:
        revoke_family(db, row.family_id)
        logger.warning(
            "auth.refresh.replay_detected user_id=%s family_id=%s",
            row.user_id,
            row.family_id,
        )
        _clear_refresh_cookie(response)
        raise _unauthorized("Invalid refresh token.")

    if not is_token_usable(row):
        revoke_family(db, row.family_id)
        logger.warning("auth.refresh.expired_or_unusable user_id=%s", row.user_id)
        _clear_refresh_cookie(response)
        raise _unauthorized("Invalid refresh token.")

    try:
        # Re-validate user, active membership and active company context using
        # the company persisted on the session (never an implicit first row).
        user, membership, company = resolve_company_membership(
            db, row.user_id, company_id=family.company_id
        )
    except MembershipError:
        revoke_family(db, family.id)
        logger.warning(
            "auth.refresh.context_invalid user_id=%s company_id=%s",
            row.user_id,
            family.company_id,
        )
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account context invalid.",
        )

    try:
        new_raw = begin_rotation(db, row)
        access_token = jwt_utils.create_access_token(
            subject=row.user_id,
            extra_claims={"cid": company.id, "sid": family.sid},
        )
        register_access_token(
            db,
            access_token,
            user_id=row.user_id,
            session_id=family.sid,
            commit=False,
        )
        db.commit()
    except RefreshTokenReplayError:
        db.rollback()
        revoke_family(db, family.id)
        logger.warning(
            "auth.refresh.replay_detected user_id=%s family_id=%s",
            row.user_id,
            family.id,
        )
        _clear_refresh_cookie(response)
        raise _unauthorized("Invalid refresh token.")
    except jwt_utils.JWTConfigurationError:
        db.rollback()
        logger.error("auth.refresh.failed reason=missing_signing_configuration")
        raise _service_unavailable()
    except Exception:
        db.rollback()
        logger.exception("auth.refresh.failed reason=rotation_error user_id=%s", row.user_id)
        raise _service_unavailable()

    _set_refresh_cookie(response, new_raw)
    logger.info(
        "auth.refresh.succeeded user_id=%s company_id=%s", row.user_id, company.id
    )
    return RefreshResponse(access_token=access_token, company_id=company.id)


@router.post("/api/auth/logout")
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def logout(
    request: Request,
    response: Response,
    token: str = Depends(get_bearer_token),
    db: Session = Depends(get_db),
):
    """
    Revokes all refresh-token sessions and access-token records for the token's
    user in a single transaction, and clears the refresh token cookie.

    Semantics: logout is a full-user logout (all devices/sessions). It is
    idempotent: signing out again with an already-revoked token succeeds.
    """
    _require_csrf(request, required=False)

    # Signature/claims only (no revocation check) so logout is idempotent.
    try:
        claims = jwt_utils.verify_token_signature(token)
    except jwt_utils.JWTConfigurationError:
        raise _service_unavailable()
    except jwt_utils.InvalidTokenError:
        raise _unauthorized()

    try:
        user_id = int(claims["sub"])
    except (TypeError, ValueError):
        raise _unauthorized()

    try:
        revoke_user_tokens(db, user_id, commit=False)
        revoke_access_tokens_for_user(db, user_id, commit=False)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("auth.logout.failed reason=revocation_error user_id=%s", user_id)
        raise _service_unavailable()

    _clear_refresh_cookie(response)
    logger.info("auth.logout.succeeded user_id=%s", user_id)
    return {"success": True}


@router.get("/api/auth/me", response_model=AuthMeResponse)
@limiter.limit(f"{settings.authenticated_rate_limit_per_minute}/minute")
def me(request: Request, context: dict = Depends(get_auth_context), db: Session = Depends(get_db)):
    """Returns the current user's safe profile with their memberships."""
    user = context["user"]
    membership = context["membership"]
    company = context["company"]

    membership_rows = (
        db.query(CompanyMembership, Company.name)
        .join(Company, CompanyMembership.company_id == Company.id)
        .filter(CompanyMembership.user_id == user.id)
        .order_by(CompanyMembership.id.asc())
        .all()
    )

    return AuthMeResponse(
        user_id=user.id,
        email=user.email,
        company_id=company.id,
        company_name=company.name,
        role=membership.role,
        display_name=user.display_name,
        has_avatar=bool(user.avatar_data),
        avatar_updated_at=user.avatar_updated_at,
        memberships=[
            CompanyMembershipOut(
                id=m.id,
                user_id=m.user_id,
                company_id=m.company_id,
                company_name=company_name,
                role=m.role,
                status=m.status,
            )
            for m, company_name in membership_rows
        ],
    )


@router.post("/api/auth/switch-company", response_model=LoginResponse)
@limiter.limit(f"{settings.auth_rate_limit_per_minute}/minute")
def switch_company(
    request: Request,
    payload: SwitchCompanyRequest,
    context: dict = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """
    Switches the authentication session's active company after verifying the
    target membership. The session's company context is updated atomically and
    previously issued access tokens for the superseded context are revoked, so
    they can no longer authenticate under this session.
    """
    _require_csrf(request, required=False)

    user = context["user"]
    family = context["session"]

    try:
        user, membership, company = resolve_company_membership(
            db, user.id, company_id=payload.company_id
        )
    except MembershipError:
        logger.warning(
            "auth.switch.rejected user_id=%s target_company_id=%s",
            user.id,
            payload.company_id,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active membership for the requested company.",
        )

    try:
        # Switching is a second entry point into a company: it must enforce the
        # same company access code as a fresh login.
        require_company_access_code(company, payload.company_access_code)
    except CompanyAccessError as exc:
        logger.warning(
            "auth.switch.rejected reason=company_code user_id=%s target_company_id=%s",
            user.id,
            company.id,
        )
        raise HTTPException(
            status_code=exc.status_code,
            detail=str(exc),
            headers={"X-Company-Auth-Code": exc.code},
        )

    if not family.sid:
        raise _unauthorized("Invalid access token context.")

    try:
        family.company_id = company.id
        revoke_access_tokens_for_session(db, family.sid, commit=False)
        access_token = jwt_utils.create_access_token(
            subject=user.id,
            extra_claims={"cid": company.id, "sid": family.sid},
        )
        register_access_token(
            db,
            access_token,
            user_id=user.id,
            session_id=family.sid,
            commit=False,
        )
        db.commit()
    except jwt_utils.JWTConfigurationError:
        db.rollback()
        logger.error("auth.switch.failed reason=missing_signing_configuration")
        raise _service_unavailable()
    except Exception:
        db.rollback()
        logger.exception("auth.switch.failed reason=session_update_error user_id=%s", user.id)
        raise _service_unavailable()

    logger.info(
        "auth.switch.succeeded user_id=%s company_id=%s", user.id, company.id
    )
    return LoginResponse(access_token=access_token, company_id=company.id)
