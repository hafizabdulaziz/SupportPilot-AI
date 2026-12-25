"""Customer sessions, fully separate from company-staff sessions.

Customer tokens carry ``ptype=customer`` and a customer session id. They are
never registered in the staff access-token registry or refresh-token family
tables, and the staff authentication dependency never accepts them. Customer
access is therefore incapable of granting company-workspace privileges.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from app import jwt_utils
from app.config import settings
from app.models import (
    CustomerAccessToken,
    CustomerAccount,
    CustomerRefreshToken,
    CustomerSession,
)

CUSTOMER_PRINCIPAL = "customer"


class CustomerAuthError(Exception):
    """Safe customer authentication failure (never contains token values)."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class CustomerTokens:
    access_token: str
    refresh_token: str


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash_refresh(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _register_access_token(
    db, account: CustomerAccount, session_id: str
) -> str:
    token = jwt_utils.create_access_token(
        subject=account.id,
        extra_claims={"ptype": CUSTOMER_PRINCIPAL, "csid": session_id},
    )
    # Internal minting path: cryptographic verification only, no registry check.
    claims = jwt_utils.verify_token_signature(token)
    expires_at: Optional[datetime] = None
    exp = claims.get("exp")
    if isinstance(exp, (int, float)):
        expires_at = datetime.fromtimestamp(exp, tz=timezone.utc).replace(tzinfo=None)
    db.add(
        CustomerAccessToken(
            token_id=claims["jti"],
            customer_account_id=account.id,
            session_id=session_id,
            revoked=False,
            expires_at=expires_at,
        )
    )
    return token


def _new_refresh_row(account: CustomerAccount, session_id: str) -> tuple[str, CustomerRefreshToken]:
    raw = secrets.token_urlsafe(48)
    row = CustomerRefreshToken(
        token_hash=_hash_refresh(raw),
        session_id=session_id,
        customer_account_id=account.id,
        revoked=False,
        expires_at=utcnow() + timedelta(seconds=settings.jwt_refresh_token_expiry),
    )
    return raw, row


def create_session(db, account: CustomerAccount) -> CustomerTokens:
    session_id = uuid.uuid4().hex
    db.add(CustomerSession(customer_account_id=account.id, sid=session_id))
    db.flush()
    access = _register_access_token(db, account, session_id)
    raw_refresh, refresh_row = _new_refresh_row(account, session_id)
    db.add(refresh_row)
    db.commit()
    return CustomerTokens(access_token=access, refresh_token=raw_refresh)


def authenticate_access_token(db, token: str) -> dict:
    """Verifies a customer access token and its server-side session state."""
    try:
        claims = jwt_utils.verify_token_signature(token)
    except jwt_utils.InvalidTokenError:
        raise CustomerAuthError("Your session is not valid. Please sign in again.")
    except jwt_utils.JWTConfigurationError:
        raise CustomerAuthError(
            "Authentication is temporarily unavailable.", status_code=503
        )

    if claims.get("ptype") != CUSTOMER_PRINCIPAL:
        # Staff tokens (or any other principal) are never customer tokens.
        raise CustomerAuthError("Your session is not valid. Please sign in again.")
    session_id = claims.get("csid")
    if not isinstance(session_id, str) or not session_id:
        raise CustomerAuthError("Your session is not valid. Please sign in again.")
    try:
        account_id = int(claims["sub"])
    except (KeyError, TypeError, ValueError):
        raise CustomerAuthError("Your session is not valid. Please sign in again.")

    record = (
        db.query(CustomerAccessToken)
        .filter(CustomerAccessToken.token_id == claims["jti"])
        .first()
    )
    if (
        record is None
        or record.revoked
        or record.customer_account_id != account_id
        or record.session_id != session_id
    ):
        raise CustomerAuthError("Your session is not valid. Please sign in again.")

    session = db.query(CustomerSession).filter(CustomerSession.sid == session_id).first()
    if (
        session is None
        or session.revoked_at is not None
        or session.customer_account_id != account_id
    ):
        raise CustomerAuthError("Your session is no longer valid. Please sign in again.")

    account = db.query(CustomerAccount).filter(CustomerAccount.id == account_id).first()
    if account is None or not account.is_active or account.email_verified_at is None:
        raise CustomerAuthError("Your account is not active. Please sign in again.")

    return {"account": account, "session": session, "claims": claims}


def _revoke_session(db, session: CustomerSession) -> None:
    now = utcnow()
    session.revoked_at = session.revoked_at or now
    db.query(CustomerRefreshToken).filter(
        CustomerRefreshToken.session_id == session.sid,
        CustomerRefreshToken.revoked.is_(False),
    ).update({CustomerRefreshToken.revoked: True}, synchronize_session=False)
    db.query(CustomerAccessToken).filter(
        CustomerAccessToken.session_id == session.sid,
        CustomerAccessToken.revoked.is_(False),
    ).update({CustomerAccessToken.revoked: True}, synchronize_session=False)


def rotate_refresh_token(db, raw_refresh: str) -> CustomerTokens:
    """Rotates a customer refresh token; a reused token revokes the session."""
    if not raw_refresh:
        raise CustomerAuthError("Refresh token required.")
    row = (
        db.query(CustomerRefreshToken)
        .filter(CustomerRefreshToken.token_hash == _hash_refresh(raw_refresh))
        .first()
    )
    if row is None:
        raise CustomerAuthError("Invalid refresh token.")
    session = db.query(CustomerSession).filter(CustomerSession.sid == row.session_id).first()
    if row.revoked:
        # Reuse of a rotated token indicates theft: kill the whole session.
        if session is not None:
            _revoke_session(db, session)
            db.commit()
        raise CustomerAuthError("Your session has ended. Please sign in again.")
    if row.expires_at <= utcnow() or session is None or session.revoked_at is not None:
        raise CustomerAuthError("Your session has expired. Please sign in again.")
    account = (
        db.query(CustomerAccount)
        .filter(CustomerAccount.id == row.customer_account_id)
        .first()
    )
    if (
        account is None
        or not account.is_active
        or account.email_verified_at is None
    ):
        raise CustomerAuthError("Your account is not active. Please sign in again.")

    row.revoked = True
    access = _register_access_token(db, account, session.sid)
    new_raw, new_row = _new_refresh_row(account, session.sid)
    db.add(new_row)
    db.commit()
    return CustomerTokens(access_token=access, refresh_token=new_raw)


def revoke_other_sessions(db, account_id: int, keep_session_id: str) -> int:
    """Revokes every active session for an account except the current one.

    Used after a password change so other browsers must sign in again.
    """
    sessions = (
        db.query(CustomerSession)
        .filter(
            CustomerSession.customer_account_id == account_id,
            CustomerSession.revoked_at.is_(None),
            CustomerSession.sid != keep_session_id,
        )
        .all()
    )
    for session in sessions:
        _revoke_session(db, session)
    if sessions:
        db.commit()
    return len(sessions)


def list_active_sessions(db, account_id: int) -> list[CustomerSession]:
    """Returns the account's non-revoked sessions, newest first."""
    return (
        db.query(CustomerSession)
        .filter(
            CustomerSession.customer_account_id == account_id,
            CustomerSession.revoked_at.is_(None),
        )
        .order_by(CustomerSession.created_at.desc(), CustomerSession.id.desc())
        .all()
    )


def revoke_session_by_id(
    db, account_id: int, session_row_id: int, current_sid: str
) -> int:
    """Revokes one non-current session owned by the signed-in account."""
    session = (
        db.query(CustomerSession)
        .filter(
            CustomerSession.id == session_row_id,
            CustomerSession.customer_account_id == account_id,
        )
        .first()
    )
    if session is None or session.revoked_at is not None:
        raise CustomerAuthError("Session not found.", status_code=404)
    if session.sid == current_sid:
        raise CustomerAuthError(
            "Use sign out to end your current session.", status_code=400
        )
    _revoke_session(db, session)
    db.commit()
    return 1


def account_activity(db, account: CustomerAccount, current_sid: str) -> list[dict]:
    """Safe account activity derived from persisted account/session rows.

    No IP addresses, user agents, tokens or passwords are recorded or returned.
    """
    events: list[dict] = []
    if account.created_at is not None:
        events.append(
            {
                "id": f"account-created-{account.id}",
                "kind": "account_created",
                "label": "Account created",
                "detail": "Customer account registered.",
                "created_at": account.created_at,
            }
        )
    if account.email_verified_at is not None:
        events.append(
            {
                "id": f"email-verified-{account.id}",
                "kind": "email_verified",
                "label": "Email address verified",
                "detail": account.email,
                "created_at": account.email_verified_at,
            }
        )
    sessions = (
        db.query(CustomerSession)
        .filter(CustomerSession.customer_account_id == account.id)
        .order_by(CustomerSession.created_at.desc(), CustomerSession.id.desc())
        .limit(20)
        .all()
    )
    for session in sessions:
        if session.created_at is not None:
            events.append(
                {
                    "id": f"session-in-{session.id}",
                    "kind": "signed_in",
                    "label": "Signed in",
                    "detail": (
                        "Current session"
                        if session.sid == current_sid
                        else "Active session"
                        if session.revoked_at is None
                        else "Past session"
                    ),
                    "created_at": session.created_at,
                }
            )
        if session.revoked_at is not None:
            events.append(
                {
                    "id": f"session-out-{session.id}",
                    "kind": "signed_out",
                    "label": "Session ended",
                    "detail": "Session signed out or revoked.",
                    "created_at": session.revoked_at,
                }
            )
    events.sort(key=lambda event: event["created_at"], reverse=True)
    return events[:25]


def _session_from_refresh(db, raw_refresh: Optional[str]) -> Optional[CustomerSession]:
    if not raw_refresh:
        return None
    row = (
        db.query(CustomerRefreshToken)
        .filter(CustomerRefreshToken.token_hash == _hash_refresh(raw_refresh))
        .first()
    )
    if row is None:
        return None
    return (
        db.query(CustomerSession)
        .filter(CustomerSession.sid == row.session_id)
        .first()
    )


def _session_from_access_token(db, token: Optional[str]) -> Optional[CustomerSession]:
    """Best-effort session lookup for logout; invalid/expired tokens are ignored."""
    if not token:
        return None
    try:
        claims = jwt_utils.verify_token_signature(token)
    except (jwt_utils.InvalidTokenError, jwt_utils.JWTConfigurationError):
        return None
    if claims.get("ptype") != CUSTOMER_PRINCIPAL:
        return None
    jti = claims.get("jti")
    session_id = claims.get("csid")
    if not isinstance(jti, str) or not jti or not isinstance(session_id, str):
        return None
    record = (
        db.query(CustomerAccessToken)
        .filter(CustomerAccessToken.token_id == jti)
        .first()
    )
    if record is None or record.session_id != session_id:
        return None
    return (
        db.query(CustomerSession)
        .filter(CustomerSession.sid == session_id)
        .first()
    )


def logout_customer(
    db, raw_refresh: Optional[str], *, access_token: Optional[str] = None
) -> None:
    """Revokes sessions identified by the refresh cookie and/or bearer token.

    Idempotent and non-disclosing: unknown/expired credentials simply succeed
    so the caller can always clear the browser cookie.
    """
    revoked_sids: set[str] = set()
    for session in (
        _session_from_refresh(db, raw_refresh),
        _session_from_access_token(db, access_token),
    ):
        if session is not None and session.sid not in revoked_sids:
            _revoke_session(db, session)
            revoked_sids.add(session.sid)
    if revoked_sids:
        db.commit()
    db.query(CustomerAccessToken).filter(
        CustomerAccessToken.expires_at.isnot(None),
        CustomerAccessToken.expires_at <= utcnow(),
    ).delete(synchronize_session=False)
    db.commit()
