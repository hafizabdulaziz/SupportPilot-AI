"""Staff login validation and safe, non-enumerating error responses."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.company_access import set_company_access_code
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Company, CompanyMembership, User
from app.security import hash_password
from db_utils import drop_test_database, reset_test_database

client = TestClient(app)

PASSWORD = "Password123!"
ACCESS_CODE = "Company-Code-2026"


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 500)
    monkeypatch.setattr(settings, "login_account_rate_limit_per_minute", 500)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    client.cookies.clear()
    yield
    client.cookies.clear()
    drop_test_database(engine, Base)


def _messages(response) -> list[str]:
    detail = response.json().get("detail")
    assert isinstance(detail, list), response.text
    return [str(item.get("msg", "")) for item in detail]


def _create_staff_account() -> int:
    db = SessionLocal()
    try:
        user = User(
            email="employee@example.com",
            hashed_password=hash_password(PASSWORD),
            is_active=True,
        )
        db.add(user)
        db.flush()
        company = Company(name="Webora Digital", slug="webora-digital", status="active")
        set_company_access_code(company, ACCESS_CODE)
        db.add(company)
        db.flush()
        db.add(
            CompanyMembership(
                user_id=user.id,
                company_id=company.id,
                role="agent",
                status="active",
            )
        )
        db.commit()
        return user.id
    finally:
        db.close()


def test_login_rejects_empty_and_malformed_fields_with_safe_messages():
    cases = [
        ({"email": "", "password": PASSWORD}, "Value error, Email is required."),
        ({"email": "   ", "password": PASSWORD}, "Value error, Email is required."),
        (
            {"email": "not-an-email", "password": PASSWORD},
            "Value error, Enter a valid email address.",
        ),
        ({"email": "user@example.com", "password": ""}, "Value error, Password is required."),
        (
            {"email": "user@example.com", "password": "   "},
            "Value error, Password is required.",
        ),
    ]
    for payload, expected in cases:
        response = client.post("/api/auth/login", json=payload)
        assert response.status_code == 422, response.text
        assert expected in _messages(response)
        assert PASSWORD not in response.text


def test_login_missing_fields_is_rejected_without_internal_details():
    response = client.post("/api/auth/login", json={})
    assert response.status_code == 422
    messages = _messages(response)
    assert len(messages) == 2
    assert all(message == "Field required" for message in messages)
    assert "traceback" not in response.text.lower()


def test_login_company_access_code_validation_is_safe_and_trims_input():
    user_id = _create_staff_account()

    missing = client.post(
        "/api/auth/login",
        json={
            "email": "employee@example.com",
            "password": PASSWORD,
            "company_access_code": "   ",
        },
    )
    assert missing.status_code == 401
    assert missing.json()["detail"] == "Company access code is required."
    assert missing.headers.get("X-Company-Auth-Code") == "company_access_code_required"

    wrong = client.post(
        "/api/auth/login",
        json={
            "email": "employee@example.com",
            "password": PASSWORD,
            "company_access_code": "Wrong-Company-Code",
        },
    )
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "Invalid company access code."
    assert wrong.headers.get("X-Company-Auth-Code") == "company_access_code_invalid"
    assert PASSWORD not in wrong.text
    assert "Wrong-Company-Code" not in wrong.text

    accepted = client.post(
        "/api/auth/login",
        json={
            "email": " Employee@Example.com ",
            "password": PASSWORD,
            "company_access_code": f"  {ACCESS_CODE}  ",
        },
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["company_id"] == 1
    assert "refresh_token" not in accepted.text
    assert user_id == 1


def test_login_unknown_email_and_inactive_user_share_generic_401():
    _create_staff_account()
    db = SessionLocal()
    try:
        db.query(User).filter(User.id == 1).update({"is_active": False})
        db.commit()
    finally:
        db.close()

    responses = [
        client.post(
            "/api/auth/login",
            json={"email": "ghost@example.com", "password": "WrongPassword123!"},
        ),
        client.post(
            "/api/auth/login",
            json={"email": "employee@example.com", "password": "WrongPassword123!"},
        ),
        client.post(
            "/api/auth/login",
            json={"email": "employee@example.com", "password": PASSWORD},
        ),
    ]
    for response in responses:
        assert response.status_code == 401
        assert response.json()["detail"] == "Invalid email or password."
        assert "ghost@example.com" not in response.text
        assert "employee@example.com" not in response.text
        assert "WrongPassword123!" not in response.text
