"""Tests for the Phase 6 AI Agent Platform.

Covers registry metadata, specialized agents, controlled tool execution,
orchestration, handoffs/loop prevention, multi-company configuration and
isolation, authorization, audit logging, timeouts and frontend-safe contracts.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import pytest
import requests
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field

from app import agent_routes, auth_routes
from app.agents import AgentRegistry, ToolRegistry
from app.agents.agents import register_builtin_agents
from app.agents.contracts import (
    AgentExecutionError,
    AgentHandoffError,
    AgentResult,
    AgentTask,
    AgentTimeoutError,
    HandoffRequest,
    NoAgentAvailableError,
    ToolExecutionError,
    ToolPermissionError,
    ToolTimeoutError,
    ToolValidationError,
)
from app.agents.orchestrator import AgentOrchestrator, OrchestrationRequest
from app.agents.registry import AgentDefinition, AgentStatus, BaseAgent
from app.agents.tools import ToolSpec, ToolOutput, register_builtin_tools
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    AgentExecution,
    AgentToolExecution,
    Company,
    CompanyAgentConfig,
    CompanyMembership,
    Customer,
    Order,
    OrderItem,
    Product,
    SupportFAQ,
    User,
)
from app.security import hash_password
from app.websearch.service import web_search_service
from db_utils import drop_test_database, reset_test_database

client = TestClient(app)

PASSWORD = "Password123!"
# One Argon2id hash can be verified for multiple test users; hashing is slow.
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
    monkeypatch.setattr(settings, "agent_timeout_seconds", 5.0)
    monkeypatch.setattr(settings, "agent_tool_timeout_seconds", 5.0)
    monkeypatch.setattr(settings, "agent_max_handoffs", 2)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield
    drop_test_database(engine, Base)


def seed_tenant(
    *,
    slug: str = "company-a",
    email: str = "owner-a@example.com",
    role: str = "owner",
    customer_id: str = "CUST-1001",
    order_id: str = "ORD-1042",
    product_id: str = "PROD-501",
    product_name: str = "Test Headphones",
    faq_answer: str = "You can return items within 30 days.",
) -> Dict[str, Any]:
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=PASSWORD_HASH, is_active=True)
        db.add(user)
        db.flush()
        company = Company(name=slug, slug=slug, status="active")
        db.add(company)
        db.flush()
        db.add(
            CompanyMembership(
                user_id=user.id,
                company_id=company.id,
                role=role,
                status="active",
            )
        )
        db.add(
            Customer(
                company_id=company.id,
                customer_id=customer_id,
                name=f"Customer for {slug}",
            )
        )
        db.add(
            Product(
                company_id=company.id,
                product_id=product_id,
                name=product_name,
                description=f"{product_name} description",
                price=100.0,
                currency="USD",
                stock_quantity=10,
                is_active=True,
            )
        )
        db.flush()
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        order = Order(
            company_id=company.id,
            order_id=order_id,
            customer_id=customer_id,
            status="processing",
            delivery_status="pending",
            tracking_number=None,
            total_amount=100.0,
            currency="USD",
            estimated_delivery=now + timedelta(days=3),
        )
        db.add(order)
        db.flush()
        db.add(
            OrderItem(
                company_id=company.id,
                order_id=order_id,
                product_id=product_id,
                quantity=1,
                unit_price=100.0,
            )
        )
        db.add(
            SupportFAQ(
                company_id=company.id,
                category="general_support",
                question="What is your return policy?",
                answer=faq_answer,
                keywords="return, refund, policy",
            )
        )
        db.commit()
        return {
            "user_id": user.id,
            "company_id": company.id,
            "email": email,
            "customer_id": customer_id,
            "order_id": order_id,
            "product_id": product_id,
        }
    finally:
        db.close()


def add_user(company_id: int, email: str, role: str) -> Dict[str, Any]:
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=PASSWORD_HASH, is_active=True)
        db.add(user)
        db.flush()
        db.add(
            CompanyMembership(
                user_id=user.id,
                company_id=company_id,
                role=role,
                status="active",
            )
        )
        db.commit()
        return {"user_id": user.id, "company_id": company_id, "email": email, "role": role}
    finally:
        db.close()


def login(email: str) -> str:
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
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


# ---------------------------------------------------------------------------
# Registry, listing and metadata
# ---------------------------------------------------------------------------


def test_agent_endpoints_require_authentication():
    assert client.get("/api/agents").status_code == 401
    assert client.get("/api/agents/executions").status_code == 401
    assert client.get("/api/agents/executions/abc").status_code == 401
    assert client.put("/api/agents/order_support/config", json={"enabled": False}).status_code == 401
    response = client.post("/api/agents/execute", json={"message": "Hello"})
    assert response.status_code == 401


def test_ai_status_requires_authentication_and_never_exposes_provider_urls():
    assert client.get("/api/ai/status").status_code == 401

    tenant = seed_tenant()
    token = login(tenant["email"])
    response = client.get("/api/ai/status", headers=headers(token))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["provider"] == "test"
    assert body["available"] is True
    assert body["model"] == "test-model"
    assert "url" not in json.dumps(body).lower()
    assert "11434" not in response.text


def test_list_agents_returns_specialized_registry_metadata():
    tenant = seed_tenant()
    token = login(tenant["email"])

    response = client.get("/api/agents", headers=headers(token))
    assert response.status_code == 200, response.text
    agents = response.json()["agents"]
    by_id = {agent["id"]: agent for agent in agents}
    assert set(by_id) == {
        "customer_support",
        "order_support",
        "delivery_support",
        "refund_support",
        "product_support",
    }
    for agent in agents:
        assert agent["version"] == "1.0.0"
        assert agent["status"] == "active"
        assert agent["enabled"] is True
        assert agent["available"] is True
        assert agent["capabilities"]
        assert agent["supported_categories"]
        assert agent["tools"] and all(tool["description"] for tool in agent["tools"])
        assert "message" in agent["input_contract"]["fields"]
        assert agent["output_contract"]["fields"]["actions_performed"] == "boolean"

    assert by_id["order_support"]["supported_categories"] == ["order_issue"]
    assert by_id["order_support"]["tools"][0]["name"] == "lookup_order"
    assert by_id["refund_support"]["supported_categories"] == ["refund_request"]
    assert by_id["product_support"]["tools"][0]["name"] == "search_products"

    # Future agent registration works through the same registry.
    class CustomAgent(BaseAgent):
        definition = AgentDefinition(
            agent_id="future_agent",
            name="Future Agent",
            description="Extension test agent",
            version="0.1.0",
            supported_categories=("general_support",),
            capabilities=("extension",),
            tools=(),
        )

        def execute(self, task, tools):  # pragma: no cover - not dispatched here
            raise NotImplementedError

    from app.agents import agent_registry

    agent_registry.register(CustomAgent())
    try:
        listed = client.get("/api/agents", headers=headers(token)).json()["agents"]
        assert any(item["id"] == "future_agent" for item in listed)
    finally:
        agent_registry.unregister("future_agent")


def test_specialized_agents_execute_through_real_orchestration():
    tenant = seed_tenant()
    token = login(tenant["email"])

    cases = [
        (
            {"message": "Please check my order status", "order_id": "ORD-1042", "customer_id": "CUST-1001"},
            "order_issue",
            "order_support",
            "order_details",
            "lookup_order",
        ),
        (
            {"message": "My delivery is delayed", "order_id": "ORD-1042", "customer_id": "CUST-1001"},
            "delivery_issue",
            "delivery_support",
            "delivery_details",
            "lookup_delivery",
        ),
        (
            {"message": "I want a refund for my order", "order_id": "ORD-1042", "customer_id": "CUST-1001"},
            "refund_request",
            "refund_support",
            "refund_eligibility",
            "check_refund_eligibility",
        ),
        (
            {"message": "Do you have Test Headphones in stock?"},
            "product_inquiry",
            "product_support",
            "product_search_results",
            "search_products",
        ),
        (
            {"message": "What is your return policy?"},
            "general_support",
            "customer_support",
            "faq_results",
            "search_faqs",
        ),
    ]

    for payload, expected_category, expected_agent, expected_context, expected_tool in cases:
        response = execute(token, **payload)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["status"] == "completed"
        assert data["success"] is True
        assert data["category"] == expected_category
        assert data["agent_id"] == expected_agent
        assert data["context_type"] == expected_context
        assert data["actions_performed"] is False
        assert data["fallback_used"] is False
        assert data["handoff_count"] == 0
        assert expected_tool in data["tools_used"]
        assert data["response"]
        assert data["execution_id"] and data["request_id"]
        assert data["duration_ms"] == 0 or data["duration_ms"] > 0

    # The order response is grounded in verified tenant data and does not claim actions.
    order_response = execute(
        token,
        message="Please check my order status",
        order_id="ORD-1042",
        customer_id="CUST-1001",
    ).json()
    assert "ORD-1042" in order_response["response"]
    assert "processing" in order_response["response"]
    assert "cannot make changes directly" in order_response["response"].lower()


def test_conversational_messages_skip_faq_fallback_and_human_handoff():
    tenant = seed_tenant()
    token = login(tenant["email"])

    for message in (
        "Hi",
        "Hello there",
        "My name is Abdul Aziz",
        "I have a question, can I share?",
        "What can you do?",
        "Thanks!",
    ):
        response = execute(token, message=message)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["status"] == "completed"
        assert data["success"] is True
        assert data["agent_id"] == "customer_support"
        assert data["context_type"] == "llm_generated"
        assert data["response"].startswith("TEST-LLM")
        assert data["requires_human_review"] is False
        assert data["handoff_count"] == 0
        assert data["fallback_used"] is False
        assert data["tools_used"] == []
        assert data["response"]
        # The unrelated seeded FAQ is never injected into small talk.
        assert "return items within 30 days" not in data["response"].lower()


def test_general_support_without_faq_match_does_not_dump_unrelated_faqs():
    tenant = seed_tenant()
    token = login(tenant["email"])

    response = execute(token, message="How do I update my billing address?")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["agent_id"] == "customer_support"
    assert data["context_type"] == "llm_generated"
    assert data["tools_used"] == ["search_faqs"]
    assert data["handoff_count"] == 0
    # No keyword match: the seeded return-policy FAQ must not be presented as
    # if it answered an unrelated billing question.
    assert "return items within 30 days" not in data["response"].lower()
    assert data["requires_human_review"] is False


def test_order_request_without_identifiers_asks_for_clarification_without_handoff():
    tenant = seed_tenant()
    token = login(tenant["email"])

    response = execute(token, message="My order does not match my requirement")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["agent_id"] == "order_support"
    assert data["requires_human_review"] is False
    assert "order id" in data["response"].lower()
    assert "customer id" in data["response"].lower()


def test_web_search_is_explicit_private_and_never_leaks_tenant_context(
    monkeypatch, fake_llm_for_tests
):
    tenant = seed_tenant()
    token = login(tenant["email"])
    monkeypatch.setattr(web_search_service, "_provider", None)

    # Disabled by default: honest unavailability, no fabricated results.
    monkeypatch.setattr(settings, "web_search_provider", "")
    unconfigured = execute(token, message="/web what is FastAPI")
    assert unconfigured.status_code == 200, unconfigured.text
    unconfigured_data = unconfigured.json()
    assert unconfigured_data["context_type"] == "web_search_unavailable"
    assert unconfigured_data["tools_used"] == ["web_search"]
    assert "not configured" in unconfigured_data["response"].lower()

    calls_before = len(fake_llm_for_tests.calls)
    private = execute(token, message="/web email me at owner-a@example.com")
    assert private.status_code == 200
    assert private.json()["context_type"] == "web_search_unavailable"
    assert "privacy" in private.json()["response"].lower()
    # Neither path invoked the LLM.
    assert len(fake_llm_for_tests.calls) == calls_before

    # Configure a self-hosted provider and a controllable transport.
    monkeypatch.setattr(settings, "web_search_provider", "searxng")
    monkeypatch.setattr(settings, "searxng_base_url", "http://127.0.0.1:8888")
    captured = {}

    class _FakeResponse:
        status_code = 200

        def json(self):
            return {
                "results": [
                    {
                        "title": "FastAPI",
                        "url": "https://fastapi.tiangolo.com/",
                        "content": "A modern Python web framework.",
                    }
                ]
            }

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return _FakeResponse()

    monkeypatch.setattr(requests, "get", fake_get)
    grounded = execute(token, message="/web what is FastAPI")
    assert grounded.status_code == 200, grounded.text
    grounded_data = grounded.json()
    assert grounded_data["context_type"] == "web_search"
    assert grounded_data["grounding_status"] == "web_grounded"
    assert grounded_data["tools_used"] == ["web_search"]
    assert "https://fastapi.tiangolo.com/" in grounded_data["response"]
    assert "Web sources:" in grounded_data["response"]

    # Only the explicit public query reaches the provider - no company,
    # email, order or conversation context.
    assert captured["params"]["q"] == "what is FastAPI"
    sent = str(captured)
    assert "company-a" not in sent.lower()
    assert "owner-a@example.com" not in sent
    assert "ORD-1042" not in sent

    # The LLM sees the results clearly labelled as untrusted reference data.
    last_prompt = fake_llm_for_tests.calls[-1][0][-1].content
    assert "Untrusted web search results" in last_prompt
    assert "https://fastapi.tiangolo.com/" in last_prompt


def test_execution_status_and_tool_audit_are_tenant_scoped():
    tenant_a = seed_tenant()
    tenant_b = seed_tenant(
        slug="company-b",
        email="owner-b@example.com",
        customer_id="CUST-BETA",
        order_id="ORD-BETA",
        product_id="PROD-BETA",
        product_name="Beta Secret Widget",
        faq_answer="Beta-only-answer",
    )
    token_a = login(tenant_a["email"])
    token_b = login(tenant_b["email"])

    response = execute(
        token_a,
        message="Please check my order status",
        order_id=tenant_a["order_id"],
        customer_id=tenant_a["customer_id"],
    )
    assert response.status_code == 200
    execution_id = response.json()["execution_id"]

    status_a = client.get(
        f"/api/agents/executions/{execution_id}", headers=headers(token_a)
    )
    assert status_a.status_code == 200
    data = status_a.json()
    assert data["execution_id"] == execution_id
    assert data["status"] == "completed"
    assert data["agent_id"] == "order_support"
    assert data["success"] is True
    assert data["tools_used"] == ["lookup_order"]

    # Company B cannot inspect Company A's execution by id or in its list.
    assert client.get(
        f"/api/agents/executions/{execution_id}", headers=headers(token_b)
    ).status_code == 404
    list_b = client.get("/api/agents/executions", headers=headers(token_b))
    assert list_b.status_code == 200
    assert list_b.json() == []

    db = SessionLocal()
    try:
        tool_rows = (
            db.query(AgentToolExecution)
            .filter(AgentToolExecution.execution_id == execution_id)
            .all()
        )
        assert len(tool_rows) == 1
        assert tool_rows[0].tool_name == "lookup_order"
        assert tool_rows[0].status == "completed"
        assert tool_rows[0].company_id == tenant_a["company_id"]
    finally:
        db.close()


def test_verification_failure_is_safe_and_cross_tenant_data_does_not_leak():
    tenant_a = seed_tenant()
    tenant_b = seed_tenant(
        slug="company-b",
        email="owner-b@example.com",
        customer_id="CUST-BETA",
        order_id="ORD-BETA",
        product_id="PROD-BETA",
        product_name="Beta Secret Widget",
        faq_answer="Beta-only-answer",
    )
    token_a = login(tenant_a["email"])

    # Company A references company B's order/customer; it must not be found.
    order_resp = execute(
        token_a,
        message="Please check my order status",
        order_id=tenant_b["order_id"],
        customer_id=tenant_b["customer_id"],
    )
    assert order_resp.status_code == 200
    order_data = order_resp.json()
    assert order_data["success"] is False
    assert order_data["context_type"] == "order_verification_failed"
    assert order_data["requires_human_review"] is True
    assert "not found" in order_data["response"].lower()
    assert "Beta Secret Widget" not in order_data["response"]

    product_resp = execute(
        token_a,
        message="Do you have Beta Secret Widget in stock?",
    )
    assert product_resp.status_code == 200
    assert "Beta Secret Widget" not in product_resp.text
    assert "PROD-BETA" not in product_resp.text


def test_company_id_spoof_is_rejected_before_execution():
    tenant_a = seed_tenant()
    tenant_b = seed_tenant(
        slug="company-b",
        email="owner-b@example.com",
        customer_id="CUST-BETA",
        order_id="ORD-BETA",
        product_id="PROD-BETA",
    )
    token_a = login(tenant_a["email"])
    response = execute(
        token_a,
        message="Please check my order status",
        company_id=tenant_b["company_id"],
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Company context mismatch."
    db = SessionLocal()
    try:
        assert db.query(AgentExecution).count() == 0
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Multi-company configuration and role permissions
# ---------------------------------------------------------------------------


def test_company_agent_configuration_is_isolated_and_controls_availability():
    tenant_a = seed_tenant()
    tenant_b = seed_tenant(
        slug="company-b",
        email="owner-b@example.com",
        customer_id="CUST-BETA",
        order_id="ORD-BETA",
        product_id="PROD-BETA",
        product_name="Beta Secret Widget",
        faq_answer="Beta-only-answer",
    )
    token_a = login(tenant_a["email"])
    token_b = login(tenant_b["email"])

    updated = client.put(
        "/api/agents/product_support/config",
        headers=headers(token_a),
        json={"enabled": False, "settings": {"handoff_enabled": True}},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["enabled"] is False
    assert updated.json()["available"] is False

    agents_a = client.get("/api/agents", headers=headers(token_a)).json()["agents"]
    product_a = next(a for a in agents_a if a["id"] == "product_support")
    assert product_a["enabled"] is False and product_a["available"] is False

    agents_b = client.get("/api/agents", headers=headers(token_b)).json()["agents"]
    product_b = next(a for a in agents_b if a["id"] == "product_support")
    assert product_b["enabled"] is True and product_b["available"] is True

    available_a = client.get(
        "/api/agents?available_only=true", headers=headers(token_a)
    ).json()["agents"]
    assert all(agent["id"] != "product_support" for agent in available_a)

    # Explicitly calling a disabled agent fails closed.
    disabled = execute(token_a, message="Tell me about products", agent_id="product_support")
    assert disabled.status_code == 409
    assert disabled.json()["detail"] == "Agent is not available for this company."

    # Auto-routing falls back to the controlled customer support agent for A.
    fallback = execute(token_a, message="Do you have Test Headphones in stock?")
    assert fallback.status_code == 200, fallback.text
    data = fallback.json()
    assert data["agent_id"] == "customer_support"
    assert data["fallback_used"] is True
    assert data["requires_human_review"] is True
    assert data["status"] == "completed"

    # Company B still uses its own product agent (and its own data).
    product_b_resp = execute(token_b, message="Do you have Beta Secret Widget in stock?")
    assert product_b_resp.status_code == 200
    assert product_b_resp.json()["agent_id"] == "product_support"
    assert product_b_resp.json()["fallback_used"] is False
    assert "Beta Secret Widget" in product_b_resp.json()["response"]
    assert "Test Headphones" not in product_b_resp.json()["response"]


def test_agent_config_update_and_execution_respect_roles():
    tenant = seed_tenant()
    agent_user = add_user(tenant["company_id"], "agent@example.com", "agent")
    analyst_user = add_user(tenant["company_id"], "analyst@example.com", "analyst")
    owner_token = login(tenant["email"])
    agent_token = login(agent_user["email"])
    analyst_token = login(analyst_user["email"])

    # Non-admin/owner roles can view but cannot reconfigure agents.
    assert client.get("/api/agents", headers=headers(agent_token)).status_code == 200
    denied = client.put(
        "/api/agents/order_support/config",
        headers=headers(agent_token),
        json={"enabled": False},
    )
    assert denied.status_code == 403
    assert denied.json()["detail"] == "Insufficient permissions to configure agents."
    assert client.put(
        "/api/agents/order_support/config",
        headers=headers(analyst_token),
        json={"enabled": False},
    ).status_code == 403

    # Agents can execute; analysts are read-only for execution.
    assert execute(agent_token, message="What is your return policy?").status_code == 200
    analyst_execute = execute(analyst_token, message="What is your return policy?")
    assert analyst_execute.status_code == 403
    assert "not permitted" in analyst_execute.json()["detail"].lower()
    assert client.get("/api/agents/executions", headers=headers(analyst_token)).status_code == 200

    # Owner can configure; unknown agents and unknown settings fail safely.
    assert client.put(
        "/api/agents/order_support/config",
        headers=headers(owner_token),
        json={"enabled": True},
    ).status_code == 200
    assert client.put(
        "/api/agents/not_an_agent/config",
        headers=headers(owner_token),
        json={"enabled": True},
    ).status_code == 404
    invalid_settings = client.put(
        "/api/agents/order_support/config",
        headers=headers(owner_token),
        json={"enabled": True, "settings": {"unexpected": True}},
    )
    assert invalid_settings.status_code == 422


def test_no_available_agent_returns_503_when_all_disabled():
    tenant = seed_tenant()
    token = login(tenant["email"])
    for agent_id in (
        "customer_support",
        "order_support",
        "delivery_support",
        "refund_support",
        "product_support",
    ):
        response = client.put(
            f"/api/agents/{agent_id}/config",
            headers=headers(token),
            json={"enabled": False},
        )
        assert response.status_code == 200
    response = execute(token, message="What is your return policy?")
    assert response.status_code == 503
    assert response.json()["detail"] == "No support agent is currently available."


def test_agent_endpoint_validation_and_safe_error_mapping(monkeypatch):
    tenant = seed_tenant()
    token = login(tenant["email"])

    assert execute(token, message="   ").status_code == 422
    assert execute(token, message="Hello", category="invalid_category").status_code == 422
    assert execute(token, message="Hello", agent_id="Bad-Agent").status_code == 422
    assert execute(token, message="Hello", agent_id="unknown_agent").status_code == 404
    assert execute(token, message="Hello", company_id="not-an-int").status_code == 422
    assert execute(
        token, message="Hello", extra_field="not allowed"
    ).status_code == 422

    class FailingOrchestrator:
        def __init__(self, exc):
            self.exc = exc

        def execute(self, db, request):
            raise self.exc

    for exc, status_code in (
        (AgentTimeoutError("timed out"), 504),
        (AgentExecutionError("failed"), 502),
        (NoAgentAvailableError("none"), 503),
    ):
        monkeypatch.setattr(agent_routes, "orchestrator", FailingOrchestrator(exc))
        response = execute(token, message="Hello")
        assert response.status_code == status_code
        assert "internal" not in response.text.lower()


# ---------------------------------------------------------------------------
# Tool execution framework
# ---------------------------------------------------------------------------


class _DummyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: str = Field(..., max_length=20)


def _dummy_spec(handler, *, allowed_roles=frozenset({"owner", "admin", "agent"}), timeout=None) -> ToolSpec:
    return ToolSpec(
        name="dummy_tool",
        description="Test tool",
        version="1.0.0",
        input_model=_DummyInput,
        output_model=ToolOutput,
        allowed_roles=allowed_roles,
        handler=handler,
        timeout_seconds=timeout,
    )


def _valid_output():
    return {
        "success": True,
        "context_type": "dummy",
        "context": {"value": 1},
        "assistant_instructions": "Do not invent facts.",
        "requires_human_review": False,
    }


def test_tool_framework_validates_inputs_permissions_and_outputs():
    from app.agents.tools import ToolContext

    ctx = ToolContext(
        execution_id="exec-1",
        request_id="req-1",
        company_id=1,
        user_id=2,
        user_role="owner",
    )
    registry = ToolRegistry()
    registry.register(_dummy_spec(lambda _ctx, inp: _valid_output()))

    ok = registry.execute("dummy_tool", ctx, {"value": "hello"})
    assert ok.output.success is True
    assert ok.tool_name == "dummy_tool"
    assert ok.duration_ms >= 0

    with pytest.raises(ToolValidationError):
        registry.execute("dummy_tool", ctx, {"value": "hello", "company_id": 999})

    denied = ToolContext(
        execution_id="exec-1",
        request_id="req-1",
        company_id=1,
        user_id=2,
        user_role="analyst",
    )
    with pytest.raises(ToolPermissionError):
        registry.execute("dummy_tool", denied, {"value": "hello"})

    bad = ToolRegistry()
    bad.register(_dummy_spec(lambda _ctx, inp: {"not": "valid"}))
    with pytest.raises(ToolExecutionError):
        bad.execute("dummy_tool", ctx, {"value": "hello"})

    broken = ToolRegistry()
    broken.register(_dummy_spec(lambda _ctx, inp: (_ for _ in ()).throw(RuntimeError("leak"))))
    with pytest.raises(ToolExecutionError) as excinfo:
        broken.execute("dummy_tool", ctx, {"value": "hello"})
    assert "leak" not in str(excinfo.value)


def test_tool_framework_enforces_timeout():
    from app.agents.tools import ToolContext

    registry = ToolRegistry()

    def slow_handler(_ctx, _inp):
        time.sleep(0.3)
        return _valid_output()

    registry.register(_dummy_spec(slow_handler, timeout=0.05))
    ctx = ToolContext(
        execution_id="exec-timeout",
        request_id="req-timeout",
        company_id=1,
        user_id=1,
        user_role="owner",
    )
    started = time.monotonic()
    with pytest.raises(ToolTimeoutError):
        registry.execute("dummy_tool", ctx, {"value": "slow"})
    # Timeout is enforced well before the handler finishes.
    assert time.monotonic() - started < 0.25


# ---------------------------------------------------------------------------
# Orchestrator contracts: handoffs, loop prevention, fallback and timeouts
# ---------------------------------------------------------------------------


class _HandoffAgent(BaseAgent):
    def __init__(self, agent_id: str, target_agent_id: str):
        self.definition = AgentDefinition(
            agent_id=agent_id,
            name=agent_id,
            description="test handoff agent",
            version="1.0.0",
            supported_categories=("general_support",),
            capabilities=("test",),
            tools=(),
        )
        self.target_agent_id = target_agent_id

    def execute(self, task: AgentTask, tools: ToolRegistry) -> AgentResult:
        return AgentResult(
            agent_id=self.definition.agent_id,
            status="handoff",
            success=False,
            category=task.category,
            response="",
            context_type=None,
            requires_human_review=False,
            handoff=HandoffRequest(self.target_agent_id, "test_handoff"),
        )


class _FailingAgent(BaseAgent):
    def __init__(self, agent_id: str):
        self.definition = AgentDefinition(
            agent_id=agent_id,
            name=agent_id,
            description="failing test agent",
            version="1.0.0",
            supported_categories=("order_issue",),
            capabilities=("test",),
            tools=(),
        )

    def execute(self, task: AgentTask, tools: ToolRegistry) -> AgentResult:
        raise RuntimeError("sensitive internal failure text")


class _SlowAgent(BaseAgent):
    def __init__(self, agent_id: str, timeout: float):
        self.definition = AgentDefinition(
            agent_id=agent_id,
            name=agent_id,
            description="slow test agent",
            version="1.0.0",
            supported_categories=("order_issue",),
            capabilities=("test",),
            tools=(),
            timeout_seconds=timeout,
        )

    def execute(self, task: AgentTask, tools: ToolRegistry) -> AgentResult:
        time.sleep(0.3)
        raise AssertionError("should have timed out")


def _orchestrate(registry: AgentRegistry, tools: ToolRegistry, tenant: Dict[str, Any], **overrides):
    db = SessionLocal()
    try:
        request = OrchestrationRequest(
            company_id=tenant["company_id"],
            user_id=tenant["user_id"],
            user_role=overrides.pop("user_role", "owner"),
            session_id=None,
            message=overrides.pop("message", "Hello"),
            category=overrides.pop("category", "general_support"),
            **overrides,
        )
        return AgentOrchestrator(registry=registry, tools=tools).execute(db, request)
    finally:
        db.close()


def test_orchestrator_detects_handoff_loops_and_bounds_depth(monkeypatch):
    tenant = seed_tenant()

    registry = AgentRegistry()
    registry.register(_HandoffAgent("agent_a", "agent_b"))
    registry.register(_HandoffAgent("agent_b", "agent_a"))
    tools = ToolRegistry()

    with pytest.raises(AgentHandoffError) as excinfo:
        _orchestrate(registry, tools, tenant, agent_id="agent_a")
    assert excinfo.value.error_code == "handoff_loop"

    db = SessionLocal()
    try:
        row = db.query(AgentExecution).order_by(AgentExecution.id.desc()).first()
        assert row is not None
        assert row.status == "failed"
        assert row.error_code == "handoff_loop"
        assert row.fallback_used is False
    finally:
        db.close()

    # A chain longer than max_handoffs is stopped with a bounded error.
    monkeypatch.setattr(settings, "agent_max_handoffs", 1)
    chain = AgentRegistry()
    chain.register(_HandoffAgent("agent_a", "agent_b"))
    chain.register(_HandoffAgent("agent_b", "agent_c"))
    chain.register(_HandoffAgent("agent_c", "agent_d"))
    with pytest.raises(AgentHandoffError) as excinfo2:
        _orchestrate(chain, ToolRegistry(), tenant, agent_id="agent_a")
    assert excinfo2.value.error_code == "handoff_limit_exceeded"


def test_orchestrator_falls_back_on_agent_failure_and_reports_timeout():
    tenant = seed_tenant()

    registry = AgentRegistry()
    register_builtin_agents(registry)
    registry.register(_FailingAgent("order_support"), replace=True)
    tools = ToolRegistry()
    register_builtin_tools(tools)

    outcome = _orchestrate(
        registry,
        tools,
        tenant,
        category="order_issue",
        message="Please check my order status",
        customer_id=tenant["customer_id"],
        order_id=tenant["order_id"],
    )
    assert outcome.status == "completed"
    assert outcome.agent_id == "customer_support"
    assert outcome.fallback_used is True
    assert outcome.handoff_count == 1
    assert outcome.requires_human_review is True
    assert "sensitive internal failure text" not in outcome.response

    db = SessionLocal()
    try:
        row = db.query(AgentExecution).order_by(AgentExecution.id.desc()).first()
        assert row.status == "completed"
        assert row.fallback_used is True
        assert row.success is True
    finally:
        db.close()

    # Timeout without an available fallback fails closed and records timed_out.
    timeout_registry = AgentRegistry()
    timeout_registry.register(_SlowAgent("order_support", timeout=0.05))
    with pytest.raises(AgentTimeoutError):
        _orchestrate(
            timeout_registry,
            ToolRegistry(),
            tenant,
            category="order_issue",
            message="Please check my order status",
        )
    db = SessionLocal()
    try:
        row = db.query(AgentExecution).order_by(AgentExecution.id.desc()).first()
        assert row.status == "timed_out"
        assert row.error_code == "agent_timeout"
    finally:
        db.close()


def test_agent_execution_logs_do_not_expose_secrets_or_message_content(caplog):
    tenant = seed_tenant()
    token = login(tenant["email"])
    secret_message = "Private customer message 555-DO-NOT-LOG"

    with caplog.at_level("INFO"):
        response = execute(
            token,
            message=secret_message,
            order_id=tenant["order_id"],
            customer_id=tenant["customer_id"],
        )
    assert response.status_code == 200
    assert token not in caplog.text
    assert PASSWORD not in caplog.text
    assert secret_message not in caplog.text
    assert tenant["customer_id"] not in caplog.text
    assert tenant["order_id"] not in caplog.text
    assert "execution_id=" in caplog.text
    assert "agent.execution.completed" in caplog.text
    assert "tool.execution.completed" in caplog.text


def test_company_agent_config_rows_are_company_scoped_in_database():
    tenant_a = seed_tenant()
    tenant_b = seed_tenant(
        slug="company-b",
        email="owner-b@example.com",
        customer_id="CUST-BETA",
        order_id="ORD-BETA",
        product_id="PROD-BETA",
    )
    token_a = login(tenant_a["email"])
    response = client.put(
        "/api/agents/order_support/config",
        headers=headers(token_a),
        json={"enabled": False, "settings": {"handoff_enabled": False}},
    )
    assert response.status_code == 200
    db = SessionLocal()
    try:
        rows = db.query(CompanyAgentConfig).all()
        assert len(rows) == 1
        row = rows[0]
        assert row.company_id == tenant_a["company_id"]
        assert row.agent_id == "order_support"
        assert row.enabled is False
        assert json.loads(row.settings) == {"handoff_enabled": False}
        assert row.company_id != tenant_b["company_id"]
    finally:
        db.close()
