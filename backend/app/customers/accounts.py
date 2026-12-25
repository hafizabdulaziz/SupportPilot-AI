"""Customer account registration, email verification and login.

OTP codes are generated with a CSPRNG, stored only as Argon2id hashes, expire,
are single-use, and are bounded by resend cooldowns and attempt limits. When
SMTP is not configured, registration fails honestly and is rolled back.
"""

from __future__ import annotations

import logging
import math
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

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

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        *,
        code: Optional[str] = None,
        retry_after: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.retry_after = retry_after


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


def _resend_retry_after(db, account_id: int, now: Optional[datetime] = None) -> Optional[int]:
    """Seconds remaining before another code may be requested, if any."""
    latest = _latest_verification(db, account_id)
    if latest is None or latest.created_at is None:
        return None
    cooldown = int(settings.customer_otp_resend_cooldown_seconds)
    current = now or utcnow()
    age = (current - latest.created_at).total_seconds()
    if age >= cooldown:
        return None
    return max(1, math.ceil(cooldown - age))


def _existing_account_error(db, account: CustomerAccount) -> CustomerAccountError:
    """Returns the safe 409 error for an existing active or pending account."""
    if account.is_active and account.email_verified_at is not None:
        return CustomerAccountError(
            "An account with this email already exists. Sign in instead.",
            409,
            code="account_exists",
        )
    return CustomerAccountError(
        "An account with this email is awaiting verification. "
        "Request a new code or sign in.",
        409,
        code="verification_pending",
        retry_after=_resend_retry_after(db, account.id),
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
        raise _existing_account_error(db, existing)

    account = CustomerAccount(
        email=normalized,
        full_name=name,
        hashed_password=hash_password(password),
        is_active=False,
    )
    db.add(account)
    try:
        db.flush()
    except IntegrityError:
        # Two concurrent registrations can both pass the lookup above. The
        # unique email constraint is the authority: roll back and return the
        # same safe conflict response instead of leaking a 500.
        db.rollback()
        existing = (
            db.query(CustomerAccount)
            .filter(func.lower(CustomerAccount.email) == normalized)
            .first()
        )
        if existing is not None:
            raise _existing_account_error(db, existing)
        raise CustomerAccountError(
            "An account with this email could not be created. "
            "Sign in or request a new code.",
            409,
        )
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "customer.register.failed reason=flush_error error_type=%s",
            type(exc).__name__,
        )
        raise CustomerAccountError(
            "Registration is temporarily unavailable. Please try again.",
            503,
            code="registration_unavailable",
        )

    code, _row = _new_verification(db, account)
    try:
        _send_code(account, code)
    except EmailDeliveryError as exc:
        # No account is left behind if its verification email cannot be sent.
        db.rollback()
        raise CustomerAccountError(str(exc), 503, code="email_unavailable")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(CustomerAccount)
            .filter(func.lower(CustomerAccount.email) == normalized)
            .first()
        )
        if existing is not None:
            raise _existing_account_error(db, existing)
        raise CustomerAccountError(
            "An account with this email could not be created. Please try again.",
            409,
        )
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "customer.register.failed reason=commit_error error_type=%s",
            type(exc).__name__,
        )
        raise CustomerAccountError(
            "Registration is temporarily unavailable. Please try again.",
            503,
            code="registration_unavailable",
        )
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

    now = utcnow()
    retry_after = _resend_retry_after(db, account.id, now)
    if retry_after is not None:
        raise CustomerAccountError(
            "Please wait before requesting another code.",
            429,
            code="resend_cooldown",
            retry_after=retry_after,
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
            "Too many verification codes requested. Try again later.",
            429,
            code="resend_limit",
        )

    code, _row = _new_verification(db, account)
    try:
        _send_code(account, code)
    except EmailDeliveryError as exc:
        db.rollback()
        raise CustomerAccountError(str(exc), 503, code="email_unavailable")
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "customer.verification.resend_failed error_type=%s",
            type(exc).__name__,
        )
        raise CustomerAccountError(
            "Could not issue a verification code right now. Please try again.",
            503,
            code="verification_unavailable",
        )
    logger.info("customer.verification.resent customer_id=%s", account.id)
    return True


def _commit_verification(db) -> None:
    try:
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "customer.verification.failed reason=commit_error error_type=%s",
            type(exc).__name__,
        )
        raise CustomerAccountError(
            "Verification is temporarily unavailable. Please try again.",
            503,
            code="verification_unavailable",
        )


def verify_customer_email(db, *, email: str, code: str) -> CustomerAccount:
    normalized = normalize_email(email)
    account = (
        db.query(CustomerAccount)
        .filter(func.lower(CustomerAccount.email) == normalized)
        .first()
    )
    if account is None:
        raise CustomerAccountError(
            "The verification code is invalid or expired.", 400, code="otp_invalid"
        )
    if account.is_active and account.email_verified_at is not None:
        raise CustomerAccountError(
            "This email is already verified. Please sign in.",
            409,
            code="account_exists",
        )

    row = _latest_verification(db, account.id, lock=True)
    if row is None:
        raise CustomerAccountError(
            "The verification code is invalid or expired.", 400, code="otp_invalid"
        )
    now = utcnow()
    if row.expires_at <= now:
        raise CustomerAccountError(
            "The verification code has expired. Request a new code.",
            400,
            code="otp_expired",
        )
    if row.attempts >= row.max_attempts:
        raise CustomerAccountError(
            "Too many incorrect attempts. Request a new code.",
            429,
            code="otp_attempts_exceeded",
        )
    if not verify_password((code or "").strip(), row.code_hash):
        row.attempts += 1
        if row.attempts >= row.max_attempts:
            # Keep the exhausted row unconsumed so resend cooldown still
            # applies and repeated attempts report the attempt limit clearly.
            _commit_verification(db)
            raise CustomerAccountError(
                "Too many incorrect attempts. Request a new code.",
                429,
                code="otp_attempts_exceeded",
            )
        _commit_verification(db)
        raise CustomerAccountError(
            "The verification code is invalid or expired.", 400, code="otp_invalid"
        )

    row.consumed_at = now
    db.query(CustomerEmailVerification).filter(
        CustomerEmailVerification.customer_account_id == account.id,
        CustomerEmailVerification.consumed_at.is_(None),
    ).update({CustomerEmailVerification.consumed_at: now}, synchronize_session=False)
    account.is_active = True
    account.email_verified_at = now
    _commit_verification(db)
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
        raise CustomerAccountError(
            "Invalid email or password.", 401, code="invalid_credentials"
        )
    if not verify_password(password, account.hashed_password):
        raise CustomerAccountError(
            "Invalid email or password.", 401, code="invalid_credentials"
        )
    if not account.is_active or account.email_verified_at is None:
        raise CustomerAccountError(
            "Please verify your email address before signing in.",
            403,
            code="verification_required",
            retry_after=_resend_retry_after(db, account.id),
        )
    return account


def change_password(
    db, *, account: CustomerAccount, current_password: str, new_password: str
) -> None:
    """Changes a customer's password after verifying the current one."""
    if not current_password or not verify_password(current_password, account.hashed_password):
        raise CustomerAccountError(
            "Current password is incorrect.", 400, code="invalid_current_password"
        )
    if not new_password or len(new_password) < 8 or len(new_password) > 1024:
        raise CustomerAccountError(
            "New password must be at least 8 characters.", 400, code="password_too_short"
        )
    if new_password == current_password:
        raise CustomerAccountError(
            "New password must be different from your current password.",
            400,
            code="password_unchanged",
        )
    try:
        new_hash = hash_password(new_password)
    except Exception as exc:
        logger.error(
            "customer.password.change_failed customer_id=%s reason=hash_error error_type=%s",
            account.id,
            type(exc).__name__,
        )
        raise CustomerAccountError(
            "Your password could not be updated right now.",
            503,
            code="password_change_unavailable",
        )
    account.hashed_password = new_hash
    try:
        db.commit()
        db.refresh(account)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.error(
            "customer.password.change_failed customer_id=%s reason=commit_error error_type=%s",
            account.id,
            type(exc).__name__,
        )
        raise CustomerAccountError(
            "Your password could not be updated right now.",
            503,
            code="password_change_unavailable",
        )
    logger.info("customer.password.changed customer_id=%s", account.id)
