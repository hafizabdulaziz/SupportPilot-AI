"""Customer account registration, email verification and login.

OTP codes are generated with a CSPRNG, stored only as Argon2id hashes, expire,
are single-use, and are bounded by resend cooldowns and attempt limits. When
SMTP is not configured, registration fails honestly and is rolled back.
"""

from __future__ import annotations

import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from sqlalchemy import func

from app.config import settings
from app.mail.errors import EmailDeliveryError
from app.mail.service import email_service
from app.models import CustomerAccount, CustomerEmailVerification
from app.security import hash_password, verify_password

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Equalizes timing for unknown accounts without storing a real password.
_DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))


class CustomerAccountError(Exception):
    """Safe, user-facing customer account error."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if not value or len(value) > 254 or not _EMAIL_RE.match(value):
        raise CustomerAccountError("Enter a valid email address.", 400)
    return value


def _generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def _latest_verification(
    db, account_id: int, *, lock: bool = False
) -> Optional[CustomerEmailVerification]:
    query = (
        db.query(CustomerEmailVerification)
        .filter(
            CustomerEmailVerification.customer_account_id == account_id,
            CustomerEmailVerification.consumed_at.is_(None),
        )
        .order_by(CustomerEmailVerification.created_at.desc(), CustomerEmailVerification.id.desc())
    )
    if lock:
        # Serialize concurrent verifications so a one-time code cannot be
        # accepted twice. SQLite ignores FOR UPDATE; PostgreSQL honors it.
        query = query.with_for_update()
    return query.first()


def _new_verification(db, account: CustomerAccount) -> Tuple[str, CustomerEmailVerification]:
    code = _generate_code()
    row = CustomerEmailVerification(
        customer_account_id=account.id,
        email=account.email,
        code_hash=hash_password(code),
        attempts=0,
        max_attempts=int(settings.customer_otp_max_attempts),
        expires_at=utcnow() + timedelta(minutes=int(settings.customer_otp_ttl_minutes)),
    )
    db.add(row)
    return code, row


def _send_code(account: CustomerAccount, code: str) -> None:
    email_service.send_verification_code(
        account.email,
        code,
        ttl_minutes=int(settings.customer_otp_ttl_minutes),
        full_name=account.full_name,
    )


def register_customer(
    db, *, full_name: str, email: str, password: str
) -> CustomerAccount:
    name = " ".join((full_name or "").split())
    if len(name) < 2 or len(name) > 120:
        raise CustomerAccountError("Enter your full name (2-120 characters).", 400)
    if not password or len(password) < 8 or len(password) > 1024:
        raise CustomerAccountError("Password must be at least 8 characters.", 400)
    normalized = normalize_email(email)

    existing = (
        db.query(CustomerAccount)
        .filter(func.lower(CustomerAccount.email) == normalized)
        .first()
    )
    if existing is not None:
        if existing.is_active and existing.email_verified_at is not None:
            raise CustomerAccountError(
                "An account with this email already exists. Sign in instead.", 409
            )
        raise CustomerAccountError(
            "An account with this email is awaiting verification. "
            "Request a new code or sign in.",
            409,
        )

    account = CustomerAccount(
        email=normalized,
        full_name=name,
        hashed_password=hash_password(password),
        is_active=False,
    )
    db.add(account)
    db.flush()
    code, _row = _new_verification(db, account)
    try:
        _send_code(account, code)
    except EmailDeliveryError as exc:
        # No account is left behind if its verification email cannot be sent.
        db.rollback()
        raise CustomerAccountError(str(exc), 503)
    db.commit()
    logger.info("customer.register.pending customer_id=%s", account.id)
    return account


def resend_verification(db, email: str) -> bool:
    """Issues a new code when allowed. Returns False for unknown/active accounts.

    Unknown or already-active emails get the same generic response from the API
    so this endpoint cannot be used to enumerate accounts.
    """
    normalized = normalize_email(email)
    account = (
        db.query(CustomerAccount)
        .filter(func.lower(CustomerAccount.email) == normalized)
        .first()
    )
    if account is None or (account.is_active and account.email_verified_at is not None):
        return False

    latest = _latest_verification(db, account.id)
    now = utcnow()
    if latest is not None:
        age = (now - latest.created_at).total_seconds()
        if age < int(settings.customer_otp_resend_cooldown_seconds):
            raise CustomerAccountError(
                "Please wait before requesting another code.", 429
            )
    hour_ago = now - timedelta(hours=1)
    sent_last_hour = (
        db.query(func.count(CustomerEmailVerification.id))
        .filter(
            CustomerEmailVerification.customer_account_id == account.id,
            CustomerEmailVerification.created_at >= hour_ago,
        )
        .scalar()
        or 0
    )
    if int(sent_last_hour) >= int(settings.customer_otp_max_sends_per_hour):
        raise CustomerAccountError(
            "Too many verification codes requested. Try again later.", 429
        )

    code, _row = _new_verification(db, account)
    try:
        _send_code(account, code)
    except EmailDeliveryError as exc:
        db.rollback()
        raise CustomerAccountError(str(exc), 503)
    db.commit()
    logger.info("customer.verification.resent customer_id=%s", account.id)
    return True


def verify_customer_email(db, *, email: str, code: str) -> CustomerAccount:
    normalized = normalize_email(email)
    account = (
        db.query(CustomerAccount)
        .filter(func.lower(CustomerAccount.email) == normalized)
        .first()
    )
    if account is None:
        raise CustomerAccountError("The verification code is invalid or expired.", 400)
    if account.is_active and account.email_verified_at is not None:
        raise CustomerAccountError("This email is already verified. Please sign in.", 409)

    row = _latest_verification(db, account.id, lock=True)
    if row is None:
        raise CustomerAccountError("The verification code is invalid or expired.", 400)
    now = utcnow()
    if row.expires_at <= now:
        raise CustomerAccountError(
            "The verification code has expired. Request a new code.", 400
        )
    if row.attempts >= row.max_attempts:
        raise CustomerAccountError(
            "Too many incorrect attempts. Request a new code.", 429
        )
    if not verify_password((code or "").strip(), row.code_hash):
        row.attempts += 1
        if row.attempts >= row.max_attempts:
            row.consumed_at = now
        db.commit()
        raise CustomerAccountError("The verification code is invalid or expired.", 400)

    row.consumed_at = now
    db.query(CustomerEmailVerification).filter(
        CustomerEmailVerification.customer_account_id == account.id,
        CustomerEmailVerification.consumed_at.is_(None),
    ).update({CustomerEmailVerification.consumed_at: now}, synchronize_session=False)
    account.is_active = True
    account.email_verified_at = now
    db.commit()
    logger.info("customer.email.verified customer_id=%s", account.id)
    return account


def login_customer(db, *, email: str, password: str) -> CustomerAccount:
    normalized = (email or "").strip().lower()
    account = (
        db.query(CustomerAccount)
        .filter(func.lower(CustomerAccount.email) == normalized)
        .first()
    )
    if account is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        raise CustomerAccountError("Invalid email or password.", 401)
    if not verify_password(password, account.hashed_password):
        raise CustomerAccountError("Invalid email or password.", 401)
    if not account.is_active or account.email_verified_at is None:
        raise CustomerAccountError(
            "Please verify your email address before signing in.", 403
        )
    return account
