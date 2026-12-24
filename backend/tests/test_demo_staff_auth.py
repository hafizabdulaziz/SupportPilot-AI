"""End-to-end staff authentication for all ten seeded demo employees.

Exercises the real login endpoint against a disposable SQLite test database,
including company context, roles and negative credential cases, without
leaving authenticated sessions alive.
"""

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.demo_catalogue import DEMO_CATALOGUE
from app.demo_staff_seed import (
    DEMO_EMPLOYEES,
    build_credentials_document,
    employee_email,
    seed_demo_staff,
)
from app.main import app
from app.models import Company, CompanyMembership, User
from db_utils import drop_test_database, reset_test_database

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 500)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield
    drop_test_database(engine, Base)


def _seed():
    data = build_credentials_document()
    db = SessionLocal()
    try:
        seed_demo_staff(db, data)
        companies = {
            c.slug: (c.id, c.name)
            for c in db.query(Company)
            .filter(Company.slug.in_(list(DEMO_CATALOGUE)))
            .all()
        }
    finally:
        db.close()
    return data, companies


def _login(email, password, code=None):
    payload = {"email": email, "password": password}
    if code is not None:
        payload["company_access_code"] = code
    return client.post("/api/auth/login", json=payload)


def test_all_ten_demo_employees_authenticate_with_correct_company_role_and_context():
    data, companies = _seed()

    for slug, local_part, display_name, role in DEMO_EMPLOYEES:
        email = employee_email(local_part, slug)
        password = data["employees"][email]["password"]
        code = data["companies"][slug]["access_code"]
        auth_routes.auth_limiter.reset()

        response = _login(email, password, code)
        assert response.status_code == 200, f"login failed for {local_part}: {response.status_code}"
        body = response.json()
        company_id, company_name = companies[slug]
        assert body["company_id"] == company_id
        assert "refresh_token" not in body
        token = body["access_token"]

        me = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert me.status_code == 200
        profile = me.json()
        assert profile["email"] == email
        assert profile["display_name"] == display_name
        assert profile["role"] == role
        assert profile["company_id"] == company_id
        assert profile["company_name"] == company_name
        assert len(profile["memberships"]) == 1
        membership = profile["memberships"][0]
        assert membership["company_id"] == company_id
        assert membership["role"] == role
        assert membership["status"] == "active"

        logout = client.post(
            "/api/auth/logout",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert logout.status_code == 200
        revoked = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert revoked.status_code == 401


def test_previous_long_demo_emails_are_replaced_and_cannot_authenticate():
    data, _companies = _seed()

    for slug, local_part, _name, _role in DEMO_EMPLOYEES:
        new_email = employee_email(local_part, slug)
        old_email = f"{local_part}@{slug}.supportpilot.example"
        assert new_email != old_email
        assert new_email.endswith("@gmail.com")
        password = data["employees"][new_email]["password"]
        code = data["companies"][slug]["access_code"]

        auth_routes.auth_limiter.reset()
        auth_routes.reset_login_throttle()
        response = _login(old_email, password, code)
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password."


def test_wrong_company_code_wrong_password_and_missing_code_are_rejected_for_all_ten():
    data, _companies = _seed()
    slugs = list(DEMO_CATALOGUE)

    for index, (slug, local_part, _name, _role) in enumerate(DEMO_EMPLOYEES):
        email = employee_email(local_part, slug)
        password = data["employees"][email]["password"]
        code = data["companies"][slug]["access_code"]
        other_slug = slugs[(slugs.index(slug) + 1) % len(slugs)]
        other_code = data["companies"][other_slug]["access_code"]
        assert other_code != code

        auth_routes.auth_limiter.reset()
        auth_routes.reset_login_throttle()
        wrong_code = _login(email, password, other_code)
        assert wrong_code.status_code == 401
        assert wrong_code.json()["detail"] == "Invalid company access code."
        assert wrong_code.headers.get("X-Company-Auth-Code") == "company_access_code_invalid"

        wrong_password = _login(email, f"{password}X", code)
        assert wrong_password.status_code == 401
        assert wrong_password.json()["detail"] == "Invalid email or password."

        missing_code = _login(email, password)
        assert missing_code.status_code == 401
        assert missing_code.json()["detail"] == "Company access code is required."
        assert missing_code.headers.get("X-Company-Auth-Code") == "company_access_code_required"


def test_inactive_memberships_and_inactive_users_cannot_authenticate():
    data, _companies = _seed()

    db = SessionLocal()
    try:
        db.query(CompanyMembership).update({"status": "suspended"})
        db.commit()
    finally:
        db.close()

    for slug, local_part, _name, _role in DEMO_EMPLOYEES:
        email = employee_email(local_part, slug)
        password = data["employees"][email]["password"]
        code = data["companies"][slug]["access_code"]
        auth_routes.auth_limiter.reset()
        auth_routes.reset_login_throttle()
        response = _login(email, password, code)
        assert response.status_code == 403
        assert response.json()["detail"] == "User has no active company membership."

    db = SessionLocal()
    try:
        db.query(CompanyMembership).update({"status": "active"})
        first_slug, first_local, _name, _role = DEMO_EMPLOYEES[0]
        first_email = employee_email(first_local, first_slug)
        user = db.query(User).filter(User.email == first_email).one()
        user.is_active = False
        db.commit()
    finally:
        db.close()

    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    inactive_user = _login(
        first_email,
        data["employees"][first_email]["password"],
        data["companies"][first_slug]["access_code"],
    )
    assert inactive_user.status_code == 401
    assert inactive_user.json()["detail"] == "Invalid email or password."
