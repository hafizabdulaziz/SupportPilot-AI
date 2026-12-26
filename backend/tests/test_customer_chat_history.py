"""Persistent multi-conversation customer chat: titles, isolation and history.

Uses the same disposable SQLite/test-mailbox pattern as test_customer_platform.
"""

from __future__ import annotations

import json
from typing import Dict, List

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.config import settings
from app.customers import accounts as accounts_module
from app.customers import relationships, support as support_module
from app.customers.conversation_titles import (
    DEFAULT_CONVERSATION_TITLE,
    generate_conversation_title,
    sanitize_manual_title,
)
from app.database import Base, SessionLocal, engine
from app.demo_seed import seed_demo_data
from app.discovery import assistant as discovery_assistant_module
from app.llm.contracts import LLMResponse
from app.main import app
from app.models import (
    Company,
    CustomerAccount,
    CustomerCompanyRelationship,
    CustomerConversation,
    CustomerOrder,
)
from db_utils import reset_test_database

client = TestClient(app)
PASSWORD = "CustomerPass123!"


class Mailbox:
    def __init__(self) -> None:
        self.sent: List[dict] = []

    def send_verification_code(self, to_email, code, *, ttl_minutes, full_name=None):
        self.sent.append({"to": to_email, "code": code})


class FakeLLM:
    def __init__(self) -> None:
        self.calls: List[tuple] = []

    def chat(self, messages, **kwargs):
        self.calls.append(tuple(messages))
        return LLMResponse(
            content="TEST-AI grounded answer.",
            model="test-model",
            provider="test",
            duration_ms=1,
        )


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    monkeypatch.setattr(settings, "api_key", "test-secret-key")
    for attr in (
        "rate_limit_per_minute",
        "authenticated_rate_limit_per_minute",
        "auth_rate_limit_per_minute",
        "login_account_rate_limit_per_minute",
    ):
        monkeypatch.setattr(settings, attr, 500)
    monkeypatch.setattr(settings, "customer_otp_resend_cooldown_seconds", 0)
    monkeypatch.setattr(settings, "cors_origins", "http://localhost:5173")
    mailbox = Mailbox()
    fake = FakeLLM()
    monkeypatch.setattr(accounts_module, "email_service", mailbox)
    monkeypatch.setattr(support_module, "llm_service", fake)
    monkeypatch.setattr(discovery_assistant_module, "llm_service", fake)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    client.cookies.clear()
    db = SessionLocal()
    try:
        seed_demo_data(db)
    finally:
        db.close()
    yield {"mailbox": mailbox, "fake_llm": fake}
    client.cookies.clear()


def auth(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def register_and_login(email: str, mailbox: Mailbox) -> str:
    created = client.post(
        "/api/customer/auth/register",
        json={"full_name": "Chat Customer", "email": email, "password": PASSWORD},
    )
    assert created.status_code == 201, created.text
    code = mailbox.sent[-1]["code"]
    verified = client.post("/api/customer/auth/verify-email", json={"email": email, "code": code})
    assert verified.status_code == 200, verified.text
    token = verified.json()["access_token"]
    client.cookies.clear()
    return token


def company_id_by_slug(slug: str) -> int:
    db = SessionLocal()
    try:
        return db.query(Company).filter(Company.slug == slug).one().id
    finally:
        db.close()


def make_relationship(email: str, slug: str) -> dict:
    from app.models import Company

    db = SessionLocal()
    try:
        account = db.query(CustomerAccount).filter(CustomerAccount.email == email).one()
        company = db.query(Company).filter(Company.slug == slug).one()
        rel = relationships.get_or_create_relationship(db, account, company)
        return {
            "id": rel.id,
            "company_id": company.id,
            "code": rel.customer_code,
            "customer_id": rel.company_customer_id,
        }
    finally:
        db.close()


def events(response) -> List[dict]:
    return [json.loads(line) for line in response.text.splitlines() if line.strip()]


def test_generated_titles_are_concise_and_never_leak_sensitive_values():
    assert generate_conversation_title("My name is Abdul Aziz.") == "Abdul Aziz"
    assert generate_conversation_title("Mera naam Abdul Aziz hai") == "Abdul Aziz"
    assert generate_conversation_title("I want to buy a website for my shop") == "Buy a Website"
    assert generate_conversation_title("Who is the owner of Brandora Group?") == "Company Owner"
    assert generate_conversation_title("What services does Webora offer?") == "Company Services"
    assert generate_conversation_title("Where is my order?") == "Existing Order Help"
    assert generate_conversation_title("How much does the Logo Essentials package cost?") == "Company Pricing"
    sensitive_title = generate_conversation_title("Email me at private@example.com or call +1 555 123 4567")
    assert sensitive_title == "Contact Details"
    assert "private@example.com" not in sensitive_title and "555" not in sensitive_title
    assert generate_conversation_title("   ") == DEFAULT_CONVERSATION_TITLE
    assert sanitize_manual_title("Reach me at secret@example.com") == "Reach me at"
    assert sanitize_manual_title("   ") is None


def test_company_conversations_are_independent_persistent_and_paginated(clean_db):
    token = register_and_login("chat.alpha@example.com", clean_db["mailbox"])
    token_b = register_and_login("chat.beta@example.com", clean_db["mailbox"])
    company = company_id_by_slug("webora-digital")
    rel = make_relationship("chat.alpha@example.com", "webora-digital")

    created_ids = []
    for _ in range(2):
        response = client.post(
            "/api/customer/conversations",
            headers=auth(token),
            json={"assistant_type": "company_support", "company_id": company},
        )
        assert response.status_code == 201, response.text
        created_ids.append(response.json()["id"])
    first_id, second_id = created_ids
    assert first_id != second_id

    general = client.post(
        "/api/customer/conversations",
        headers=auth(token),
        json={"assistant_type": "general"},
    )
    assert general.status_code == 201
    general_id = general.json()["id"]

    first_stream = client.post(
        f"/api/customer/companies/{company}/support/stream",
        headers=auth(token),
        json={"message": "Who is the owner of Webora Digital?", "conversation_id": first_id},
    )
    assert first_stream.status_code == 200, first_stream.text
    first_events = events(first_stream)
    assert [item["type"] for item in first_events] == ["meta", "delta", "done"]
    assert first_events[0]["conversation_id"] == first_id
    assert first_events[0]["title"] == "Company Owner"

    # Second conversation starts empty and receives only its own messages.
    second_history = client.get(
        f"/api/customer/conversations/{second_id}/messages",
        headers=auth(token),
    ).json()
    assert second_history["messages"] == []
    assert second_history["conversation"]["title"] == DEFAULT_CONVERSATION_TITLE

    for index in range(3):
        response = client.post(
            f"/api/customer/companies/{company}/support/stream",
            headers=auth(token),
            json={
                "message": f"Tell me about Webora services #{index}",
                "conversation_id": second_id,
            },
        )
        assert response.status_code == 200, response.text
        response_events = events(response)
        assert [item["type"] for item in response_events] == ["meta", "delta", "done"]
    assert response_events[0]["title"] in ("Company Services", "Company Pricing")

    detail = client.get(
        f"/api/customer/conversations/{second_id}/messages",
        headers=auth(token),
    ).json()
    assert detail["total_messages"] == 6
    assert detail["has_more"] is False
    assert [item["role"] for item in detail["messages"]] == [
        "user", "assistant", "user", "assistant", "user", "assistant"
    ]
    assert all(item["created_at"] for item in detail["messages"])
    assert [item["id"] for item in detail["messages"]] == sorted(
        item["id"] for item in detail["messages"]
    )

    # Backward pagination: latest 2, then older 2, then oldest 2.
    page1 = client.get(
        f"/api/customer/conversations/{second_id}/messages?limit=2",
        headers=auth(token),
    ).json()
    assert page1["has_more"] is True and page1["next_before_id"] is not None
    page2 = client.get(
        f"/api/customer/conversations/{second_id}/messages?limit=2&before_id={page1['next_before_id']}",
        headers=auth(token),
    ).json()
    page3 = client.get(
        f"/api/customer/conversations/{second_id}/messages?limit=2&before_id={page2['next_before_id']}",
        headers=auth(token),
    ).json()
    assert sorted(item["id"] for item in page1["messages"] + page2["messages"] + page3["messages"]) == [
        item["id"] for item in detail["messages"]
    ]
    assert page3["has_more"] is False

    # Legacy company support history endpoint reflects the most recent conversation.
    legacy = client.get(
        f"/api/customer/companies/{company}/support/history?conversation_id={first_id}",
        headers=auth(token),
    ).json()["messages"]
    assert len(legacy) == 2
    assert "Webora" in legacy[0]["content"] or "owner" in legacy[0]["content"].lower()

    # Company context/genuine history reaches the model only from this thread.
    prompts = [call[0].content for call in clean_db["fake_llm"].calls]
    assert any("Hassan Raza" in prompt for prompt in prompts)
    assert all(rel["code"] not in prompt for prompt in prompts)

    # List filters and recent-first ordering.
    company_list = client.get(
        "/api/customer/conversations?assistant_type=company_support",
        headers=auth(token),
    ).json()
    assert {item["id"] for item in company_list["conversations"]} == {first_id, second_id}
    assert company_list["conversations"][0]["id"] == second_id
    assert company_list["conversations"][0]["company_name"] == "Webora Digital"
    general_list = client.get(
        "/api/customer/conversations?assistant_type=general",
        headers=auth(token),
    ).json()
    assert [item["id"] for item in general_list["conversations"]] == [general_id]

    # Cross-customer and cross-assistant isolation.
    for path, method, body in [
        (f"/api/customer/conversations/{first_id}/messages", "GET", None),
        (f"/api/customer/conversations/{first_id}", "PATCH", {"title": "Hijacked"}),
        (f"/api/customer/conversations/{first_id}", "DELETE", None),
        (f"/api/customer/companies/{company}/support/stream", "POST", {"message": "hi", "conversation_id": first_id}),
        ("/api/customer/discovery/stream", "POST", {"message": "hi", "conversation_id": first_id}),
    ]:
        denied = client.request(method, path, headers=auth(token_b), json=body)
        assert denied.status_code == 404, (path, denied.status_code, denied.text)
    assert client.get("/api/customer/conversations", headers=auth(token_b)).json()["conversations"] == []
    assert client.post(
        "/api/customer/discovery/stream",
        headers=auth(token),
        json={"message": "hi", "conversation_id": first_id},
    ).status_code == 404

    # Rename and search.
    renamed = client.patch(
        f"/api/customer/conversations/{first_id}",
        headers=auth(token),
        json={"title": "Owner Research"},
    )
    assert renamed.status_code == 200 and renamed.json()["title"] == "Owner Research"
    searched = client.get(
        "/api/customer/conversations?search=Owner",
        headers=auth(token),
    ).json()
    assert [item["id"] for item in searched["conversations"]] == [first_id]


def test_general_conversation_persists_context_and_delete_keeps_business_data(clean_db):
    token = register_and_login("chat.general@example.com", clean_db["mailbox"])
    token_b = register_and_login("chat.other@example.com", clean_db["mailbox"])
    company = company_id_by_slug("brandora-group")
    relationship = make_relationship("chat.general@example.com", "brandora-group")

    created = client.post(
        "/api/customer/conversations",
        headers=auth(token),
        json={"assistant_type": "general"},
    )
    assert created.status_code == 201, created.text
    general_id = created.json()["id"]

    first = client.post(
        "/api/customer/discovery/stream",
        headers=auth(token),
        json={"message": "I need a logo and brand identity", "conversation_id": general_id},
    )
    assert first.status_code == 200, first.text
    first_events = events(first)
    assert [item["type"] for item in first_events] == ["meta", "delta", "done"]
    assert first_events[0]["title"] == "Buy a Logo"
    assert first_events[-1]["recommendations"]

    second = client.post(
        "/api/customer/discovery/stream",
        headers=auth(token),
        json={"message": "How much does it cost?", "conversation_id": general_id},
    )
    assert second.status_code == 200, second.text
    second_events = events(second)
    assert second_events[0]["title"] == "Buy a Logo"  # generated once
    prompt = "\n".join(message.content for message in clean_db["fake_llm"].calls[-1])
    assert "I need a logo and brand identity" in prompt
    assert "TEST-AI grounded answer." in prompt
    assert relationship["code"] not in prompt

    messages = client.get(
        f"/api/customer/conversations/{general_id}/messages",
        headers=auth(token),
    ).json()
    assert [item["role"] for item in messages["messages"]] == ["user", "assistant", "user", "assistant"]
    assert messages["messages"][1]["intent"] == "discovery"

    # An intentional order linked to this conversation must survive chat deletion.
    company_conv = client.post(
        "/api/customer/conversations",
        headers=auth(token),
        json={"assistant_type": "company_support", "company_id": company},
    ).json()["id"]
    draft = client.post(
        f"/api/customer/companies/{company}/support/stream",
        headers=auth(token),
        json={
            "message": "I want to order the Logo Essentials package",
            "conversation_id": company_conv,
        },
    )
    assert draft.status_code == 200, draft.text
    draft_events = events(draft)
    assert draft_events[-1]["order"]["status"] == "draft"
    order_id = draft_events[-1]["order"]["id"]

    deleted = client.delete(
        f"/api/customer/conversations/{company_conv}",
        headers=auth(token),
    )
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert client.get(
        f"/api/customer/conversations/{company_conv}/messages",
        headers=auth(token),
    ).status_code == 404
    surviving_order = client.get(f"/api/customer/orders/{order_id}", headers=auth(token))
    assert surviving_order.status_code == 200
    assert surviving_order.json()["status"] == "draft"
    assert client.get("/api/customer/relationships", headers=auth(token)).json()[0]["id"] == relationship["id"]
    assert client.get("/api/customer/auth/me", headers=auth(token)).status_code == 200
    assert client.get("/api/customer/conversations", headers=auth(token_b)).json()["conversations"] == []
    db = SessionLocal()
    try:
        assert db.query(CustomerOrder).filter(CustomerOrder.id == order_id).count() == 1
        assert db.query(CustomerConversation).filter(CustomerConversation.id == general_id).count() == 1
    finally:
        db.close()
