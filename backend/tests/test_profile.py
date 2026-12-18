"""Profile, avatar and password lifecycle tests."""

from __future__ import annotations

import base64
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Company, CompanyMembership, User
from app.security import hash_password
from db_utils import reset_test_database

client = TestClient(app)

PASSWORD = "Password123!"
PASSWORD_HASH = hash_password(PASSWORD)
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Wl2ZQAAAABJRU5ErkJggg=="
)


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    monkeypatch.setattr(settings, "api_key", "test-secret-key")
    monkeypatch.setattr(settings, "rate_limit_per_minute", 200)
    monkeypatch.setattr(settings, "authenticated_rate_limit_per_minute", 200)
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 100)
    monkeypatch.setattr(settings, "login_account_rate_limit_per_minute", 100)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield


def seed_tenant(*, slug: str = "company-a", email: str = "owner@example.com") -> Dict[str, object]:
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=PASSWORD_HASH, is_active=True)
        db.add(user)
        db.flush()
        company = Company(name="Acme Support", slug=slug, status="active")
        db.add(company)
        db.flush()
        db.add(
            CompanyMembership(
                user_id=user.id, company_id=company.id, role="owner", status="active"
            )
        )
        db.commit()
        return {"user_id": user.id, "company_id": company.id, "email": email}
    finally:
        db.close()


def login(email: str, password: str = PASSWORD) -> str:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_profile_requires_authentication():
    assert client.get("/api/profile").status_code == 401
    assert client.patch("/api/profile", json={"display_name": "X"}).status_code == 401
    assert client.get("/api/profile/avatar").status_code == 401
    assert client.post("/api/profile/avatar").status_code == 401
    assert client.post(
        "/api/profile/password",
        json={"current_password": "x", "new_password": "y" * 12},
    ).status_code == 401


def test_profile_read_update_and_me_projection():
    tenant = seed_tenant()
    token = login(str(tenant["email"]))

    profile = client.get("/api/profile", headers=headers(token))
    assert profile.status_code == 200, profile.text
    body = profile.json()
    assert body["email"] == tenant["email"]
    assert body["display_name"] is None
    assert body["has_avatar"] is False
    assert body["role"] == "owner"
    assert body["company_name"] == "Acme Support"
    assert len(body["memberships"]) == 1
    assert body["memberships"][0]["company_name"] == "Acme Support"
    assert "hashed_password" not in profile.text
    assert "avatar_data" not in profile.text

    updated = client.patch(
        "/api/profile",
        headers=headers(token),
        json={"display_name": "  Abdul   Aziz  "},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["display_name"] == "Abdul Aziz"

    me = client.get("/api/auth/me", headers=headers(token)).json()
    assert me["display_name"] == "Abdul Aziz"
    assert me["email"] == tenant["email"]

    blank = client.patch(
        "/api/profile", headers=headers(token), json={"display_name": "   "}
    )
    assert blank.status_code == 422


def test_avatar_upload_validation_serving_and_removal():
    tenant = seed_tenant()
    token = login(str(tenant["email"]))

    uploaded = client.post(
        "/api/profile/avatar",
        headers=headers(token),
        files={"file": ("avatar.png", PNG_BYTES, "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["has_avatar"] is True
    assert uploaded.json()["avatar_updated_at"] is not None

    fetched = client.get("/api/profile/avatar", headers=headers(token))
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "image/png"
    assert fetched.headers["x-content-type-options"] == "nosniff"
    assert fetched.content == PNG_BYTES

    wrong_type = client.post(
        "/api/profile/avatar",
        headers=headers(token),
        files={"file": ("avatar.svg", b"<svg/>", "image/svg+xml")},
    )
    assert wrong_type.status_code == 400

    mismatched_magic = client.post(
        "/api/profile/avatar",
        headers=headers(token),
        files={"file": ("avatar.png", b"not a png", "image/png")},
    )
    assert mismatched_magic.status_code == 400

    oversized = client.post(
        "/api/profile/avatar",
        headers=headers(token),
        files={
            "file": (
                "big.png",
                b"\x89PNG\r\n\x1a\n" + b"0" * (1024 * 1024),
                "image/png",
            )
        },
    )
    assert oversized.status_code == 413

    removed = client.delete("/api/profile/avatar", headers=headers(token))
    assert removed.status_code == 200
    assert removed.json()["has_avatar"] is False
    assert client.get("/api/profile/avatar", headers=headers(token)).status_code == 404


def test_password_change_revokes_sessions_and_uses_new_password():
    tenant = seed_tenant()
    token = login(str(tenant["email"]))

    wrong = client.post(
        "/api/profile/password",
        headers=headers(token),
        json={"current_password": "wrong", "new_password": "NewPassword123!"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["detail"] == "Current password is incorrect."

    weak = client.post(
        "/api/profile/password",
        headers=headers(token),
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert weak.status_code == 422

    changed = client.post(
        "/api/profile/password",
        headers=headers(token),
        json={"current_password": PASSWORD, "new_password": "NewPassword123!"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json() == {"success": True, "sessions_revoked": True}

    # The old access token is revoked and the old password no longer works.
    assert client.get("/api/auth/me", headers=headers(token)).status_code == 401
    old_login = client.post(
        "/api/auth/login", json={"email": tenant["email"], "password": PASSWORD}
    )
    assert old_login.status_code == 401

    new_token = login(str(tenant["email"]), "NewPassword123!")
    assert client.get("/api/auth/me", headers=headers(new_token)).status_code == 200
