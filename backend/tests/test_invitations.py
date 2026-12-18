"""Secure company access invitations: link onboarding, roles and isolation."""

from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Company, CompanyAccessInvitation, CompanyMembership, User
from app.security import hash_password
from db_utils import reset_test_database

client = TestClient(app)

PASSWORD = "Password123!"
PASSWORD_HASH = hash_password(PASSWORD)
NEW_PASSWORD = "InvitedPassword123!"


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
    monkeypatch.setattr(settings, "invitation_ttl_hours", 168)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield


def seed_tenant(
    *, slug: str = "company-a", email: str = "owner@example.com", role: str = "owner"
) -> Dict[str, object]:
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=PASSWORD_HASH, is_active=True)
        db.add(user)
        db.flush()
        company = Company(name=slug.replace("-", " ").title(), slug=slug, status="active")
        db.add(company)
        db.flush()
        db.add(
            CompanyMembership(
                user_id=user.id, company_id=company.id, role=role, status="active"
            )
        )
        db.commit()
        return {
            "user_id": user.id,
            "company_id": company.id,
            "company_name": company.name,
            "email": email,
        }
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


def create_invitation(token: str, email: str, role: str = "agent"):
    return client.post(
        "/api/invitations",
        headers=headers(token),
        json={"email": email, "role": role},
    )


def test_invitation_creation_requires_authentication_and_role_permissions():
    tenant = seed_tenant()
    admin = seed_tenant(slug="company-b", email="admin-b@example.com", role="admin")

    assert client.post(
        "/api/invitations", json={"email": "new@example.com", "role": "agent"}
    ).status_code == 401

    owner_token = login(str(tenant["email"]))
    admin_token = login(str(admin["email"]))

    # Only owners may mint admins.
    assert create_invitation(admin_token, "x@example.com", "admin").status_code == 403
    created = create_invitation(admin_token, "x@example.com", "agent")
    assert created.status_code == 201, created.text
    assert created.json()["invite_token"]
    assert created.json()["role"] == "agent"

    owner_admin = create_invitation(owner_token, "y@example.com", "admin")
    assert owner_admin.status_code == 201
    assert owner_admin.json()["role"] == "admin"


def test_invitation_registration_is_single_use_and_creates_membership():
    tenant = seed_tenant()
    owner_token = login(str(tenant["email"]))
    created = create_invitation(owner_token, "new-hire@example.com", "agent").json()
    raw_token = created["invite_token"]

    inspected = client.post("/api/invitations/inspect", json={"token": raw_token})
    assert inspected.status_code == 200, inspected.text
    assert inspected.json()["company_name"] == "Company A"
    assert inspected.json()["role"] == "agent"
    assert inspected.json()["requires_registration"] is True
    assert inspected.json()["email_hint"] == "n***@example.com"
    assert "new-hire@example.com" not in inspected.text

    registered = client.post(
        "/api/invitations/register",
        json={
            "token": raw_token,
            "display_name": "New Hire",
            "password": NEW_PASSWORD,
        },
    )
    assert registered.status_code == 200, registered.text
    assert registered.json()["email"] == "new-hire@example.com"
    assert registered.json()["company_id"] == tenant["company_id"]

    # Single use: neither inspect nor register accepts it again.
    assert client.post(
        "/api/invitations/inspect", json={"token": raw_token}
    ).status_code == 404
    assert client.post(
        "/api/invitations/register",
        json={"token": raw_token, "display_name": "Again", "password": NEW_PASSWORD},
    ).status_code == 404

    member_token = login("new-hire@example.com", NEW_PASSWORD)
    me = client.get("/api/auth/me", headers=headers(member_token)).json()
    assert me["company_id"] == tenant["company_id"]
    assert me["role"] == "agent"
    assert me["display_name"] == "New Hire"


def test_existing_user_accepts_invitation_and_can_switch_company():
    company_a = seed_tenant(slug="company-a", email="owner-a@example.com")
    company_b = seed_tenant(slug="company-b", email="owner-b@example.com")
    token_a = login("owner-a@example.com")
    token_b = login("owner-b@example.com")

    created = create_invitation(token_a, "owner-b@example.com", "analyst").json()
    raw_token = created["invite_token"]

    inspected = client.post("/api/invitations/inspect", json={"token": raw_token})
    assert inspected.json()["requires_registration"] is False

    accepted = client.post(
        "/api/invitations/accept", headers=headers(token_b), json={"token": raw_token}
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["company_id"] == company_a["company_id"]
    assert accepted.json()["role"] == "analyst"

    switched = client.post(
        "/api/auth/switch-company",
        headers=headers(token_b),
        json={"company_id": company_a["company_id"]},
    )
    assert switched.status_code == 200, switched.text
    new_token = switched.json()["access_token"]
    me = client.get("/api/auth/me", headers=headers(new_token)).json()
    assert me["company_id"] == company_a["company_id"]
    assert me["role"] == "analyst"

    # The original company membership is untouched.
    memberships = {
        (m["company_id"], m["company_name"], m["role"]) for m in me["memberships"]
    }
    assert (company_b["company_id"], company_b["company_name"], "owner") in memberships


def test_invitation_never_duplicates_an_existing_membership():
    company_a = seed_tenant(slug="company-a", email="owner-a@example.com")
    seed_tenant(slug="company-b", email="owner-b@example.com")
    token_a = login("owner-a@example.com")
    token_b = login("owner-b@example.com")

    # A legitimate cross-company invite creates exactly one membership.
    created = create_invitation(token_a, "owner-b@example.com").json()
    accepted = client.post(
        "/api/invitations/accept",
        headers=headers(token_b),
        json={"token": created["invite_token"]},
    )
    assert accepted.status_code == 200, accepted.text

    # Now that owner-b is an active member of company A, another invitation
    # for the same company is rejected instead of creating a duplicate row.
    duplicate = create_invitation(token_a, "owner-b@example.com")
    assert duplicate.status_code == 409, duplicate.text

    db = SessionLocal()
    try:
        rows = (
            db.query(CompanyMembership)
            .filter(
                CompanyMembership.company_id == company_a["company_id"],
                CompanyMembership.user_id
                == db.query(User.id).filter(User.email == "owner-b@example.com").scalar(),
            )
            .all()
        )
        assert len(rows) == 1
        assert rows[0].role == "agent"
    finally:
        db.close()

    # Even a previously minted pending invitation cannot duplicate an active
    # membership when accepted.
    raw = "duplicate-membership-token-0123456789abcdef"
    db = SessionLocal()
    try:
        owner_a_id = (
            db.query(User.id).filter(User.email == "owner-a@example.com").scalar()
        )
        db.add(
            CompanyAccessInvitation(
                company_id=company_a["company_id"],
                email="owner-b@example.com",
                role="analyst",
                token_hash=hashlib.sha256(raw.encode("utf-8")).hexdigest(),
                status="pending",
                invited_by_user_id=owner_a_id,
                expires_at=datetime.now(timezone.utc).replace(tzinfo=None)
                + timedelta(hours=1),
            )
        )
        db.commit()
    finally:
        db.close()
    duplicate_accept = client.post(
        "/api/invitations/accept", headers=headers(token_b), json={"token": raw}
    )
    assert duplicate_accept.status_code == 409, duplicate_accept.text


def test_invitation_revocation_expiry_and_cross_company_isolation():
    seed_tenant(slug="company-a", email="owner-a@example.com")
    seed_tenant(slug="company-b", email="owner-b@example.com")
    token_a = login("owner-a@example.com")
    token_b = login("owner-b@example.com")

    created = create_invitation(token_a, "revoked@example.com").json()
    raw_token = created["invite_token"]
    invitation_id = created["id"]

    # Another company cannot see or revoke it.
    list_b = client.get("/api/invitations", headers=headers(token_b)).json()
    assert list_b["invitations"] == []
    assert client.delete(
        f"/api/invitations/{invitation_id}", headers=headers(token_b)
    ).status_code == 404

    revoked = client.delete(
        f"/api/invitations/{invitation_id}", headers=headers(token_a)
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert client.post(
        "/api/invitations/inspect", json={"token": raw_token}
    ).status_code == 404

    second = create_invitation(token_a, "expired@example.com").json()
    db = SessionLocal()
    try:
        row = db.query(CompanyAccessInvitation).filter(
            CompanyAccessInvitation.id == second["id"]
        ).one()
        row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
        db.commit()
    finally:
        db.close()
    assert client.post(
        "/api/invitations/inspect", json={"token": second["invite_token"]}
    ).status_code == 404
    db = SessionLocal()
    try:
        assert db.query(CompanyAccessInvitation).filter(
            CompanyAccessInvitation.id == second["id"]
        ).one().status == "expired"
    finally:
        db.close()


def test_raw_invitation_token_is_never_logged(caplog):
    tenant = seed_tenant()
    token = login(str(tenant["email"]))
    with caplog.at_level(logging.INFO):
        created = create_invitation(token, "quiet@example.com").json()
        raw = created["invite_token"]
        client.post("/api/invitations/inspect", json={"token": raw})
    assert raw not in caplog.text
    assert "quiet@example.com" not in caplog.text
