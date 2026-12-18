"""AI transparency: account identity awareness and real web-search capability.

These tests assert the server-verified context handed to the model. They never
claim to test what a model "would say"; prompt facts are the deterministic
contract, and live model behaviour is covered by the opt-in Ollama test.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.agents import agents as agents_module
from app.agents import tools as tools_module
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Company, CompanyMembership, User
from app.security import hash_password
from app.websearch.contracts import WebSearchOutcome, WebSearchResult
from app.websearch.errors import WebSearchUnavailableError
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
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield


def seed_tenant(*, email: str = "owner@example.com", display_name=None) -> None:
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=PASSWORD_HASH,
            display_name=display_name,
            is_active=True,
        )
        db.add(user)
        db.flush()
        company = Company(name="Company A", slug="company-a", status="active")
        db.add(company)
        db.flush()
        db.add(
            CompanyMembership(
                user_id=user.id, company_id=company.id, role="owner", status="active"
            )
        )
        db.commit()
    finally:
        db.close()


def set_display_name(email: str, display_name) -> None:
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).one()
        user.display_name = display_name
        db.commit()
    finally:
        db.close()


def login(email: str = "owner@example.com") -> str:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def execute(token: str, message: str):
    return client.post(
        "/api/agents/execute",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": message},
    )


def system_prompt(fake_llm) -> str:
    return fake_llm.calls[-1][0][0].content


class _FakeWebSearch:
    def __init__(self, *, configured: bool = True, results=None, error=None) -> None:
        self.configured = configured
        self.results = results if results is not None else []
        self.error = error
        self.queries = []

    def is_configured(self) -> bool:
        return self.configured

    def search(self, query: str, *, max_results=None):
        if self.error is not None:
            raise self.error
        self.queries.append(query)
        return WebSearchOutcome(
            query=query,
            provider="searxng",
            results=list(self.results),
            duration_ms=2,
        )


# ---------------------------------------------------------------------------
# Identity awareness
# ---------------------------------------------------------------------------


def test_name_comes_from_the_account_profile(fake_llm_for_tests):
    seed_tenant(display_name="Ayesha Khan")
    response = execute(login(), "Hii")
    assert response.status_code == 200, response.text
    prompt = system_prompt(fake_llm_for_tests)
    assert "Ayesha Khan" in prompt
    assert "SupportPilot account profile" in prompt
    assert "never claim they mentioned it earlier" in prompt


def test_missing_display_name_is_not_guessed_from_email(fake_llm_for_tests):
    seed_tenant(email="abdul.aziz@example.com", display_name=None)
    response = execute(login("abdul.aziz@example.com"), "Hii")
    assert response.status_code == 200, response.text
    prompt = system_prompt(fake_llm_for_tests).lower()
    assert "no saved display name" in prompt
    assert "do not guess a name from their email address" in prompt
    assert "abdul" not in prompt
    assert "example.com" not in prompt


def test_updated_profile_name_is_used_on_the_next_turn(fake_llm_for_tests):
    seed_tenant(display_name="Old Name")
    token = login()
    assert execute(token, "Hello").status_code == 200
    assert "Old Name" in system_prompt(fake_llm_for_tests)

    set_display_name("owner@example.com", "New Name")
    assert execute(token, "Hello again").status_code == 200
    prompt = system_prompt(fake_llm_for_tests)
    assert "New Name" in prompt
    assert "Old Name" not in prompt


# ---------------------------------------------------------------------------
# Web capability transparency
# ---------------------------------------------------------------------------


def test_web_capability_is_described_accurately_when_enabled(
    monkeypatch, fake_llm_for_tests
):
    seed_tenant()
    monkeypatch.setattr(
        agents_module, "web_search_service", _FakeWebSearch(configured=True)
    )
    response = execute(login(), "what can you do?")
    assert response.status_code == 200, response.text
    prompt = system_prompt(fake_llm_for_tests)
    assert "SearXNG" in prompt
    assert "not Google" in prompt
    assert "/web <query>" in prompt


def test_web_capability_is_honest_when_disabled(monkeypatch, fake_llm_for_tests):
    seed_tenant()
    monkeypatch.setattr(
        agents_module, "web_search_service", _FakeWebSearch(configured=False)
    )
    response = execute(login(), "what can you do?")
    assert response.status_code == 200, response.text
    prompt = system_prompt(fake_llm_for_tests)
    assert "not enabled" in prompt
    assert "do not claim" in prompt.lower()


def test_ordinary_message_does_not_trigger_a_search(monkeypatch, fake_llm_for_tests):
    seed_tenant()
    fake = _FakeWebSearch(
        configured=True,
        results=[WebSearchResult(title="x", url="https://example.com/", snippet="x")],
    )
    monkeypatch.setattr(tools_module, "web_search_service", fake)
    monkeypatch.setattr(agents_module, "web_search_service", fake)

    response = execute(login(), "hello there")
    assert response.status_code == 200, response.text
    assert fake.queries == []
    assert "web_search" not in response.json()["tools_used"]


def test_empty_web_results_are_reported_honestly(monkeypatch):
    seed_tenant()
    monkeypatch.setattr(
        tools_module, "web_search_service", _FakeWebSearch(configured=True, results=[])
    )
    response = execute(login(), "/web some public topic")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["grounding_status"] == "web_search_empty"
    assert "No public web results" in body["response"]


def test_web_provider_failure_is_reported_honestly(monkeypatch):
    seed_tenant()
    monkeypatch.setattr(
        tools_module,
        "web_search_service",
        _FakeWebSearch(configured=True, error=WebSearchUnavailableError("down")),
    )
    response = execute(login(), "/web some public topic")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is False
    assert body["grounding_status"] == "web_search_failed"
    assert "unavailable" in body["response"].lower()
