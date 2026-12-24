"""Company-specific employee access codes.

Access codes are a second company credential in addition to the employee's
email and password. Only an Argon2id hash is stored on the company row; the
plaintext code is never persisted, logged, returned by an API or written to
audit metadata.
"""

from __future__ import annotations

import logging
import re
import secrets
from typing import Optional, Tuple

from sqlalchemy.orm import Session

from app.models import Company, CompanyMembership, User
from app.security import hash_password, verify_password

logger = logging.getLogger(__name__)

ACCESS_CODE_MIN_LENGTH = 12
ACCESS_CODE_MAX_LENGTH = 128
_DEMO_ACCESS_CODE_RE = re.compile(r"^[0-9]{8}$")

# Equalizes timing when no company has a configured code. Never accepted as a
# real credential because it is not stored on any company.
_DUMMY_ACCESS_CODE_HASH = hash_password(secrets.token_urlsafe(32))


class CompanyAccessError(Exception):
    """Safe company access-code error (no hashes or supplied codes included)."""

    def __init__(self, message: str, *, status_code: int = 401, code: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def validate_new_access_code(raw: str) -> str:
    """Validates an owner-supplied code before hashing it."""
    code = (raw or "").strip()
    if len(code) < ACCESS_CODE_MIN_LENGTH:
        raise CompanyAccessError(
            f"Company access code must be at least {ACCESS_CODE_MIN_LENGTH} characters.",
            status_code=400,
            code="company_access_code_weak",
        )
    if len(code) > ACCESS_CODE_MAX_LENGTH:
        raise CompanyAccessError(
            "Company access code is too long.",
            status_code=400,
            code="company_access_code_weak",
        )
    if any(ord(character) < 32 for character in code):
        raise CompanyAccessError(
            "Company access code contains unsupported characters.",
            status_code=400,
            code="company_access_code_weak",
        )
    return code


def set_company_access_code(company: Company, raw: str) -> None:
    """Hashes and assigns a new code; callers commit the transaction."""
    code = validate_new_access_code(raw)
    company.access_code_hash = hash_password(code)


def is_valid_demo_company_access_code(raw: str) -> bool:
    """Demo seeds use local-only 8-digit numeric codes.

    This narrow format is intentionally separate from production owner-defined
    codes, which remain subject to ``validate_new_access_code`` and never accept
    codes shorter than ``ACCESS_CODE_MIN_LENGTH``.
    """
    return isinstance(raw, str) and bool(_DEMO_ACCESS_CODE_RE.fullmatch(raw))


def set_demo_company_access_code(company: Company, raw: str) -> None:
    """Hashes a demonstration-only 8-digit code; callers commit the transaction."""
    code = raw.strip() if isinstance(raw, str) else ""
    if not is_valid_demo_company_access_code(code):
        raise CompanyAccessError(
            "Demo company access code must be exactly 8 digits.",
            status_code=400,
            code="company_access_code_weak",
        )
    company.access_code_hash = hash_password(code)


def company_has_access_code(company: Company) -> bool:
    return bool(getattr(company, "access_code_hash", None))


def require_company_access_code(company: Company, supplied_code: Optional[str]) -> None:
    """Validates the code for an already-authorized company context.

    Used by company switching so an authenticated member cannot move into a
    company whose second credential they do not know.
    """
    if not company_has_access_code(company):
        return
    code = (supplied_code or "").strip()
    if not code:
        raise CompanyAccessError(
            "Company access code is required.",
            code="company_access_code_required",
        )
    if not verify_password(code, company.access_code_hash):
        raise CompanyAccessError(
            "Invalid company access code.",
            code="company_access_code_invalid",
        )


def _active_memberships(db: Session, user_id: int) -> list[CompanyMembership]:
    return (
        db.query(CompanyMembership)
        .join(Company, CompanyMembership.company_id == Company.id)
        .filter(
            CompanyMembership.user_id == user_id,
            CompanyMembership.status == "active",
            Company.status == "active",
        )
        .order_by(CompanyMembership.id.asc())
        .all()
    )


def resolve_login_membership(
    db: Session, user: User, supplied_code: Optional[str]
) -> Tuple[CompanyMembership, Company]:
    """Selects the employee's company after validating its access code.

    Rules:
      * a supplied code must match exactly one active membership's company;
      * a company with a configured code can never be entered without one;
      * a legacy company with no configured code remains usable for bootstrap
        only while it is the user's sole active membership;
      * codes never authorize a company the user is not an active member of.
    """
    memberships = _active_memberships(db, user.id)
    if not memberships:
        raise CompanyAccessError(
            "User has no active company membership.",
            status_code=403,
            code="company_membership_required",
        )

    code = (supplied_code or "").strip()
    configured = [row for row in memberships if company_has_access_code(row.company)]

    if code:
        matches = [
            row
            for row in configured
            if verify_password(code, row.company.access_code_hash)
        ]
        if len(matches) == 1:
            return matches[0], matches[0].company
        if len(matches) > 1:
            logger.warning(
                "auth.login.failed reason=ambiguous_company_code user_id=%s", user.id
            )
            raise CompanyAccessError(
                "Company access code matches more than one company. Contact your administrator.",
                code="company_access_code_ambiguous",
            )
        if not configured:
            # Keep the no-match path comparable to a real Argon2 verification.
            verify_password(code, _DUMMY_ACCESS_CODE_HASH)
        logger.warning(
            "auth.login.failed reason=invalid_company_code user_id=%s", user.id
        )
        raise CompanyAccessError(
            "Invalid company access code.",
            code="company_access_code_invalid",
        )

    if not configured:
        # Transitional bootstrap: none of the user's companies has configured a
        # code yet, so keep the pre-existing deterministic (oldest) selection.
        logger.warning(
            "auth.login.company_code_not_configured user_id=%s company_id=%s",
            user.id,
            memberships[0].company_id,
        )
        return memberships[0], memberships[0].company

    verify_password("", _DUMMY_ACCESS_CODE_HASH)
    logger.warning("auth.login.failed reason=missing_company_code user_id=%s", user.id)
    raise CompanyAccessError(
        "Company access code is required.",
        code="company_access_code_required",
    )
