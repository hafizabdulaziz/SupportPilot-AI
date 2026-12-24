"""Company-specific employee access code behavior.

Covers the second company credential on staff login, owner-only rotation and
tenant isolation between employees of different companies.
"""

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.company_access import (
    CompanyAccessError,
    set_company_access_code,
    set_demo_company_access_code,
)
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Company, CompanyMembership, User
from app.security import hash_password
from db_utils import drop_test_database, reset_test_database

client = TestClient(app)

ACCESS_CODE = "Webora-Demo-Code-2026"
PASSWORD = "Password123!"


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield
    drop_test_database(engine, Base)


def make_user(db, email="employee@example.com", is_active=True) -> User:
    user = User(
        email=email,
        hashed_password=hash_password(PASSWORD),
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_company(db, slug="webora", *, code=None) -> Company:
    company = Company(name=slug.title(), slug=slug, status="active")
    if code is not None:
        set_company_access_code(company, code)
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


def make_membership(
    db, user: User, company: Company, *, role="agent", status="active"
) -> CompanyMembership:
    membership = CompanyMembership(
        user_id=user.id,
        company_id=company.id,
        role=role,
        status=status,
    )
    db.add(membership)
    db.commit()
    db.refresh(membership)
    return membership


def login(*, email="employee@example.com", password=PASSWORD, code=None):
    payload = {"email": email, "password": password}
    if code is not None:
        payload["company_access_code"] = code
    return client.post("/api/auth/login", json=payload)


def test_company_code_is_hashed_and_never_returned():
    db = SessionLocal()
    try:
        company = make_company(db, code=ACCESS_CODE)
        company_id = company.id
        stored = company.access_code_hash
    finally:
        db.close()

    assert stored and stored != ACCESS_CODE
    assert stored.startswith("$argon2id$")

    # The profile endpoint exposes only a configured boolean.
    db = SessionLocal()
    try:
        user = make_user(db)
        make_membership(db, user, db.query(Company).filter(Company.id == company_id).first())
    finally:
        db.close()
    response = login(code=ACCESS_CODE)
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    profile = client.get("/api/company", headers={"Authorization": f"Bearer {token}"})
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert body["access_code_configured"] is True
    assert ACCESS_CODE not in profile.text


def test_login_requires_company_code_when_company_has_one():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, code=ACCESS_CODE)
        make_membership(db, user, company)
    finally:
        db.close()

    response = login()
    assert response.status_code == 401
    assert response.json()["detail"] == "Company access code is required."
    assert response.headers.get("X-Company-Auth-Code") == "company_access_code_required"


def test_login_rejects_invalid_company_code():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, code=ACCESS_CODE)
        make_membership(db, user, company)
    finally:
        db.close()

    response = login(code="Not-The-Company-Code-2026")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid company access code."
    assert response.headers.get("X-Company-Auth-Code") == "company_access_code_invalid"


def test_login_accepts_correct_company_code():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, code=ACCESS_CODE)
        make_membership(db, user, company)
        company_id = company.id
    finally:
        db.close()

    response = login(code=ACCESS_CODE)
    assert response.status_code == 200, response.text
    assert response.json()["company_id"] == company_id
    assert "access_token" in response.json()


def test_employee_cannot_use_another_companys_code():
    db = SessionLocal()
    try:
        user = make_user(db)
        own_company = make_company(db, slug="webora", code=ACCESS_CODE)
        other_company = make_company(db, slug="motionova", code="Motionova-Other-Code-2026")
        make_membership(db, user, own_company)
    finally:
        db.close()

    response = login(code="Motionova-Other-Code-2026")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid company access code."


def test_company_code_selects_matching_membership_for_multi_company_user():
    db = SessionLocal()
    try:
        user = make_user(db)
        first = make_company(db, slug="webora", code=ACCESS_CODE)
        second = make_company(db, slug="motionova", code="Motionova-Other-Code-2026")
        make_membership(db, user, first, role="agent")
        make_membership(db, user, second, role="admin")
        second_id = second.id
    finally:
        db.close()

    response = login(code="Motionova-Other-Code-2026")
    assert response.status_code == 200, response.text
    assert response.json()["company_id"] == second_id


def test_suspended_membership_cannot_authenticate_with_company_code():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, code=ACCESS_CODE)
        make_membership(db, user, company, status="suspended")
    finally:
        db.close()

    response = login(code=ACCESS_CODE)
    assert response.status_code == 403
    assert response.json()["detail"] == "User has no active company membership."


def test_inactive_employee_rejected_before_company_code():
    db = SessionLocal()
    try:
        user = make_user(db, is_active=False)
        company = make_company(db, code=ACCESS_CODE)
        make_membership(db, user, company)
    finally:
        db.close()

    response = login(code=ACCESS_CODE)
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid email or password."


def test_switch_company_requires_target_company_access_code():
    db = SessionLocal()
    try:
        user = make_user(db)
        first = make_company(db, slug="webora", code=ACCESS_CODE)
        second = make_company(db, slug="motionova", code="Motionova-Other-Code-2026")
        make_membership(db, user, first, role="agent")
        make_membership(db, user, second, role="agent")
        second_id = second.id
    finally:
        db.close()

    login_response = login(code=ACCESS_CODE)
    assert login_response.status_code == 200, login_response.text
    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    missing = client.post(
        "/api/auth/switch-company", headers=headers, json={"company_id": second_id}
    )
    assert missing.status_code == 401
    assert missing.json()["detail"] == "Company access code is required."
    assert missing.headers.get("X-Company-Auth-Code") == "company_access_code_required"

    invalid = client.post(
        "/api/auth/switch-company",
        headers=headers,
        json={"company_id": second_id, "company_access_code": "Wrong-Company-Code-2026"},
    )
    assert invalid.status_code == 401
    assert invalid.json()["detail"] == "Invalid company access code."

    allowed = client.post(
        "/api/auth/switch-company",
        headers=headers,
        json={
            "company_id": second_id,
            "company_access_code": "Motionova-Other-Code-2026",
        },
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["company_id"] == second_id


def _owner_token(db):
    user = make_user(db, email="owner@example.com")
    company = make_company(db, code=ACCESS_CODE)
    make_membership(db, user, company, role="owner")
    response = login(email="owner@example.com", code=ACCESS_CODE)
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def test_owner_can_rotate_company_access_code():
    db = SessionLocal()
    try:
        token = _owner_token(db)
    finally:
        db.close()

    new_code = "Webora-Rotated-Code-2026"
    response = client.put(
        "/api/company/access-code",
        headers={"Authorization": f"Bearer {token}"},
        json={"access_code": new_code},
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"success": True}
    assert new_code not in response.text

    old_code_response = login(email="owner@example.com", code=ACCESS_CODE)
    assert old_code_response.status_code == 401
    new_code_response = login(email="owner@example.com", code=new_code)
    assert new_code_response.status_code == 200, new_code_response.text


def test_admin_cannot_rotate_company_access_code():
    db = SessionLocal()
    try:
        user = make_user(db, email="admin@example.com")
        company = make_company(db, code=ACCESS_CODE)
        make_membership(db, user, company, role="admin")
    finally:
        db.close()
    token = login(email="admin@example.com", code=ACCESS_CODE).json()["access_token"]

    response = client.put(
        "/api/company/access-code",
        headers={"Authorization": f"Bearer {token}"},
        json={"access_code": "Webora-Rotated-Code-2026"},
    )
    assert response.status_code == 403


def test_legacy_company_without_code_allows_single_membership_bootstrap():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
    finally:
        db.close()

    response = login()
    assert response.status_code == 200, response.text


def test_production_access_code_policy_still_rejects_short_demo_codes():
    db = SessionLocal()
    try:
        company = make_company(db)
        with pytest.raises(CompanyAccessError):
            set_company_access_code(company, "48276193")
        with pytest.raises(CompanyAccessError):
            set_demo_company_access_code(company, "4827619")
        assert company.access_code_hash is None

        set_demo_company_access_code(company, "48276193")
        assert company.access_code_hash
        assert company.access_code_hash.startswith("$argon2id$")
    finally:
        db.close()
