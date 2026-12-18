"""Tests for Phase 9 company administration, dashboard, analytics and activity."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import auth_routes
from app.company_routes import _enforce_final_owner
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    AgentExecution,
    CompanyAuditEvent,
    CompanyMembership,
    KnowledgeBase,
    KnowledgeChunk,
    KnowledgeDocument,
    KnowledgeRetrievalLog,
    SupportFAQ,
    User,
    WebhookDelivery,
    WebhookEndpoint,
    WorkflowApproval,
    WorkflowExecution,
)
from app.security import hash_password
from db_utils import drop_test_database, reset_test_database

client = TestClient(app)
PASSWORD = "Password123!"
PASSWORD_HASH = hash_password(PASSWORD)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest.fixture(autouse=True)
def clean_db(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    monkeypatch.setattr(settings, "api_key", "test-secret-key")
    monkeypatch.setattr(settings, "rate_limit_per_minute", 500)
    monkeypatch.setattr(settings, "authenticated_rate_limit_per_minute", 500)
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 500)
    monkeypatch.setattr(settings, "login_account_rate_limit_per_minute", 500)
    monkeypatch.setattr(settings, "embedding_provider", "hashing")
    monkeypatch.setattr(settings, "embedding_model", "supportpilot-hash-v1")
    monkeypatch.setattr(settings, "hashing_embedding_dimension", 384)
    monkeypatch.setattr(settings, "knowledge_rag_enabled", False)
    monkeypatch.setattr(settings, "knowledge_storage_dir", str(tmp_path / "knowledge_storage"))
    monkeypatch.setattr(
        settings,
        "integration_encryption_key",
        "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=",
    )
    monkeypatch.setattr(settings, "integration_webhook_allowed_hosts", "hooks.internal.test")
    monkeypatch.setattr(settings, "n8n_webhook_secret", "")
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield
    drop_test_database(engine, Base)


def CompanyFactory(db, slug: str):
    from app.models import Company

    company = Company(name=f"Company {slug}", slug=slug, status="active")
    db.add(company)
    db.flush()
    return company


def seed_tenant(
    *, slug: str = "company-a", email: str = "owner-a@example.com", role: str = "owner"
) -> dict:
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=PASSWORD_HASH, is_active=True)
        db.add(user)
        db.flush()
        company = CompanyFactory(db, slug)
        db.add(
            CompanyMembership(
                user_id=user.id, company_id=company.id, role=role, status="active"
            )
        )
        db.add(
            SupportFAQ(
                company_id=company.id,
                category="general_support",
                question="Return policy?",
                answer="30 days.",
                keywords="return",
            )
        )
        db.commit()
        return {
            "user_id": user.id,
            "company_id": company.id,
            "email": email,
            "role": role,
            "slug": slug,
        }
    finally:
        db.close()


def add_user(company_id: int, email: str, role: str, status: str = "active") -> dict:
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=PASSWORD_HASH, is_active=True)
        db.add(user)
        db.flush()
        membership = CompanyMembership(
            user_id=user.id, company_id=company_id, role=role, status=status
        )
        db.add(membership)
        db.commit()
        return {
            "user_id": user.id,
            "membership_id": membership.id,
            "company_id": company_id,
            "email": email,
            "role": role,
        }
    finally:
        db.close()


def login(email: str) -> str:
    response = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Company profile
# ---------------------------------------------------------------------------


def test_company_profile_read_and_role_scoped_updates():
    tenant = seed_tenant()
    add_user(tenant["company_id"], "admin-a@example.com", "admin")
    add_user(tenant["company_id"], "agent-a@example.com", "agent")
    add_user(tenant["company_id"], "analyst-a@example.com", "analyst")
    owner = login(str(tenant["email"]))
    admin = login("admin-a@example.com")
    agent = login("agent-a@example.com")
    analyst = login("analyst-a@example.com")

    for token in (owner, admin, agent, analyst):
        response = client.get("/api/company", headers=headers(token))
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["id"] == tenant["company_id"]
        assert body["slug"] == "company-a"
        assert body["created_at"]
        assert body["member_count"] == 4

    assert client.get("/api/company").status_code == 401

    for token in (agent, analyst):
        denied = client.put(
            "/api/company", headers=headers(token), json={"name": "Renamed"}
        )
        assert denied.status_code == 403

    updated = client.put(
        "/api/company",
        headers=headers(admin),
        json={"name": "  Acme Support  ", "slug": "acme-support"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Acme Support"
    assert updated.json()["slug"] == "acme-support"

    # Unknown field / empty payload are rejected by the schema.
    assert (
        client.put(
            "/api/company", headers=headers(owner), json={"status": "suspended"}
        ).status_code
        == 422
    )
    assert client.put("/api/company", headers=headers(owner), json={}).status_code == 422

    other = seed_tenant(slug="company-b", email="owner-b@example.com")
    conflict = client.put(
        "/api/company", headers=headers(owner), json={"slug": "company-b"}
    )
    assert conflict.status_code == 409
    assert "slug" in conflict.json()["detail"].lower()

    # Company context still comes from the token, not a client field.
    assert (
        client.put(
            "/api/company",
            headers=headers(owner),
            json={"name": "X", "company_id": other["company_id"]},
        ).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# Team & membership management
# ---------------------------------------------------------------------------


def test_team_listing_and_invitation_lifecycle():
    tenant = seed_tenant()
    add_user(tenant["company_id"], "agent-a@example.com", "agent")
    # Only the invitee's current membership exists in this company; create a
    # second company where they are pending.
    second = seed_tenant(slug="company-b", email="owner-b@example.com")
    owner = login(str(tenant["email"]))
    invitee_token = login("agent-a@example.com")
    owner_b = login("owner-b@example.com")

    listed = client.get("/api/company/members", headers=headers(invitee_token))
    assert listed.status_code == 200
    members = listed.json()["members"]
    assert {m["email"] for m in members} == {
        "owner-a@example.com",
        "agent-a@example.com",
    }
    assert all("hashed_password" not in json.dumps(m) for m in members)
    assert PASSWORD_HASH not in listed.text

    # Invite an existing SupportPilot user into company B.
    invited = client.post(
        "/api/company/members",
        headers=headers(owner_b),
        json={"email": "agent-a@example.com", "role": "analyst"},
    )
    assert invited.status_code == 201, invited.text
    invite_body = invited.json()
    assert invite_body["status"] == "pending_invite"
    assert invite_body["role"] == "analyst"
    assert invite_body["is_self"] is False
    assert "token" not in json.dumps(invite_body).lower()

    duplicate = client.post(
        "/api/company/members",
        headers=headers(owner_b),
        json={"email": "agent-a@example.com", "role": "agent"},
    )
    assert duplicate.status_code == 409

    unknown = client.post(
        "/api/company/members",
        headers=headers(owner),
        json={"email": "nobody@example.com", "role": "agent"},
    )
    assert unknown.status_code == 404

    self_invite = client.post(
        "/api/company/members",
        headers=headers(owner),
        json={"email": str(tenant["email"]), "role": "agent"},
    )
    assert self_invite.status_code == 400

    denied = client.post(
        "/api/company/members",
        headers=headers(invitee_token),
        json={"email": "owner-b@example.com", "role": "agent"},
    )
    assert denied.status_code == 403

    # The invitee sees only their own pending invitations.
    own_invites = client.get("/api/company/invitations", headers=headers(invitee_token))
    assert own_invites.status_code == 200
    invitations = own_invites.json()["invitations"]
    assert len(invitations) == 1
    assert invitations[0]["company_id"] == second["company_id"]
    assert invitations[0]["company_name"]
    assert invitations[0]["membership_id"] == invite_body["membership_id"]

    other_invites = client.get("/api/company/invitations", headers=headers(owner_b))
    assert other_invites.json()["invitations"] == []

    # Another user cannot accept someone else's invitation.
    stolen = client.post(
        f"/api/company/invitations/{invite_body['membership_id']}/accept",
        headers=headers(owner),
    )
    assert stolen.status_code == 404

    accepted = client.post(
        f"/api/company/invitations/{invite_body['membership_id']}/accept",
        headers=headers(invitee_token),
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "active"

    me = client.get("/api/auth/me", headers=headers(invitee_token)).json()
    assert any(
        m["company_id"] == second["company_id"] and m["status"] == "active"
        for m in me["memberships"]
    )

    # Pending invite can also be declined.
    third = seed_tenant(slug="company-c", email="owner-c@example.com")
    owner_c = login("owner-c@example.com")
    invite_c = client.post(
        "/api/company/members",
        headers=headers(owner_c),
        json={"email": "agent-a@example.com", "role": "agent"},
    )
    assert invite_c.status_code == 201
    declined = client.post(
        f"/api/company/invitations/{invite_c.json()['membership_id']}/decline",
        headers=headers(invitee_token),
    )
    assert declined.status_code == 200
    assert declined.json()["status"] == "revoked"
    again = client.post(
        f"/api/company/invitations/{invite_c.json()['membership_id']}/decline",
        headers=headers(invitee_token),
    )
    assert again.status_code == 404
    assert third["company_id"] != tenant["company_id"]


def test_role_and_status_changes_with_privilege_boundaries():
    tenant = seed_tenant()
    admin = add_user(tenant["company_id"], "admin-a@example.com", "admin")
    agent = add_user(tenant["company_id"], "agent-a@example.com", "agent")
    owner_token = login(str(tenant["email"]))
    admin_token = login("admin-a@example.com")
    agent_token = login("agent-a@example.com")

    # Admin can manage agents but cannot grant owner/admin or touch owners.
    promote_owner = client.put(
        f"/api/company/members/{agent['membership_id']}",
        headers=headers(admin_token),
        json={"role": "owner"},
    )
    assert promote_owner.status_code == 403
    promote_admin = client.put(
        f"/api/company/members/{agent['membership_id']}",
        headers=headers(admin_token),
        json={"role": "admin"},
    )
    assert promote_admin.status_code == 403
    invite_admin = client.post(
        "/api/company/members",
        headers=headers(admin_token),
        json={"email": "owner2-a@example.com", "role": "admin"},
    )
    # Unknown email is checked after the role gate; an admin cannot invite admins.
    assert invite_admin.status_code == 403

    owner_membership_id = (
        client.get("/api/company/members", headers=headers(owner_token))
        .json()["members"][0]["membership_id"]
    )
    touch_owner = client.put(
        f"/api/company/members/{owner_membership_id}",
        headers=headers(admin_token),
        json={"role": "agent"},
    )
    assert touch_owner.status_code == 403

    # Owner promotes agent -> admin; the agent's existing token immediately
    # carries admin privileges because membership is re-read per request.
    promoted = client.put(
        f"/api/company/members/{agent['membership_id']}",
        headers=headers(owner_token),
        json={"role": "admin"},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["role"] == "admin"

    # Self-modification is rejected (no self-demotion/escalation).
    self_change = client.put(
        f"/api/company/members/{admin['membership_id']}",
        headers=headers(admin_token),
        json={"role": "owner"},
    )
    assert self_change.status_code == 403

    # Owner can demote the other admin back to agent; owner cannot demote self.
    demoted = client.put(
        f"/api/company/members/{agent['membership_id']}",
        headers=headers(owner_token),
        json={"role": "agent"},
    )
    assert demoted.status_code == 200
    assert demoted.json()["role"] == "agent"

    owner_self = client.put(
        f"/api/company/members/{owner_membership_id}",
        headers=headers(owner_token),
        json={"role": "agent"},
    )
    assert owner_self.status_code == 403

    # Suspension takes effect immediately for existing tokens.
    suspended = client.put(
        f"/api/company/members/{agent['membership_id']}",
        headers=headers(owner_token),
        json={"status": "suspended"},
    )
    assert suspended.status_code == 200
    blocked = client.get("/api/company", headers=headers(agent_token))
    assert blocked.status_code == 403

    # Reactivation restores access.
    reactivated = client.put(
        f"/api/company/members/{agent['membership_id']}",
        headers=headers(owner_token),
        json={"status": "active"},
    )
    assert reactivated.status_code == 200
    assert client.get("/api/company", headers=headers(agent_token)).status_code == 200

    # Invalid role/status values are rejected.
    assert (
        client.put(
            f"/api/company/members/{agent['membership_id']}",
            headers=headers(owner_token),
            json={"role": "superuser"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"/api/company/members/{agent['membership_id']}",
            headers=headers(owner_token),
            json={},
        ).status_code
        == 422
    )


def test_revoke_membership_and_final_owner_protection():
    tenant = seed_tenant()
    agent = add_user(tenant["company_id"], "agent-a@example.com", "agent")
    second_owner = add_user(tenant["company_id"], "owner2-a@example.com", "owner")
    owner_token = login(str(tenant["email"]))
    agent_token = login("agent-a@example.com")

    self_revoke = client.delete(
        f"/api/company/members/{tenant['user_id']}", headers=headers(owner_token)
    )
    assert self_revoke.status_code == 403

    revoked = client.delete(
        f"/api/company/members/{agent['membership_id']}", headers=headers(owner_token)
    )
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"
    assert client.get("/api/company", headers=headers(agent_token)).status_code == 403
    again = client.delete(
        f"/api/company/members/{agent['membership_id']}", headers=headers(owner_token)
    )
    assert again.status_code == 409

    # Second owner can be demoted by the first owner (one owner remains).
    demote_other = client.put(
        f"/api/company/members/{second_owner['membership_id']}",
        headers=headers(owner_token),
        json={"role": "admin"},
    )
    assert demote_other.status_code == 200

    # Direct unit check of the final-owner guard: a company with one active
    # owner cannot lose it even through internal call paths.
    db = SessionLocal()
    try:
        target = (
            db.query(CompanyMembership)
            .filter(
                CompanyMembership.company_id == tenant["company_id"],
                CompanyMembership.role == "owner",
            )
            .one()
        )
        with pytest.raises(HTTPException) as exc_info:
            _enforce_final_owner(db, target, new_role="agent", new_status=None)
        assert exc_info.value.status_code == 409
        # Status demotion is guarded too.
        with pytest.raises(HTTPException):
            _enforce_final_owner(db, target, new_role=None, new_status="suspended")
        # A second active owner makes the demotion safe.
        extra = User(
            email="owner3-a@example.com", hashed_password=PASSWORD_HASH, is_active=True
        )
        db.add(extra)
        db.flush()
        db.add(
            CompanyMembership(
                user_id=extra.id,
                company_id=tenant["company_id"],
                role="owner",
                status="active",
            )
        )
        db.commit()
        _enforce_final_owner(db, target, new_role="agent", new_status=None)
    finally:
        db.close()


def test_team_tenant_isolation():
    tenant_a = seed_tenant(slug="company-a", email="owner-a@example.com")
    tenant_b = seed_tenant(slug="company-b", email="owner-b@example.com")
    member_b = add_user(tenant_b["company_id"], "agent-b@example.com", "agent")
    token_a = login(str(tenant_a["email"]))
    token_b = login(str(tenant_b["email"]))

    list_a = client.get("/api/company/members", headers=headers(token_a))
    assert list_a.status_code == 200
    assert all(m["email"] != "agent-b@example.com" for m in list_a.json()["members"])

    for method, path, payload in (
        ("put", f"/api/company/members/{member_b['membership_id']}", {"role": "admin"}),
        ("delete", f"/api/company/members/{member_b['membership_id']}", None),
    ):
        response = getattr(client, method)(
            path, headers=headers(token_a), **({"json": payload} if payload else {})
        )
        assert response.status_code == 404, (method, response.text)
    db = SessionLocal()
    try:
        still_agent = (
            db.query(CompanyMembership)
            .filter(CompanyMembership.id == member_b["membership_id"])
            .one()
        )
        assert still_agent.role == "agent" and still_agent.status == "active"
    finally:
        db.close()

    # Company B profile is not visible through company A's token.
    profile_b = client.get("/api/company", headers=headers(token_b)).json()
    assert profile_b["id"] == tenant_b["company_id"]
    assert profile_b["id"] != tenant_a["company_id"]


# ---------------------------------------------------------------------------
# Dashboard summary & analytics
# ---------------------------------------------------------------------------


def seed_operational_data(tenant: dict, other_company_id: int) -> None:
    now = _utcnow()
    db = SessionLocal()
    try:
        for index, status_value in enumerate(("completed", "completed", "failed", "timed_out")):
            db.add(
                AgentExecution(
                    execution_id=f"agent-exec-{tenant['company_id']}-{index}",
                    request_id=f"req-{index}",
                    company_id=tenant["company_id"],
                    user_id=tenant["user_id"],
                    agent_id="customer_support",
                    status=status_value,
                    requires_human_review=status_value == "completed",
                    duration_ms=1000 + index * 500,
                    created_at=now - timedelta(days=1),
                    completed_at=now - timedelta(days=1),
                )
            )
        # Another tenant's execution must never appear in tenant A aggregates.
        db.add(
            AgentExecution(
                execution_id="agent-exec-other",
                request_id="req-other",
                company_id=other_company_id,
                user_id=tenant["user_id"],
                agent_id="order_support",
                status="failed",
                duration_ms=999,
                created_at=now,
            )
        )
        workflow = WorkflowExecution(
            execution_id="wf-exec-1",
            correlation_id="corr-1",
            company_id=tenant["company_id"],
            workflow_id="knowledge_search",
            workflow_version="1.0.0",
            status="requires_approval",
            trigger_source="api",
            side_effect="read_only",
            requires_approval=True,
            created_at=now,
        )
        db.add(workflow)
        db.add(
            WorkflowExecution(
                execution_id="wf-exec-2",
                correlation_id="corr-2",
                company_id=tenant["company_id"],
                workflow_id="knowledge_search",
                workflow_version="1.0.0",
                status="completed",
                trigger_source="api",
                side_effect="read_only",
                created_at=now - timedelta(days=3),
            )
        )
        db.add(
            WorkflowApproval(
                approval_id="approval-1",
                company_id=tenant["company_id"],
                workflow_id="knowledge_search",
                execution_id="wf-exec-1",
                status="pending",
                requested_by_user_id=tenant["user_id"],
            )
        )
        kb = KnowledgeBase(company_id=tenant["company_id"], name="Policies")
        db.add(kb)
        db.flush()
        document = KnowledgeDocument(
            company_id=tenant["company_id"],
            knowledge_base_id=kb.id,
            filename="policy.txt",
            storage_key="opaque-key",
            file_size=10,
            sha256="a" * 64,
            status="completed",
        )
        db.add(document)
        db.flush()
        db.add(
            KnowledgeChunk(
                company_id=tenant["company_id"],
                knowledge_base_id=kb.id,
                document_id=document.id,
                chunk_index=0,
                content="Policy content",
                char_count=14,
                embedding_provider="hashing",
                embedding_model="supportpilot-hash-v1",
                embedding_dimension=384,
                embedding_json="[]",
            )
        )
        db.add(
            KnowledgeRetrievalLog(
                company_id=tenant["company_id"],
                user_id=tenant["user_id"],
                source="search_api",
                top_k=5,
                result_count=1,
                status="ok",
                created_at=now - timedelta(hours=1),
            )
        )
        endpoint = WebhookEndpoint(
            endpoint_id=f"ep-{tenant['company_id']}",
            company_id=tenant["company_id"],
            name="CRM",
            is_active=True,
        )
        db.add(endpoint)
        db.add(
            WebhookDelivery(
                endpoint_id=endpoint.endpoint_id,
                company_id=tenant["company_id"],
                event_id="evt-1",
                event_type="ticket.created",
                payload_sha256="b" * 64,
                status="accepted",
                received_at=now - timedelta(hours=1),
            )
        )
        db.commit()
    finally:
        db.close()


def test_dashboard_summary_is_tenant_scoped_and_accurate():
    tenant = seed_tenant()
    other = seed_tenant(slug="company-b", email="owner-b@example.com")
    add_user(tenant["company_id"], "agent-a@example.com", "agent")
    add_user(tenant["company_id"], "pending-a@example.com", "analyst", status="pending_invite")
    seed_operational_data(tenant, other["company_id"])
    token = login(str(tenant["email"]))

    response = client.get("/api/dashboard/summary?days=30", headers=headers(token))
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["window_days"] == 30
    assert body["team"] == {
        "total_members": 3,
        "active_members": 2,
        "pending_invites": 1,
        "active_owners": 1,
    }
    assert body["agents"]["total_executions"] == 4
    assert body["agents"]["completed"] == 2
    assert body["agents"]["failed"] == 1
    assert body["agents"]["timed_out"] == 1
    assert body["agents"]["requires_human_review"] == 2
    assert body["agents"]["average_duration_ms"] == 1750.0
    assert body["agents"]["last_execution_at"] is not None
    assert body["workflows"]["total_executions"] == 2
    assert body["workflows"]["completed"] == 1
    assert body["workflows"]["requires_approval"] == 1
    assert body["workflows"]["pending_approvals"] == 1
    assert body["knowledge"]["knowledge_bases"] == 1
    assert body["knowledge"]["documents"] == 1
    assert body["knowledge"]["documents_completed"] == 1
    assert body["knowledge"]["chunks"] == 1
    assert body["knowledge"]["retrievals"] == 1
    assert body["webhooks"]["active_endpoints"] == 1
    assert body["webhooks"]["deliveries_received"] == 1
    assert len(body["integrations"]) == 3
    assert {item["id"] for item in body["integrations"]} == {
        "n8n_support",
        "ollama_local",
        "outbound_webhook",
    }
    unavailable_keys = {item["key"] for item in body["unavailable_metrics"]}
    assert unavailable_keys == {"support_conversations", "resolved_conversations"}
    unavailable_reasons = {
        item["key"]: item["reason"].lower() for item in body["unavailable_metrics"]
    }
    # Conversations are persisted server-side now; the dashboard must not keep
    # claiming they live in the browser.
    assert "browser" not in unavailable_reasons["support_conversations"]
    # Recent activity is present but does not leak another tenant's data.
    assert all("other" not in json.dumps(event).lower() for event in body["recent_activity"])

    # Other tenant does not see tenant A counts.
    other_token = login("owner-b@example.com")
    other_body = client.get(
        "/api/dashboard/summary?days=30", headers=headers(other_token)
    ).json()
    assert other_body["agents"]["total_executions"] == 1
    assert other_body["agents"]["failed"] == 1
    assert other_body["agents"]["average_duration_ms"] == 999.0
    assert other_body["workflows"]["total_executions"] == 0
    assert other_body["knowledge"]["documents"] == 0

    # Window bounds.
    assert (
        client.get("/api/dashboard/summary?days=0", headers=headers(token)).status_code
        == 422
    )
    assert (
        client.get("/api/dashboard/summary?days=91", headers=headers(token)).status_code
        == 422
    )
    assert client.get("/api/dashboard/summary").status_code == 401


def test_dashboard_analytics_daily_buckets_and_date_filtering():
    tenant = seed_tenant()
    other = seed_tenant(slug="company-b", email="owner-b@example.com")
    seed_operational_data(tenant, other["company_id"])
    token = login(str(tenant["email"]))

    response = client.get("/api/dashboard/analytics?days=7", headers=headers(token))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["window_days"] == 7
    assert len(body["points"]) == 7
    dates = [point["date"] for point in body["points"]]
    assert dates == sorted(dates)
    by_date = {point["date"]: point for point in body["points"]}
    yesterday = (_utcnow() - timedelta(days=1)).date().isoformat()
    three_days = (_utcnow() - timedelta(days=3)).date().isoformat()
    today = _utcnow().date().isoformat()
    assert by_date[yesterday]["agent_executions"] == 4
    assert by_date[yesterday]["agent_failures"] == 2
    assert by_date[three_days]["workflow_executions"] == 1
    assert by_date[today]["workflow_executions"] == 1
    assert by_date[today]["approvals_requested"] == 1
    assert sum(point["knowledge_retrievals"] for point in body["points"]) == 1

    short = client.get("/api/dashboard/analytics?days=1", headers=headers(token)).json()
    assert len(short["points"]) == 1
    assert short["points"][0]["date"] == today
    # 4-day-old workflow execution is outside a 1-day window.
    assert short["points"][0]["workflow_executions"] == 1

    other_body = client.get(
        "/api/dashboard/analytics?days=7", headers=headers(login("owner-b@example.com"))
    ).json()
    assert sum(point["agent_executions"] for point in other_body["points"]) == 1


def _add_agent_execution(tenant: dict, *, label: str, created_at: datetime) -> None:
    db = SessionLocal()
    try:
        db.add(
            AgentExecution(
                execution_id=f"bound-{label}-{tenant['company_id']}",
                request_id=f"req-{label}",
                company_id=tenant["company_id"],
                user_id=tenant["user_id"],
                agent_id="customer_support",
                status="completed",
                created_at=created_at,
                completed_at=created_at,
            )
        )
        db.commit()
    finally:
        db.close()


def test_analytics_window_boundaries_and_latest_ordering(monkeypatch):
    tenant = seed_tenant()
    token = login(str(tenant["email"]))
    fixed = datetime(2026, 12, 18, 12, 0, 0)
    monkeypatch.setattr("app.dashboard_routes._utcnow", lambda: fixed)

    window_start = datetime(2026, 12, 12, 0, 0, 0)  # first of 7 rendered days
    _add_agent_execution(tenant, label="at-start", created_at=window_start)
    _add_agent_execution(
        tenant, label="just-before", created_at=window_start - timedelta(seconds=1)
    )
    _add_agent_execution(
        tenant, label="latest", created_at=fixed - timedelta(minutes=5)
    )
    _add_agent_execution(
        tenant, label="future", created_at=datetime(2026, 12, 19, 0, 0, 0)
    )

    body = client.get(
        "/api/dashboard/analytics?days=7", headers=headers(token)
    ).json()
    assert [point["date"] for point in body["points"]] == [
        f"2026-12-{day}" for day in range(12, 19)
    ]
    by_date = {point["date"]: point for point in body["points"]}
    # Exactly the record at the first boundary is included; the one a second
    # earlier and a future-dated record are outside the rendered window.
    assert by_date["2026-12-12"]["agent_executions"] == 1
    assert by_date["2026-12-18"]["agent_executions"] == 1
    assert sum(point["agent_executions"] for point in body["points"]) == 2
    # Rows are ascending and the latest rendered row is today (UTC).
    assert body["points"][-1]["date"] == "2026-12-18"


def test_analytics_month_boundary_and_empty_dataset(monkeypatch):
    tenant = seed_tenant()
    token = login(str(tenant["email"]))
    monkeypatch.setattr(
        "app.dashboard_routes._utcnow", lambda: datetime(2026, 3, 1, 8, 30, 0)
    )

    body = client.get(
        "/api/dashboard/analytics?days=30", headers=headers(token)
    ).json()
    assert len(body["points"]) == 30
    assert body["points"][0]["date"] == "2026-01-31"
    assert body["points"][-1]["date"] == "2026-03-01"
    # An empty dataset is a real zero-filled window, not a missing response.
    assert all(
        point["agent_executions"] == 0
        and point["workflow_executions"] == 0
        and point["knowledge_retrievals"] == 0
        and point["approvals_requested"] == 0
        for point in body["points"]
    )


# ---------------------------------------------------------------------------
# Unified activity & audit visibility
# ---------------------------------------------------------------------------


def test_activity_visibility_filters_and_pagination():
    tenant = seed_tenant()
    add_user(tenant["company_id"], "agent-a@example.com", "agent")
    owner_token = login(str(tenant["email"]))
    agent_token = login("agent-a@example.com")

    # Generate membership/company audit events.
    client.put("/api/company", headers=headers(owner_token), json={"name": "Renamed Co"})
    invitee = add_user(tenant["company_id"], "new-a@example.com", "analyst", status="active")
    client.put(
        f"/api/company/members/{invitee['membership_id']}",
        headers=headers(owner_token),
        json={"role": "agent"},
    )

    # A secret must never appear in activity output.
    client.put(
        "/api/integrations/outbound_webhook/config",
        headers=headers(owner_token),
        json={"enabled": True, "config": {"endpoint_url": "https://hooks.internal.test/events"}},
    )
    secret = "activity-secret-value-123456"
    stored = client.put(
        "/api/integrations/outbound_webhook/credential",
        headers=headers(owner_token),
        json={"secret": secret},
    )
    assert stored.status_code == 200, stored.text

    owner_activity = client.get(
        "/api/dashboard/activity?limit=50&days=30", headers=headers(owner_token)
    )
    assert owner_activity.status_code == 200, owner_activity.text
    owner_events = owner_activity.json()["events"]
    actions = {event["action"] for event in owner_events}
    assert "company.profile_updated" in actions
    assert "membership.updated" in actions
    assert "integration.credential_set" in actions
    assert secret not in owner_activity.text
    membership_event = next(e for e in owner_events if e["action"] == "membership.updated")
    assert membership_event["type"] == "membership"
    assert membership_event["actor_email"] == "owner-a@example.com"
    assert "agent" in membership_event["summary"]

    # Operational roles do not see company/membership administration events.
    agent_activity = client.get(
        "/api/dashboard/activity?limit=50&days=30", headers=headers(agent_token)
    )
    assert agent_activity.status_code == 200
    agent_events = agent_activity.json()["events"]
    assert all(event["type"] not in ("membership", "company") for event in agent_events)
    assert any(event["type"] == "integration" for event in agent_events)
    denied = client.get(
        "/api/dashboard/activity?type=membership", headers=headers(agent_token)
    )
    assert denied.status_code == 403

    # Type filtering and pagination.
    filtered = client.get(
        "/api/dashboard/activity?type=integration&limit=10", headers=headers(owner_token)
    ).json()
    assert filtered["events"]
    assert all(event["type"] == "integration" for event in filtered["events"])

    first_page = client.get(
        "/api/dashboard/activity?limit=2&offset=0", headers=headers(owner_token)
    ).json()
    second_page = client.get(
        "/api/dashboard/activity?limit=2&offset=2", headers=headers(owner_token)
    ).json()
    assert len(first_page["events"]) == 2
    assert first_page["has_more"] is True
    assert {e["id"] for e in first_page["events"]}.isdisjoint(
        {e["id"] for e in second_page["events"]}
    )
    assert (
        client.get(
            "/api/dashboard/activity?limit=0", headers=headers(owner_token)
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/dashboard/activity?limit=101", headers=headers(owner_token)
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/dashboard/activity?type=unknown", headers=headers(owner_token)
        ).status_code
        == 400
    )


def test_activity_window_filter_excludes_old_events():
    tenant = seed_tenant()
    token = login(str(tenant["email"]))
    db = SessionLocal()
    try:
        old = CompanyAuditEvent(
            company_id=tenant["company_id"],
            actor_user_id=tenant["user_id"],
            action="company.profile_updated",
            resource_type="company",
            resource_id=str(tenant["company_id"]),
            status="active",
            metadata_json=json.dumps({"fields": ["name"]}),
            created_at=_utcnow() - timedelta(days=40),
        )
        db.add(old)
        db.commit()
    finally:
        db.close()

    recent = client.get(
        "/api/dashboard/activity?days=30&type=company", headers=headers(token)
    ).json()
    assert recent["events"] == []
    wider = client.get(
        "/api/dashboard/activity?days=60&type=company", headers=headers(token)
    ).json()
    assert len(wider["events"]) == 1
    assert wider["events"][0]["action"] == "company.profile_updated"


def test_dashboard_activity_tenant_isolation_for_audit_events():
    tenant_a = seed_tenant(slug="company-a", email="owner-a@example.com")
    tenant_b = seed_tenant(slug="company-b", email="owner-b@example.com")
    token_a = login(str(tenant_a["email"]))
    token_b = login(str(tenant_b["email"]))
    client.put("/api/company", headers=headers(token_a), json={"name": "Tenant A Co"})

    events_a = client.get(
        "/api/dashboard/activity?type=company", headers=headers(token_a)
    ).json()["events"]
    events_b = client.get(
        "/api/dashboard/activity?type=company", headers=headers(token_b)
    ).json()["events"]
    assert events_a and not events_b
    assert all(e["resource_id"] == str(tenant_a["company_id"]) for e in events_a)
