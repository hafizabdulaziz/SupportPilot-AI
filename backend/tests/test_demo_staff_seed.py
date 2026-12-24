"""Idempotent demo staff provisioning (ten employees, five companies)."""

import copy
import re

import pytest

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.demo_catalogue import DEMO_CATALOGUE
from app.demo_staff_seed import (
    DEMO_COMPANY_EMAIL_IDENTIFIERS,
    DEMO_EMPLOYEES,
    build_credentials_document,
    employee_email,
    is_valid_demo_employee_email,
    is_valid_demo_password,
    legacy_employee_emails,
    seed_demo_staff,
)
from app.company_access import is_valid_demo_company_access_code
from app.models import Company, CompanyMembership, User
from app.security import verify_password
from db_utils import drop_test_database, reset_test_database


def credentials() -> dict:
    return build_credentials_document()


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    reset_test_database(engine, Base)
    yield
    drop_test_database(engine, Base)


def test_generated_demo_credentials_use_simplified_readable_formats():
    data = credentials()

    codes = [entry["access_code"] for entry in data["companies"].values()]
    assert len(codes) == 5
    assert len(set(codes)) == 5
    assert all(is_valid_demo_company_access_code(code) for code in codes)
    assert all(re.fullmatch(r"[0-9]{8}", code) for code in codes)

    emails = list(data["employees"].keys())
    assert len(emails) == 10
    assert len(set(emails)) == 10
    for slug, local_part, display_name, role in DEMO_EMPLOYEES:
        email = employee_email(local_part, slug)
        assert email in data["employees"]
        entry = data["employees"][email]
        assert entry["full_name"] == display_name
        assert entry["email"] == email
        assert entry["role"] == role
        assert entry["company_slug"] == slug
        assert entry["company_name"] == DEMO_CATALOGUE[slug]["name"]
        first_name = display_name.split()[0].lower()
        expected_email = f"{first_name}.{DEMO_COMPANY_EMAIL_IDENTIFIERS[slug]}@gmail.com"
        assert email == expected_email
        assert is_valid_demo_employee_email(email)
        assert re.fullmatch(r"[a-z]+\.[a-z]+@gmail\.com", email)
        assert is_valid_demo_password(entry["password"])
        assert re.fullmatch(r"[A-Za-z]{5}[0-9]{3}", entry["password"])

    passwords = [entry["password"] for entry in data["employees"].values()]
    assert len(set(passwords)) == 10


def test_seed_creates_exactly_ten_isolated_employees_idempotently():
    data = credentials()
    db = SessionLocal()
    try:
        first = seed_demo_staff(db, data)
        assert first["employees_created"] == 10
        assert first["memberships_created"] == 10
        assert first["access_codes_configured"] == 5
        assert first["access_codes_rotated"] == 0
        assert first["passwords_rotated"] == 0

        db.expire_all()
        company_hashes = {
            c.slug: c.access_code_hash
            for c in db.query(Company).filter(Company.slug.in_(list(DEMO_CATALOGUE))).all()
        }
        user_hashes = {
            u.email: u.hashed_password
            for u in db.query(User).all()
        }

        second = seed_demo_staff(db, data)
        assert second["employees_created"] == 0
        assert second["employees_existing"] == 10
        assert second["memberships_created"] == 0
        assert second["access_codes_configured"] == 0
        assert second["access_codes_rotated"] == 0
        assert second["passwords_rotated"] == 0
        assert second["emails_updated"] == 0

        assert db.query(User).count() == 10
        assert db.query(CompanyMembership).count() == 10
        for slug in DEMO_CATALOGUE:
            company = db.query(Company).filter(Company.slug == slug).one()
            assert company.access_code_hash == company_hashes[slug]
            assert company.access_code_hash
            assert company.access_code_hash.startswith("$argon2id$")
            memberships = (
                db.query(CompanyMembership)
                .filter(CompanyMembership.company_id == company.id)
                .all()
            )
            assert len(memberships) == 2

        for _slug, local, _name, _role in DEMO_EMPLOYEES:
            user = db.query(User).filter(User.email == employee_email(local)).one()
            assert user.hashed_password == user_hashes[user.email]
            memberships = (
                db.query(CompanyMembership)
                .filter(CompanyMembership.user_id == user.id)
                .all()
            )
            assert len(memberships) == 1
    finally:
        db.close()


def test_seed_never_rotates_existing_hashes_without_intentional_rotation():
    db = SessionLocal()
    try:
        seed_demo_staff(db, credentials())
        company = db.query(Company).filter(Company.slug == "webora-digital").one()
        original_company_hash = company.access_code_hash
        employee = (
            db.query(User)
            .filter(User.email == employee_email("aisha.khan", "webora-digital"))
            .one()
        )
        original_password_hash = employee.hashed_password

        replacement = credentials()
        seed_demo_staff(db, replacement, rotate_credentials=False)

        db.refresh(company)
        db.refresh(employee)
        assert company.access_code_hash == original_company_hash
        assert employee.hashed_password == original_password_hash
    finally:
        db.close()


def test_intentional_rotation_updates_hashes_preserves_identities():
    first_credentials = credentials()
    second_credentials = credentials()
    db = SessionLocal()
    try:
        seed_demo_staff(db, first_credentials)
        original_users = {
            u.email: u.id for u in db.query(User).all()
        }
        original_memberships = {
            (m.user_id, m.company_id): m.id
            for m in db.query(CompanyMembership).all()
        }
        original_company_ids = {
            c.slug: c.id
            for c in db.query(Company).filter(Company.slug.in_(list(DEMO_CATALOGUE))).all()
        }

        summary = seed_demo_staff(db, second_credentials, rotate_credentials=True)
        assert summary["employees_created"] == 0
        assert summary["employees_existing"] == 10
        assert summary["memberships_created"] == 0
        assert summary["access_codes_rotated"] == 5
        assert summary["passwords_rotated"] == 10
        assert summary["emails_updated"] == 0

        assert db.query(User).count() == 10
        assert db.query(CompanyMembership).count() == 10

        repeat = seed_demo_staff(db, second_credentials, rotate_credentials=True)
        assert repeat["access_codes_rotated"] == 0
        assert repeat["passwords_rotated"] == 0
        assert repeat["employees_created"] == 0
        assert repeat["memberships_created"] == 0

        for slug in DEMO_CATALOGUE:
            company = db.query(Company).filter(Company.slug == slug).one()
            assert company.id == original_company_ids[slug]
            old_code = first_credentials["companies"][slug]["access_code"]
            new_code = second_credentials["companies"][slug]["access_code"]
            assert not verify_password(old_code, company.access_code_hash)
            assert verify_password(new_code, company.access_code_hash)

        for slug, local_part, _name, _role in DEMO_EMPLOYEES:
            email = employee_email(local_part, slug)
            user = db.query(User).filter(User.email == email).one()
            assert user.id == original_users[email]
            membership = (
                db.query(CompanyMembership)
                .filter(CompanyMembership.user_id == user.id)
                .one()
            )
            assert membership.id == original_memberships[(user.id, membership.company_id)]
            old_password = first_credentials["employees"][email]["password"]
            new_password = second_credentials["employees"][email]["password"]
            assert not verify_password(old_password, user.hashed_password)
            assert verify_password(new_password, user.hashed_password)
    finally:
        db.close()


def test_seed_migrates_legacy_demo_emails_preserving_user_and_membership_ids():
    data = credentials()
    db = SessionLocal()
    try:
        seed_demo_staff(db, data)
        expected_ids = {}
        expected_memberships = {}
        expected_user_state = {}
        expected_company_hashes = {
            c.slug: c.access_code_hash
            for c in db.query(Company).filter(Company.slug.in_(list(DEMO_CATALOGUE))).all()
        }
        for slug, local_part, _name, _role in DEMO_EMPLOYEES:
            email = employee_email(local_part, slug)
            user = db.query(User).filter(User.email == email).one()
            membership = (
                db.query(CompanyMembership)
                .filter(CompanyMembership.user_id == user.id)
                .one()
            )
            expected_ids[email] = user.id
            expected_memberships[email] = (membership.id, membership.company_id)
            expected_user_state[email] = (
                user.hashed_password,
                user.display_name,
                user.is_active,
                membership.role,
                membership.status,
            )
            previous_email = f"{local_part}@{slug}.supportpilot.example"
            assert legacy_employee_emails(local_part, slug)[0] == previous_email
            user.email = previous_email
        db.commit()

        summary = seed_demo_staff(db, data)
        assert summary["employees_created"] == 0
        assert summary["memberships_created"] == 0
        assert summary["emails_updated"] == 10
        assert summary["access_codes_rotated"] == 0
        assert summary["passwords_rotated"] == 0

        for slug in DEMO_CATALOGUE:
            company = db.query(Company).filter(Company.slug == slug).one()
            assert company.access_code_hash == expected_company_hashes[slug]

        for slug, local_part, _name, _role in DEMO_EMPLOYEES:
            email = employee_email(local_part, slug)
            user = db.query(User).filter(User.email == email).one()
            assert user.id == expected_ids[email]
            membership = (
                db.query(CompanyMembership)
                .filter(CompanyMembership.user_id == user.id)
                .one()
            )
            assert (membership.id, membership.company_id) == expected_memberships[email]
            assert (
                user.hashed_password,
                user.display_name,
                user.is_active,
                membership.role,
                membership.status,
            ) == expected_user_state[email]
    finally:
        db.close()


def test_legacy_email_matching_covers_previous_demo_formats():
    assert legacy_employee_emails("aisha.khan") == (
        "aisha.khan@webora-digital.supportpilot.example",
        "aisha.khan@supportpilot.example",
        "aisha.khan@example.com",
    )


def test_seed_script_validation_requires_new_gmail_style_email_format():
    from seed_staff_demo import _validate_credentials_document

    data = credentials()
    _validate_credentials_document(data)

    outdated = copy.deepcopy(data)
    email = employee_email("aisha.khan", "webora-digital")
    entry = outdated["employees"].pop(email)
    entry["email"] = "aisha.khan@webora-digital.supportpilot.example"
    outdated["employees"][entry["email"]] = entry
    with pytest.raises(ValueError):
        _validate_credentials_document(outdated)

    malformed = copy.deepcopy(data)
    malformed["employees"][email]["email"] = "aisha.khan@webora-digital.supportpilot.example"
    with pytest.raises(ValueError):
        _validate_credentials_document(malformed)
