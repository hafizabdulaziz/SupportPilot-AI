"""Idempotent demo staff provisioning (ten employees, five companies)."""

import pytest

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.demo_catalogue import DEMO_CATALOGUE
from app.demo_staff_seed import DEMO_EMPLOYEES, employee_email, seed_demo_staff
from app.models import Company, CompanyMembership, User
from db_utils import drop_test_database, reset_test_database


def credentials() -> dict:
    return {
        "companies": {
            slug: {"access_code": f"Demo-Access-Code-{index:02d}-2026"}
            for index, slug in enumerate(DEMO_CATALOGUE)
        },
        "employees": {
            employee_email(local): {"password": f"Demo-Password-{index:02d}-2026"}
            for index, (_slug, local, _name, _role) in enumerate(DEMO_EMPLOYEES)
        },
    }


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    reset_test_database(engine, Base)
    yield
    drop_test_database(engine, Base)


def test_seed_creates_exactly_ten_isolated_employees_idempotently():
    db = SessionLocal()
    try:
        first = seed_demo_staff(db, credentials())
        assert first["employees_created"] == 10
        assert first["memberships_created"] == 10
        assert first["access_codes_configured"] == 5

        second = seed_demo_staff(db, credentials())
        assert second["employees_created"] == 0
        assert second["memberships_created"] == 0
        assert second["access_codes_configured"] == 0

        assert db.query(User).count() == 10
        assert db.query(CompanyMembership).count() == 10
        for slug in DEMO_CATALOGUE:
            company = db.query(Company).filter(Company.slug == slug).one()
            memberships = (
                db.query(CompanyMembership)
                .filter(CompanyMembership.company_id == company.id)
                .all()
            )
            assert len(memberships) == 2
            assert company.access_code_hash
            assert company.access_code_hash.startswith("$argon2id$")

        for _slug, local, _name, _role in DEMO_EMPLOYEES:
            user = db.query(User).filter(User.email == employee_email(local)).one()
            memberships = (
                db.query(CompanyMembership)
                .filter(CompanyMembership.user_id == user.id)
                .all()
            )
            assert len(memberships) == 1
    finally:
        db.close()


def test_seed_never_rotates_an_existing_company_access_code():
    db = SessionLocal()
    try:
        seed_demo_staff(db, credentials())
        company = db.query(Company).filter(Company.slug == "webora-digital").one()
        original_hash = company.access_code_hash

        rotated = credentials()
        rotated["companies"]["webora-digital"]["access_code"] = "Owner-Rotated-Code-2026"
        seed_demo_staff(db, rotated)

        db.refresh(company)
        assert company.access_code_hash == original_hash
    finally:
        db.close()
