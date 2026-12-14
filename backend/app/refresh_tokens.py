import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from app.config import settings
from app.jwt_utils import REFRESH_TOKEN_TYPE, verify_token_signature
from app.models import AccessTokenRecord, RefreshToken, RefreshTokenFamily

logger = logging.getLogger(__name__)


class InvalidRefreshTokenError(Exception):
    """Raised when a refresh token is unknown, malformed, expired or revoked."""


class RefreshTokenReplayError(Exception):
    """Raised when an already-rotated (replayed) refresh token is presented."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime) -> datetime:
    """SQLite may return naive datetimes; normalize to aware UTC for comparisons."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def hash_token(raw_token: str) -> str:
    """SHA-256 digest of the raw token. Only this digest is stored."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_refresh_token() -> str:
    """Cryptographically secure random refresh token (URL-safe, 64 bytes of entropy)."""
    return secrets.token_urlsafe(64)


def refresh_token_ttl() -> timedelta:
    return timedelta(seconds=settings.jwt_refresh_token_expiry)


def create_token_family(
    db: Session,
    user_id: int,
    company_id: Optional[int] = None,
    sid: Optional[str] = None,
) -> RefreshTokenFamily:
    """Creates an authentication session (token family) bound to a company."""
    family = RefreshTokenFamily(
        user_id=user_id,
        company_id=company_id,
        sid=sid or uuid.uuid4().hex,
    )
    db.add(family)
    db.flush()
    return family


def issue_refresh_token(
    db: Session,
    user_id: int,
    company_id: Optional[int] = None,
    sid: Optional[str] = None,
    commit: bool = True,
) -> str:
    """
    Issues a new refresh token (with its own session/family) for the given user.
    Returns the raw token (only shown once).
    """
    family = create_token_family(db, user_id, company_id=company_id, sid=sid)
    raw = generate_refresh_token()
    token = RefreshToken(
        token_hash=hash_token(raw),
        family_id=family.id,
        user_id=user_id,
        token_type=REFRESH_TOKEN_TYPE,
        revoked=False,
        expires_at=utcnow() + refresh_token_ttl(),
    )
    db.add(token)
    if commit:
        db.commit()
    else:
        db.flush()
    return raw


def get_refresh_token_by_raw(db: Session, raw_token: str) -> Optional[RefreshToken]:
    digest = hash_token(raw_token)
    return db.query(RefreshToken).filter(RefreshToken.token_hash == digest).first()


def get_family(db: Session, family_id: int) -> Optional[RefreshTokenFamily]:
    return db.query(RefreshTokenFamily).filter(RefreshTokenFamily.id == family_id).first()


def is_token_usable(row: Optional[RefreshToken]) -> bool:
    """A token is usable if it exists, is a refresh token, not revoked and not expired."""
    if row is None or row.revoked:
        return False
    if row.token_type != REFRESH_TOKEN_TYPE:
        return False
    if row.expires_at is not None and as_utc(row.expires_at) <= utcnow():
        return False
    return True


def revoke_family(db: Session, family_id: int, commit: bool = True) -> None:
    """Revokes the entire token family (all its tokens) and stamps the family."""
    family = db.query(RefreshTokenFamily).filter(RefreshTokenFamily.id == family_id).first()
    if family is not None and family.revoked_at is None:
        family.revoked_at = utcnow()
    db.query(RefreshToken).filter(RefreshToken.family_id == family_id).update(
        {"revoked": True}
    )
    if commit:
        db.commit()


def revoke_user_tokens(db: Session, user_id: int, commit: bool = True) -> None:
    """Revokes every token family belonging to the user (logout)."""
    families = db.query(RefreshTokenFamily).filter(
        RefreshTokenFamily.user_id == user_id
    ).all()
    for family in families:
        revoke_family(db, family.id, commit=False)
    if commit:
        db.commit()


def begin_rotation(db: Session, row: RefreshToken) -> str:
    """
    Atomically revoke the presented token and create its replacement, without
    committing. The caller owns the transaction and must commit or roll back.

    This ordering lets the endpoint validate the session/company context
    *before* a replacement token is persisted, so a rejected refresh cannot
    leave an orphaned, unreachable token behind.
    """
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == row.token_hash, RefreshToken.revoked.is_(False))
        .values(revoked=True)
    )
    if result.rowcount != 1:
        raise RefreshTokenReplayError(
            "Refresh token has already been rotated; possible replay detected."
        )

    new_raw = generate_refresh_token()
    new_token = RefreshToken(
        token_hash=hash_token(new_raw),
        family_id=row.family_id,
        user_id=row.user_id,
        token_type=REFRESH_TOKEN_TYPE,
        revoked=False,
        expires_at=utcnow() + refresh_token_ttl(),
    )
    db.add(new_token)
    db.flush()
    return new_raw


def rotate_refresh_token(db: Session, raw_token: str, commit: bool = True) -> str:
    """
    Rotates a refresh token:
      - the presented token is invalidated (revoked) atomically
      - a new refresh token is issued in the same token family
    Replaying an already-rotated token raises RefreshTokenReplayError and
    revokes the whole token family (reuse detection).
    """
    row = get_refresh_token_by_raw(db, raw_token)
    if row is None:
        raise InvalidRefreshTokenError("Unknown refresh token.")

    if row.token_type != REFRESH_TOKEN_TYPE:
        revoke_family(db, row.family_id)
        raise InvalidRefreshTokenError("Not a refresh token.")

    if row.revoked:
        # Already rotated/revoked -> reuse of a rotated token.
        revoke_family(db, row.family_id)
        raise RefreshTokenReplayError(
            "Refresh token has already been rotated; possible replay detected."
        )

    if not is_token_usable(row):
        revoke_family(db, row.family_id)
        if row.expires_at is not None and as_utc(row.expires_at) <= utcnow():
            raise InvalidRefreshTokenError("Refresh token has expired.")
        raise InvalidRefreshTokenError("Refresh token is not usable.")

    try:
        new_raw = begin_rotation(db, row)
    except RefreshTokenReplayError:
        db.rollback()
        revoke_family(db, row.family_id)
        raise
    except Exception:
        # Never leave a partially rotated token in the caller's transaction.
        db.rollback()
        raise

    if commit:
        db.commit()
    return new_raw


def register_access_token(
    db: Session,
    access_token: str,
    user_id: Optional[int] = None,
    session_id: Optional[str] = None,
    commit: bool = True,
) -> AccessTokenRecord:
    """Stores an access token's jti (and expiry) in the revocation registry."""
    claims = verify_token_signature(access_token)
    if user_id is None:
        user_id = int(claims["sub"])
    exp = claims["exp"]
    if isinstance(exp, (int, float)):
        exp_dt = datetime.fromtimestamp(exp, tz=timezone.utc)
    else:
        exp_dt = exp
    record = AccessTokenRecord(
        token_id=claims["jti"],
        user_id=user_id,
        session_id=session_id,
        revoked=False,
        expires_at=exp_dt,
    )
    db.add(record)
    if commit:
        db.commit()
    else:
        db.flush()
    return record


def revoke_access_token(db: Session, access_token: str) -> bool:
    """Revokes a single access token by its JWT (verifies signature first)."""
    claims = verify_token_signature(access_token)
    record = db.query(AccessTokenRecord).filter(
        AccessTokenRecord.token_id == claims["jti"]
    ).first()
    if record is None:
        return False
    record.revoked = True
    db.commit()
    return True


def revoke_access_tokens_for_user(db: Session, user_id: int, commit: bool = True) -> int:
    """Revokes all access token records for a user. Returns number revoked."""
    records = db.query(AccessTokenRecord).filter(
        AccessTokenRecord.user_id == user_id,
        AccessTokenRecord.revoked.is_(False),
    ).all()
    for record in records:
        record.revoked = True
    if commit:
        db.commit()
    return len(records)


def revoke_access_tokens_for_session(
    db: Session, session_id: str, commit: bool = True
) -> int:
    """Revokes all access-token records bound to one authentication session."""
    records = db.query(AccessTokenRecord).filter(
        AccessTokenRecord.session_id == session_id,
        AccessTokenRecord.revoked.is_(False),
    ).all()
    for record in records:
        record.revoked = True
    if commit:
        db.commit()
    return len(records)


def delete_expired_access_tokens(db: Session, commit: bool = True) -> int:
    """Removes expired access-token registry rows (bounded, value-level cleanup)."""
    result = db.execute(
        delete(AccessTokenRecord).where(AccessTokenRecord.expires_at < utcnow())
    )
    if commit:
        db.commit()
    return result.rowcount or 0


def get_access_token_record(db: Session, token_id: str) -> Optional[AccessTokenRecord]:
    return db.query(AccessTokenRecord).filter(
        AccessTokenRecord.token_id == token_id
    ).first()
