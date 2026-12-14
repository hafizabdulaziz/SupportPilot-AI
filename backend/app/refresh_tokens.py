import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import settings
from app.jwt_utils import verify_access_token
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


def create_token_family(db: Session, user_id: int) -> RefreshTokenFamily:
    family = RefreshTokenFamily(user_id=user_id)
    db.add(family)
    db.flush()
    return family


def issue_refresh_token(db: Session, user_id: int) -> str:
    """
    Issues a new refresh token (with its own token family) for the given user.
    Returns the raw token (only shown once).
    """
    family = create_token_family(db, user_id)
    raw = generate_refresh_token()
    token = RefreshToken(
        token_hash=hash_token(raw),
        family_id=family.id,
        user_id=user_id,
        token_type="refresh",
        revoked=False,
        expires_at=utcnow() + refresh_token_ttl(),
    )
    db.add(token)
    db.commit()
    return raw


def get_refresh_token_by_raw(db: Session, raw_token: str) -> Optional[RefreshToken]:
    digest = hash_token(raw_token)
    return db.query(RefreshToken).filter(RefreshToken.token_hash == digest).first()


def is_token_usable(row: Optional[RefreshToken]) -> bool:
    """A token is usable if it exists, not revoked and has not expired."""
    if row is None or row.revoked:
        return False
    if row.expires_at is not None and as_utc(row.expires_at) <= utcnow():
        return False
    return True


def revoke_family(db: Session, family_id: int) -> None:
    """Revokes the entire token family (all its tokens) and stamps the family."""
    family = db.query(RefreshTokenFamily).filter(RefreshTokenFamily.id == family_id).first()
    if family is not None and family.revoked_at is None:
        family.revoked_at = utcnow()
    db.query(RefreshToken).filter(RefreshToken.family_id == family_id).update(
        {"revoked": True}
    )
    db.commit()


def revoke_user_tokens(db: Session, user_id: int) -> None:
    """Revokes every token family belonging to the user (logout)."""
    families = db.query(RefreshTokenFamily).filter(
        RefreshTokenFamily.user_id == user_id
    ).all()
    for family in families:
        revoke_family(db, family.id)


def rotate_refresh_token(db: Session, raw_token: str) -> str:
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

    if row.revoked:
        # Already rotated/revoked -> reuse of a rotated token.
        revoke_family(db, row.family_id)
        raise RefreshTokenReplayError(
            "Refresh token has already been rotated; possible replay detected."
        )

    if not is_token_usable(row):
        if row.expires_at is not None and as_utc(row.expires_at) <= utcnow():
            raise InvalidRefreshTokenError("Refresh token has expired.")
        raise InvalidRefreshTokenError("Refresh token is not usable.")

    # Atomically revoke the presented token. rowcount != 1 means another
    # concurrent request already rotated (or revoked) this token -> replay.
    result = db.execute(
        update(RefreshToken)
        .where(RefreshToken.token_hash == row.token_hash, RefreshToken.revoked.is_(False))
        .values(revoked=True)
    )
    if result.rowcount != 1:
        revoke_family(db, row.family_id)
        raise RefreshTokenReplayError(
            "Refresh token has already been rotated; possible replay detected."
        )

    # Issue the replacement refresh token in the same family.
    new_raw = generate_refresh_token()
    new_token = RefreshToken(
        token_hash=hash_token(new_raw),
        family_id=row.family_id,
        user_id=row.user_id,
        token_type="refresh",
        revoked=False,
        expires_at=utcnow() + refresh_token_ttl(),
    )
    db.add(new_token)
    db.commit()
    return new_raw


def register_access_token(db: Session, access_token: str, user_id: Optional[int] = None) -> AccessTokenRecord:
    """Stores an access token's jti (and expiry) in the revocation registry."""
    claims = verify_access_token(access_token)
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
        revoked=False,
        expires_at=exp_dt,
    )
    db.add(record)
    db.commit()
    return record


def revoke_access_token(db: Session, access_token: str) -> bool:
    """Revokes a single access token by its JWT (verifies signature first)."""
    claims = verify_access_token(access_token)
    record = db.query(AccessTokenRecord).filter(
        AccessTokenRecord.token_id == claims["jti"]
    ).first()
    if record is None:
        return False
    record.revoked = True
    db.commit()
    return True


def revoke_access_tokens_for_user(db: Session, user_id: int) -> int:
    """Revokes all access token records for a user. Returns number revoked."""
    records = db.query(AccessTokenRecord).filter(
        AccessTokenRecord.user_id == user_id,
        AccessTokenRecord.revoked.is_(False),
    ).all()
    for record in records:
        record.revoked = True
    db.commit()
    return len(records)


def get_access_token_record(db: Session, token_id: str) -> Optional[AccessTokenRecord]:
    return db.query(AccessTokenRecord).filter(
        AccessTokenRecord.token_id == token_id
    ).first()
