"""Conversation persistence, bounded context and explicit user memory."""

from __future__ import annotations

from typing import Dict

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    Company,
    CompanyMembership,
    Conversation,
    ConversationMessage,
    User,
    UserMemory,
)
from app.security import hash_password
from db_utils import reset_test_database

client = TestClient(app)

PASSWORD = "Password123!"
PASSWORD_HASH = hash_password(PASSWORD)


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
    monkeypatch.setattr(settings, "llm_context_messages", 20)
    monkeypatch.setattr(settings, "llm_max_context_chars", 12000)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield


def seed_tenant(*, slug: str, email: str) -> Dict[str, object]:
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
                user_id=user.id,
                company_id=company.id,
                role="owner",
                status="active",
            )
        )
        db.commit()
        return {
            "user_id": user.id,
            "company_id": company.id,
            "email": email,
        }
    finally:
        db.close()


def login(email: str) -> str:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def headers(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def execute(token: str, **payload):
    return client.post(
        "/api/agents/execute",
        headers=headers(token),
        json={"message": "Hello", **payload},
    )


def test_conversation_crud_is_persisted_and_user_scoped():
    tenant_a = seed_tenant(slug="company-a", email="owner-a@example.com")
    seed_tenant(slug="company-b", email="owner-b@example.com")
    token_a = login(str(tenant_a["email"]))
    token_b = login("owner-b@example.com")

    created = client.post("/api/conversations", headers=headers(token_a), json={})
    assert created.status_code == 201, created.text
    conversation_id = created.json()["id"]
    assert created.json()["title"] == "New conversation"

    listed = client.get("/api/conversations", headers=headers(token_a))
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["conversations"]] == [conversation_id]

    detail = client.get(
        f"/api/conversations/{conversation_id}", headers=headers(token_a)
    )
    assert detail.status_code == 200
    assert detail.json()["messages"] == []

    # Another user/company can neither list nor fetch it.
    assert client.get(
        "/api/conversations", headers=headers(token_b)
    ).json()["conversations"] == []
    assert client.get(
        f"/api/conversations/{conversation_id}", headers=headers(token_b)
    ).status_code == 404

    renamed = client.patch(
        f"/api/conversations/{conversation_id}",
        headers=headers(token_a),
        json={"title": "Billing question"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Billing question"

    deleted = client.delete(
        f"/api/conversations/{conversation_id}", headers=headers(token_a)
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"success": True}
    assert client.get(
        f"/api/conversations/{conversation_id}", headers=headers(token_a)
    ).status_code == 404


def test_agent_turns_persist_and_prior_context_reaches_the_llm(fake_llm_for_tests):
    tenant = seed_tenant(slug="company-a", email="owner-a@example.com")
    token = login(str(tenant["email"]))
    conversation_id = client.post(
        "/api/conversations", headers=headers(token), json={}
    ).json()["id"]

    first = execute(token, message="Hi", conversation_id=conversation_id)
    assert first.status_code == 200, first.text
    assert first.json()["conversation_id"] == conversation_id

    detail = client.get(
        f"/api/conversations/{conversation_id}", headers=headers(token)
    ).json()
    assert [message["role"] for message in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][0]["content"] == "Hi"
    assert detail["messages"][1]["content"] == "TEST-LLM response."

    second = execute(token, message="What is my name?", conversation_id=conversation_id)
    assert second.status_code == 200, second.text

    # The second LLM call received the earlier turn from the database.
    second_call_messages = [message.content for message in fake_llm_for_tests.calls[1][0]]
    assert "Hi" in second_call_messages
    assert "TEST-LLM response." in second_call_messages
    assert second_call_messages[-1] == "What is my name?"
    assert "Company A" in second_call_messages[0]

    detail = client.get(
        f"/api/conversations/{conversation_id}", headers=headers(token)
    ).json()
    assert len(detail["messages"]) == 4

    # Omitting conversation_id still works and creates a distinct conversation.
    auto = execute(token, message="Hello again")
    assert auto.status_code == 200
    assert auto.json()["conversation_id"]
    assert auto.json()["conversation_id"] != conversation_id


def test_conversation_context_is_bounded(monkeypatch, fake_llm_for_tests):
    tenant = seed_tenant(slug="company-a", email="owner-a@example.com")
    token = login(str(tenant["email"]))
    conversation_id = client.post(
        "/api/conversations", headers=headers(token), json={}
    ).json()["id"]

    monkeypatch.setattr(settings, "llm_context_messages", 2)
    execute(token, message="First message", conversation_id=conversation_id)
    execute(token, message="Second message", conversation_id=conversation_id)
    execute(token, message="Third message", conversation_id=conversation_id)

    last_call = [message.content for message in fake_llm_for_tests.calls[-1][0]]
    # Two prior turns at most, plus the system prompt and current message.
    assert "First message" not in last_call
    assert "Second message" in last_call
    assert last_call[-1] == "Third message"


def test_memory_crud_is_user_scoped_injected_and_really_deleted(fake_llm_for_tests):
    tenant_a = seed_tenant(slug="company-a", email="owner-a@example.com")
    seed_tenant(slug="company-b", email="owner-b@example.com")
    token_a = login(str(tenant_a["email"]))
    token_b = login("owner-b@example.com")

    saved = client.post(
        "/api/memory",
        headers=headers(token_a),
        json={"key": "preferred_name", "value": "Abdul Aziz"},
    )
    assert saved.status_code == 201, saved.text
    memory_id = saved.json()["id"]

    assert len(
        client.get("/api/memory", headers=headers(token_a)).json()["memories"]
    ) == 1
    assert client.get("/api/memory", headers=headers(token_b)).json()["memories"] == []

    # A different user cannot delete another user's memory.
    assert client.delete(
        f"/api/memory/{memory_id}", headers=headers(token_b)
    ).status_code == 404

    execute(token_a, message="Hi")
    system_prompt = fake_llm_for_tests.calls[-1][0][0].content
    assert "preferred_name: Abdul Aziz" in system_prompt

    deleted = client.delete(f"/api/memory/{memory_id}", headers=headers(token_a))
    assert deleted.status_code == 200
    db = SessionLocal()
    try:
        assert db.query(UserMemory).count() == 0
    finally:
        db.close()

    execute(token_a, message="Hi again")
    assert "preferred_name: Abdul Aziz" not in fake_llm_for_tests.calls[-1][0][0].content


def test_failed_execution_leaves_no_orphan_user_message_and_retry_is_clean(
    fake_llm_for_tests,
):
    from app.agents.contracts import AgentExecutionError
    from app.agents.orchestrator import orchestrator

    tenant = seed_tenant(slug="company-a", email="owner-a@example.com")
    token = login(str(tenant["email"]))
    conversation_id = client.post(
        "/api/conversations", headers=headers(token), json={}
    ).json()["id"]

    original_execute = orchestrator.execute
    attempts = {"count": 0}

    def fail_once(*args, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise AgentExecutionError("simulated failure", error_code="provider_error")
        return original_execute(*args, **kwargs)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(orchestrator, "execute", fail_once)
        failed = execute(token, message="Hi", conversation_id=conversation_id)
        assert failed.status_code == 502, failed.text

    detail = client.get(
        f"/api/conversations/{conversation_id}", headers=headers(token)
    ).json()
    assert detail["messages"] == []

    retried = execute(token, message="Hi", conversation_id=conversation_id)
    assert retried.status_code == 200, retried.text
    detail = client.get(
        f"/api/conversations/{conversation_id}", headers=headers(token)
    ).json()
    assert [message["role"] for message in detail["messages"]] == ["user", "assistant"]
    assert detail["messages"][0]["content"] == "Hi"
    assert detail["messages"][1]["content"] == "TEST-LLM response."


def test_deleting_a_conversation_removes_its_messages():
    tenant = seed_tenant(slug="company-a", email="owner-a@example.com")
    token = login(str(tenant["email"]))
    conversation_id = client.post(
        "/api/conversations", headers=headers(token), json={}
    ).json()["id"]
    execute(token, message="Hi", conversation_id=conversation_id)

    db = SessionLocal()
    try:
        assert db.query(ConversationMessage).count() == 2
    finally:
        db.close()

    assert client.delete(
        f"/api/conversations/{conversation_id}", headers=headers(token)
    ).status_code == 200

    db = SessionLocal()
    try:
        assert db.query(Conversation).count() == 0
        assert db.query(ConversationMessage).count() == 0
    finally:
        db.close()
