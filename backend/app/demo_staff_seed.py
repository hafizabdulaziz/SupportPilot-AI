"""Idempotent provisioning of ten fictional demo employees.

Two employees are assigned to each of the five demo companies. Passwords and
company access codes are supplied by the operator (the seed script generates
them once into an ignored local credentials file); this module never invents
hardcoded production credentials and never logs the values.

Local demonstration formats:
  * company access code: exactly 8 numeric digits (unique per company)
  * employee password: five English letters followed by three digits
    (unique per employee)
  * employee email: short mock ``firstname.<company-identifier>@gmail.com``
    string (fictional demonstration identity only; not a real Gmail account,
    never verified or deliverable, and the application never emails these
    addresses)

Re-running the seed without ``rotate_credentials=True`` is idempotent and
preserves existing password/access-code hashes. Intentional rotation updates
the existing employee identities in place (no duplicate users/memberships).
"""

from __future__ import annotations

import logging
import re
import secrets
from typing import Any, Dict, Iterable, Mapping, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.company_access import (
    is_valid_demo_company_access_code,
    set_demo_company_access_code,
)
from app.demo_catalogue import DEMO_CATALOGUE
from app.demo_seed import seed_demo_data
from app.models import Company, CompanyMembership, User
from app.security import hash_password, verify_password

logger = logging.getLogger(__name__)

# (company slug, email local part, display name, role)
DEMO_EMPLOYEES = (
    ("webora-digital", "aisha.khan", "Aisha Khan", "owner"),
    ("webora-digital", "daniel.reeves", "Daniel Reeves", "agent"),
    ("motionova-studios", "maya.chen", "Maya Chen", "owner"),
    ("motionova-studios", "liam.ortiz", "Liam Ortiz", "analyst"),
    ("brandora-group", "sofia.ahmed", "Sofia Ahmed", "owner"),
    ("brandora-group", "noah.williams", "Noah Williams", "agent"),
    ("nexora-technologies", "arjun.patel", "Arjun Patel", "owner"),
    ("nexora-technologies", "emma.clark", "Emma Clark", "admin"),
    ("elevanta-consulting", "fatima.siddiqui", "Fatima Siddiqui", "owner"),
    ("elevanta-consulting", "lucas.martin", "Lucas Martin", "analyst"),
)

# Short company identifiers used in the mock demo employee email strings.
DEMO_COMPANY_EMAIL_IDENTIFIERS = {
    "webora-digital": "webora",
    "motionova-studios": "motionova",
    "brandora-group": "brandora",
    "nexora-technologies": "nexora",
    "elevanta-consulting": "elevanta",
}
# Mock demonstration domain for short employee email strings. These are
# fictional identifiers only: no real Gmail accounts are created, verified or
# emailed by the application.
DEMO_EMAIL_DOMAIN = "gmail.com"
# Earlier demo seeds used the reserved example domains below.
LEGACY_DEMO_EMAIL_DOMAINS = ("supportpilot.example", "example.com")
LEGACY_DEMO_COMPANY_EMAIL_DOMAIN = "supportpilot.example"

_DEMO_EMAIL_RE = re.compile(r"^[a-z]+\.[a-z]+@gmail\.com$")
_DEMO_PASSWORD_RE = re.compile(r"^[A-Za-z]{5}[0-9]{3}$")
_DEMO_PASSWORD_WORDS = (
    "mango",
    "lemon",
    "peach",
    "cedar",
    "maple",
    "river",
    "sunny",
    "cloud",
    "tiger",
    "eagle",
    "olive",
    "berry",
    "amber",
    "coral",
    "delta",
    "frost",
    "globe",
    "hazel",
    "ivory",
    "lunar",
    "noble",
    "ocean",
    "piano",
    "robin",
    "solar",
    "tulip",
    "unity",
    "vivid",
    "whale",
    "zebra",
)


def _resolve_company_slug(
    local_part: str, company_slug: Optional[str] = None
) -> Optional[str]:
    if company_slug:
        return company_slug
    for candidate_slug, candidate_local, _name, _role in DEMO_EMPLOYEES:
        if candidate_local == local_part:
            return candidate_slug
    return None


def employee_email(local_part: str, company_slug: Optional[str] = None) -> str:
    """Returns the unique short mock email for an existing demo employee."""
    slug = _resolve_company_slug(local_part, company_slug)
    identifier = DEMO_COMPANY_EMAIL_IDENTIFIERS.get(slug or "")
    if not identifier:
        raise ValueError(f"Unknown demo employee company for: {local_part}")
    first_name = local_part.split(".", 1)[0].strip().lower()
    if not first_name:
        raise ValueError("Demo employee local part must start with a first name.")
    return f"{first_name}.{identifier}@{DEMO_EMAIL_DOMAIN}".lower()


def is_valid_demo_employee_email(email: Any) -> bool:
    return isinstance(email, str) and bool(_DEMO_EMAIL_RE.fullmatch(email))


def legacy_employee_emails(
    local_part: str, company_slug: Optional[str] = None
) -> tuple[str, ...]:
    """Emails used by previous demo seeds for the same employee."""
    slug = _resolve_company_slug(local_part, company_slug)
    emails: list[str] = []
    if slug:
        emails.append(
            f"{local_part}@{slug}.{LEGACY_DEMO_COMPANY_EMAIL_DOMAIN}".lower()
        )
    emails.extend(
        f"{local_part}@{domain}".lower() for domain in LEGACY_DEMO_EMAIL_DOMAINS
    )
    return tuple(dict.fromkeys(emails))


def employee_key(local_part: str) -> str:
    return local_part.replace(".", "_").upper()


def company_key(slug: str) -> str:
    return slug.replace("-", "_").upper()


def is_valid_demo_password(password: Any) -> bool:
    return isinstance(password, str) and bool(_DEMO_PASSWORD_RE.fullmatch(password))


def generate_demo_access_code(existing: Iterable[str] = ()) -> str:
    """Generates a random unique 8-digit demonstration company access code."""
    used = set(existing)
    while True:
        code = f"{secrets.randbelow(90_000_000) + 10_000_000}"
        if code not in used:
            return code


def generate_demo_password(existing: Iterable[str] = ()) -> str:
    """Generates a readable random 5-letters + 3-digits password."""
    used = set(existing)
    while True:
        word = secrets.choice(_DEMO_PASSWORD_WORDS).capitalize()
        digits = f"{secrets.randbelow(900) + 100:03d}"
        password = f"{word}{digits}"
        if password not in used:
            return password


def build_credentials_document() -> Dict[str, Any]:
    """Builds a fresh credentials document with simplified demo formats."""
    companies: Dict[str, Any] = {}
    used_codes: set[str] = set()
    for slug, spec in DEMO_CATALOGUE.items():
        code = generate_demo_access_code(used_codes)
        used_codes.add(code)
        companies[slug] = {
            "name": spec["name"],
            "access_code": code,
        }

    employees: Dict[str, Any] = {}
    used_passwords: set[str] = set()
    for slug, local_part, display_name, role in DEMO_EMPLOYEES:
        email = employee_email(local_part, slug)
        password = generate_demo_password(used_passwords)
        used_passwords.add(password)
        employees[email] = {
            "full_name": display_name,
            "email": email,
            "password": password,
            "role": role,
            "company_slug": slug,
            "company_name": DEMO_CATALOGUE[slug]["name"],
        }
    return {"companies": companies, "employees": employees}


def expected_credentials_shape() -> Dict[str, Any]:
    """Documentation-friendly shape without containing any secret values."""
    return {
        "companies": {
            slug: {
                "name": spec["name"],
                "access_code": "<generated once by the seed script>",
            }
            for slug, spec in DEMO_CATALOGUE.items()
        },
        "employees": {
            employee_email(local, slug): {
                "full_name": display_name,
                "email": employee_email(local, slug),
                "password": "<generated once by the seed script>",
                "role": role,
                "company_slug": slug,
                "company_name": DEMO_CATALOGUE[slug]["name"],
            }
            for slug, local, display_name, role in DEMO_EMPLOYEES
        },
    }


def _require_secret(container: Mapping[str, Any], key: str, label: str) -> str:
    value = container.get(key) if isinstance(container, Mapping) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing demo credential: {label}.")
    return value


def _employee_entry(
    employees_section: Mapping[str, Any], slug: str, local_part: str
) -> Mapping[str, Any]:
    email = employee_email(local_part, slug)
    entry = employees_section.get(email)
    if isinstance(entry, Mapping):
        return entry
    for legacy_email in legacy_employee_emails(local_part, slug):
        entry = employees_section.get(legacy_email)
        if isinstance(entry, Mapping):
            return entry
    return {}


def _validate_rotation_document(credentials: Mapping[str, Any]) -> None:
    companies_section = credentials.get("companies") or {}
    employees_section = credentials.get("employees") or {}

    codes: list[str] = []
    for slug in DEMO_CATALOGUE:
        entry = companies_section.get(slug) or {}
        code = _require_secret(entry, "access_code", f"access code for {slug}")
        if not is_valid_demo_company_access_code(code):
            raise ValueError(
                f"Demo company access code for {slug} must be exactly 8 digits."
            )
        codes.append(code)
    if len(set(codes)) != len(codes):
        raise ValueError("Demo company access codes must be unique per company.")

    passwords: list[str] = []
    for slug, local_part, _name, _role in DEMO_EMPLOYEES:
        entry = _employee_entry(employees_section, slug, local_part)
        password = _require_secret(entry, "password", f"password for {local_part}")
        if not is_valid_demo_password(password):
            raise ValueError(
                f"Demo password for {local_part} must be five letters followed by three digits."
            )
        passwords.append(password)
    if len(set(passwords)) != len(passwords):
        raise ValueError("Demo employee passwords must be unique.")


def seed_demo_staff(
    db: Session,
    credentials: Mapping[str, Any],
    *,
    rotate_credentials: bool = False,
) -> Dict[str, int]:
    """Creates or updates the ten demo employees without duplicates.

    Existing users (matched by their assigned email or a legacy demo email),
    memberships and already-configured company access codes are preserved by
    default; the seed never rotates a code that an owner may have changed.
    Passing ``rotate_credentials=True`` intentionally updates the existing
    employees' passwords and each demo company's access code to match the
    supplied credentials document. Returns counts only; no credential values.
    """
    if not isinstance(credentials, Mapping):
        raise ValueError("Demo credentials must be a JSON object.")
    if rotate_credentials:
        _validate_rotation_document(credentials)

    companies_section = credentials.get("companies") or {}
    employees_section = credentials.get("employees") or {}

    summary = {
        "companies": 0,
        "employees_created": 0,
        "employees_existing": 0,
        "memberships_created": 0,
        "access_codes_configured": 0,
        "access_codes_rotated": 0,
        "passwords_rotated": 0,
        "emails_updated": 0,
    }

    seed_demo_data(db)  # ensures the five demo companies exist (idempotent)

    companies: Dict[str, Company] = {}
    for slug in DEMO_CATALOGUE:
        company = db.query(Company).filter(Company.slug == slug).one_or_none()
        if company is None or not company.is_demo:
            raise RuntimeError(f"Demo company unavailable for seeding: {slug}.")
        companies[slug] = company
        summary["companies"] += 1

        company_entry = companies_section.get(slug) or {}
        if company.access_code_hash is None:
            code = _require_secret(
                company_entry,
                "access_code",
                f"access code for {slug}",
            )
            if not is_valid_demo_company_access_code(code):
                raise ValueError(
                    f"Demo company access code for {slug} must be exactly 8 digits."
                )
            set_demo_company_access_code(company, code)
            summary["access_codes_configured"] += 1
        elif rotate_credentials:
            code = _require_secret(
                company_entry,
                "access_code",
                f"access code for {slug}",
            )
            if not verify_password(code, company.access_code_hash):
                set_demo_company_access_code(company, code)
                summary["access_codes_rotated"] += 1

    for slug, local_part, display_name, role in DEMO_EMPLOYEES:
        company = companies[slug]
        email = employee_email(local_part, slug)
        entry = _employee_entry(employees_section, slug, local_part)

        user = db.query(User).filter(func.lower(User.email) == email).one_or_none()
        if user is None:
            for legacy_email in legacy_employee_emails(local_part, slug):
                candidate = (
                    db.query(User)
                    .filter(func.lower(User.email) == legacy_email)
                    .one_or_none()
                )
                if candidate is not None:
                    user = candidate
                    break

        if user is None:
            password = _require_secret(
                entry,
                "password",
                f"password for {local_part}",
            )
            if not is_valid_demo_password(password):
                raise ValueError(
                    f"Demo password for {local_part} must be five letters followed by three digits."
                )
            user = User(
                email=email,
                hashed_password=hash_password(password),
                display_name=display_name,
                is_active=True,
            )
            db.add(user)
            db.flush()
            summary["employees_created"] += 1
        else:
            summary["employees_existing"] += 1
            if (user.email or "").lower() != email:
                user.email = email
                summary["emails_updated"] += 1
            if user.display_name != display_name:
                user.display_name = display_name
            if rotate_credentials:
                password = _require_secret(
                    entry,
                    "password",
                    f"password for {local_part}",
                )
                if not is_valid_demo_password(password):
                    raise ValueError(
                        f"Demo password for {local_part} must be five letters followed by three digits."
                    )
                if not verify_password(password, user.hashed_password):
                    user.hashed_password = hash_password(password)
                    summary["passwords_rotated"] += 1

        membership = (
            db.query(CompanyMembership)
            .filter(
                CompanyMembership.user_id == user.id,
                CompanyMembership.company_id == company.id,
            )
            .one_or_none()
        )
        if membership is None:
            db.add(
                CompanyMembership(
                    user_id=user.id,
                    company_id=company.id,
                    role=role,
                    status="active",
                )
            )
            summary["memberships_created"] += 1
        elif membership.status != "active" or membership.role != role:
            membership.status = "active"
            membership.role = role

    db.commit()
    logger.info(
        "demo_staff.seeded companies=%s employees_created=%s memberships_created=%s",
        summary["companies"],
        summary["employees_created"],
        summary["memberships_created"],
    )
    return summary
