"""Idempotent provisioning of ten fictional demo employees.

Two employees are assigned to each of the five demo companies. Passwords and
company access codes are supplied by the operator (the seed script generates
them once into an ignored local credentials file); this module never invents
hardcoded production credentials and never logs the values.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Mapping

from sqlalchemy.orm import Session

from app.company_access import set_company_access_code
from app.demo_catalogue import DEMO_CATALOGUE
from app.demo_seed import seed_demo_data
from app.models import Company, CompanyMembership, User
from app.security import hash_password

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

DEMO_EMAIL_DOMAIN = "supportpilot.example"


def employee_email(local_part: str) -> str:
    return f"{local_part}@{DEMO_EMAIL_DOMAIN}".lower()


def employee_key(local_part: str) -> str:
    return local_part.replace(".", "_").upper()


def company_key(slug: str) -> str:
    return slug.replace("-", "_").upper()


def expected_credentials_shape() -> Dict[str, Any]:
    """Documentation-friendly shape without containing any secret values."""
    return {
        "companies": {
            slug: {"access_code": "<generated once by the seed script>"}
            for slug in DEMO_CATALOGUE
        },
        "employees": {
            employee_email(local): {"password": "<generated once by the seed script>"}
            for _slug, local, _name, _role in DEMO_EMPLOYEES
        },
    }


def _require_secret(container: Mapping[str, Any], key: str, label: str) -> str:
    value = container.get(key) if isinstance(container, Mapping) else None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing demo credential: {label}.")
    return value


def seed_demo_staff(db: Session, credentials: Mapping[str, Any]) -> Dict[str, int]:
    """Creates/updates the ten demo employees without duplicates.

    Existing users, memberships and already-configured company access codes are
    preserved (the seed never rotates a code that an owner may have changed).
    Returns counts only; no credential values.
    """
    companies_section = credentials.get("companies") or {}
    employees_section = credentials.get("employees") or {}

    summary = {
        "companies": 0,
        "employees_created": 0,
        "employees_existing": 0,
        "memberships_created": 0,
        "access_codes_configured": 0,
    }

    seed_demo_data(db)  # ensures the five demo companies exist (idempotent)

    companies: Dict[str, Company] = {}
    for slug in DEMO_CATALOGUE:
        company = db.query(Company).filter(Company.slug == slug).one_or_none()
        if company is None or not company.is_demo:
            raise RuntimeError(f"Demo company unavailable for seeding: {slug}.")
        companies[slug] = company
        summary["companies"] += 1

        if company.access_code_hash is None:
            code = _require_secret(
                companies_section.get(slug) or {},
                "access_code",
                f"access code for {slug}",
            )
            set_company_access_code(company, code)
            summary["access_codes_configured"] += 1

    for slug, local_part, display_name, role in DEMO_EMPLOYEES:
        company = companies[slug]
        email = employee_email(local_part)
        user = db.query(User).filter(User.email == email).one_or_none()
        if user is None:
            password = _require_secret(
                employees_section.get(email) or {},
                "password",
                f"password for {local_part}",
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
            if user.display_name != display_name:
                user.display_name = display_name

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
