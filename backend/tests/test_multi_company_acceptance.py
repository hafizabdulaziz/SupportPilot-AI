"""Three-company acceptance test for the multi-tenant identity model.

Uses only a disposable test database. Verifies that a company is not a user,
that membership determines authorization, that conversations/memory never
cross tenant or user boundaries, and that invitation lifecycle and membership
removal are enforced by the backend.
"""

from __future__ import annotations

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
    monkeypatch.setattr(settings, "rate_limit_per_minute", 400)
    monkeypatch.setattr(settings, "authenticated_rate_limit_per_minute", 400)
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 200)
    monkeypatch.setattr(settings, "login_account_rate_limit_per_minute", 200)
    monkeypatch.setattr(settings, "invitation_ttl_hours", 168)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield


def seed_company(slug: str, owner_email: str) -> Dict[str, object]:
    db = SessionLocal()
    try:
        user = User(email=owner_email, hashed_password=PASSWORD_HASH, is_active=True)
        db.add(user)
        db.flush()
        company = Company(name=f"{slug.title()} Company", slug=slug, status="active")
        db.add(company)
        db.flush()
        membership = CompanyMembership(
            user_id=user.id, company_id=company.id, role="owner", status="active"
        )
        db.add(membership)
        db.commit()
        return {
            "company_id": company.id,
            "company_name": company.name,
            "owner_id": user.id,
            "owner_email": owner_email,
            "owner_membership_id": membership.id,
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


def me(token: str) -> dict:
    response = client.get("/api/auth/me", headers=headers(token))
    assert response.status_code == 200, response.text
    return response.json()


def test_three_companies_have_independent_identity_and_data():
    companies = {
        slug: seed_company(slug, f"owner-{slug}@example.com")
        for slug in ("abdul-aziz", "abdullah", "faizan")
    }
    tokens = {slug: login(str(data["owner_email"])) for slug, data in companies.items()}

    # A user is not a company: each session reports exactly its own company.
    for slug, data in companies.items():
        profile = me(tokens[slug])
        assert profile["company_id"] == data["company_id"]
        assert profile["company_name"] == data["company_name"]
        assert profile["role"] == "owner"
        assert [(m["company_id"], m["company_name"]) for m in profile["memberships"]] == [
            (data["company_id"], data["company_name"])
        ]

    # Each company owns an independent conversation and memory entry.
    artifacts: Dict[str, Dict[str, str]] = {}
    for slug in companies:
        conversation = client.post(
            "/api/conversations", headers=headers(tokens[slug]), json={}
        )
        assert conversation.status_code == 201, conversation.text
        memory = client.post(
            "/api/memory",
            headers=headers(tokens[slug]),
            json={"key": f"tenant_{slug.replace('-', '_')}", "value": slug},
        )
        assert memory.status_code == 201, memory.text
        artifacts[slug] = {"conversation_id": conversation.json()["id"]}

    for slug in companies:
        listing = client.get("/api/conversations", headers=headers(tokens[slug]))
        assert listing.status_code == 200
        assert [item["id"] for item in listing.json()["conversations"]] == [
            artifacts[slug]["conversation_id"]
        ]
        memories = client.get("/api/memory", headers=headers(tokens[slug])).json()
        assert [entry["key"] for entry in memories["memories"]] == [
            f"tenant_{slug.replace('-', '_')}"
        ]

        # No other company's conversation is readable, even with its id.
        for other in companies:
            if other == slug:
                continue
            denied = client.get(
                f"/api/conversations/{artifacts[other]['conversation_id']}",
                headers=headers(tokens[slug]),
            )
            assert denied.status_code == 404, denied.text


def test_invitation_registration_acceptance_expiry_revocation_and_removal():
    company_a = seed_company("company-a", "owner-a@example.com")
    company_b = seed_company("company-b", "owner-b@example.com")
    seed_company("company-c", "owner-c@example.com")
    owner_a = login("owner-a@example.com")
    owner_b = login("owner-b@example.com")

    # --- registration through a single-use link -------------------------
    created = client.post(
        "/api/invitations",
        headers=headers(owner_a),
        json={"email": "new.employee@example.com", "role": "agent"},
    )
    assert created.status_code == 201, created.text
    token = created.json()["invite_token"]
    assert token and token not in str(created.json().get("token_hash", ""))

    inspected = client.post("/api/invitations/inspect", json={"token": token})
    assert inspected.status_code == 200, inspected.text
    assert inspected.json()["company_name"] == company_a["company_name"]
    assert inspected.json()["requires_registration"] is True
    assert inspected.json()["email_hint"] == "n***@example.com"

    # Another company cannot list or revoke company A's invitation.
    other_list = client.get("/api/invitations", headers=headers(owner_b))
    assert other_list.json()["invitations"] == []
    other_revoke = client.delete(
        f"/api/invitations/{created.json()['id']}", headers=headers(owner_b)
    )
    assert other_revoke.status_code == 404

    registered = client.post(
        "/api/invitations/register",
        json={
            "token": token,
            "display_name": "New Employee",
            "password": NEW_PASSWORD,
        },
    )
    assert registered.status_code == 200, registered.text
    assert registered.json()["company_id"] == company_a["company_id"]

    # The invitation is single-use.
    replay = client.post(
        "/api/invitations/register",
        json={
            "token": token,
            "display_name": "Replay",
            "password": NEW_PASSWORD,
        },
    )
    assert replay.status_code == 404

    employee = login("new.employee@example.com", NEW_PASSWORD)
    employee_profile = me(employee)
    assert employee_profile["company_id"] == company_a["company_id"]
    assert employee_profile["role"] == "agent"

    # --- existing user joins another company and switches safely --------
    invite_b = client.post(
        "/api/invitations",
        headers=headers(owner_a),
        json={"email": "owner-b@example.com", "role": "analyst"},
    )
    assert invite_b.status_code == 201, invite_b.text
    token_b = invite_b.json()["invite_token"]

    accepted = client.post(
        "/api/invitations/accept", headers=headers(owner_b), json={"token": token_b}
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["company_id"] == company_a["company_id"]
    assert accepted.json()["role"] == "analyst"

    switched = client.post(
        "/api/auth/switch-company",
        headers=headers(owner_b),
        json={"company_id": company_a["company_id"]},
    )
    assert switched.status_code == 200, switched.text
    switched_token = switched.json()["access_token"]
    assert me(switched_token)["role"] == "analyst"

    # Switching back keeps the original membership intact.
    back = client.post(
        "/api/auth/switch-company",
        headers=headers(switched_token),
        json={"company_id": company_b["company_id"]},
    )
    assert back.status_code == 200, back.text
    assert me(back.json()["access_token"])["role"] == "owner"

    # --- revocation and expiry -----------------------------------------
    pending = client.post(
        "/api/invitations",
        headers=headers(owner_a),
        json={"email": "pending@example.com", "role": "agent"},
    ).json()
    revoked = client.delete(
        f"/api/invitations/{pending['id']}", headers=headers(owner_a)
    )
    assert revoked.status_code == 200, revoked.text
    assert (
        client.post(
            "/api/invitations/inspect", json={"token": pending["invite_token"]}
        ).status_code
        == 404
    )

    expiring = client.post(
        "/api/invitations",
        headers=headers(owner_a),
        json={"email": "expiring@example.com", "role": "agent"},
    ).json()
    db = SessionLocal()
    try:
        row = db.query(CompanyAccessInvitation).filter(
            CompanyAccessInvitation.id == expiring["id"]
        ).first()
        row.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(
            minutes=1
        )
        db.commit()
    finally:
        db.close()
    assert (
        client.post(
            "/api/invitations/inspect", json={"token": expiring["invite_token"]}
        ).status_code
        == 404
    )

    # --- membership removal revokes access ------------------------------
    members = client.get("/api/company/members", headers=headers(owner_a))
    assert members.status_code == 200, members.text
    employee_membership = next(
        member
        for member in members.json()["members"]
        if member["email"] == "new.employee@example.com"
    )
    removed = client.delete(
        f"/api/company/members/{employee_membership['membership_id']}",
        headers=headers(owner_a),
    )
    assert removed.status_code == 200, removed.text
    denied = client.get("/api/conversations", headers=headers(employee))
    assert denied.status_code == 403, denied.text
