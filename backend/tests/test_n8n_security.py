"""Security tests for the backend-to-n8n execution boundary.

These tests never contact a real n8n instance: ``requests.post`` is patched.
They run against the disposable test database bootstrapped by conftest.
"""

import json
from pathlib import Path

import pytest
import requests
from fastapi.testclient import TestClient

from app import auth_routes, n8n_client
from app.config import settings
from app.database import Base, SessionLocal, engine
from app.main import app
from app.models import Company, CompanyMembership, User
from app.security import hash_password
from db_utils import drop_test_database, reset_test_database

client = TestClient(app)

WEBHOOK_SECRET = "test-n8n-webhook-secret-value"
PASSWORD = "Password123!"


class FakeResponse:
    def __init__(self, status_code=200, body=None, invalid_json=False):
        self.status_code = status_code
        self._body = body if body is not None else {"response": "ok"}
        self._invalid_json = invalid_json

    @property
    def ok(self):
        return self.status_code < 400

    def json(self):
        if self._invalid_json:
            raise ValueError("not json")
        return self._body


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    monkeypatch.setattr(settings, "n8n_webhook_url", "http://n8n.internal:5678/webhook/support")
    monkeypatch.setattr(settings, "n8n_webhook_secret", WEBHOOK_SECRET)
    monkeypatch.setattr(settings, "n8n_timeout_seconds", 7)
    monkeypatch.setattr(settings, "api_key", "test-secret-key")
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield
    drop_test_database(engine, Base)


def seed_user_and_company(email="user@example.com", slug="company-a"):
    db = SessionLocal()
    try:
        user = User(
            email=email,
            hashed_password=hash_password(PASSWORD),
            is_active=True,
        )
        db.add(user)
        db.flush()
        company = Company(name=slug, slug=slug, status="active")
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
        return user.id, company.id
    finally:
        db.close()


def login(email="user@example.com"):
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_support_message_requires_authentication():
    response = client.post(
        "/api/support/message",
        json={"customer_message": "Hello"},
    )
    assert response.status_code == 401


def test_support_message_rejects_invalid_token():
    response = client.post(
        "/api/support/message",
        headers=auth_headers("not-a-real-token"),
        json={"customer_message": "Hello"},
    )
    assert response.status_code == 401


def test_support_message_rejects_spoofed_company_id(monkeypatch):
    seed_user_and_company()
    token = login()
    other_company_id = seed_user_and_company(email="other@example.com", slug="company-b")[1]

    called = False

    def fake_post(*args, **kwargs):
        nonlocal called
        called = True
        return FakeResponse()

    monkeypatch.setattr(n8n_client.requests, "post", fake_post)

    response = client.post(
        "/api/support/message",
        headers=auth_headers(token),
        json={"customer_message": "Hello", "company_id": other_company_id},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "Company context mismatch."
    assert called is False


def test_support_message_forwards_trusted_context_and_webhook_secret(monkeypatch):
    user_id, company_id = seed_user_and_company()
    token = login()
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return FakeResponse(
            body={
                "category": "order_issue",
                "response": "We are checking your order.",
                "context_type": "order_details",
                "requires_human_review": True,
            }
        )

    monkeypatch.setattr(n8n_client.requests, "post", fake_post)

    response = client.post(
        "/api/support/message",
        headers=auth_headers(token),
        json={
            "customer_message": "Where is my order?",
            "order_id": "ORD-1042",
            "category": "order_issue",
            # This must be ignored when it matches, and is never forwarded.
            "company_id": company_id,
        },
    )

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["category"] == "order_issue"
    assert data["response"] == "We are checking your order."
    assert data["context_type"] == "order_details"
    assert data["requires_human_review"] is True

    assert captured["url"] == "http://n8n.internal:5678/webhook/support"
    assert captured["timeout"] == 7
    assert captured["allow_redirects"] is False
    headers = captured["headers"]
    assert headers[settings.n8n_webhook_header_name] == WEBHOOK_SECRET
    assert headers["X-Request-ID"] == captured["json"]["request_id"]

    body = captured["json"]
    assert body["company_id"] == company_id
    assert body["user_id"] == user_id
    assert body["order_id"] == "ORD-1042"
    assert body["request_id"]


def test_support_message_missing_webhook_secret_fails_closed(monkeypatch):
    seed_user_and_company()
    token = login()
    monkeypatch.setattr(settings, "n8n_webhook_secret", "")

    called = False

    def fake_post(*args, **kwargs):
        nonlocal called
        called = True
        return FakeResponse()

    monkeypatch.setattr(n8n_client.requests, "post", fake_post)

    response = client.post(
        "/api/support/message",
        headers=auth_headers(token),
        json={"customer_message": "Hello"},
    )
    assert response.status_code == 503
    assert called is False
    assert response.json()["detail"] == "Support service temporarily unavailable."


def test_support_message_timeout_maps_to_504(monkeypatch):
    seed_user_and_company()
    token = login()

    def fake_post(*args, **kwargs):
        raise requests.exceptions.Timeout("timed out")

    monkeypatch.setattr(n8n_client.requests, "post", fake_post)

    response = client.post(
        "/api/support/message",
        headers=auth_headers(token),
        json={"customer_message": "Hello"},
    )
    assert response.status_code == 504


def test_support_message_upstream_failure_maps_to_502_without_leaking(monkeypatch):
    seed_user_and_company()
    token = login()

    def fake_post(*args, **kwargs):
        return FakeResponse(status_code=500, body={"detail": "internal n8n stack trace"})

    monkeypatch.setattr(n8n_client.requests, "post", fake_post)

    response = client.post(
        "/api/support/message",
        headers=auth_headers(token),
        json={"customer_message": "Hello"},
    )
    assert response.status_code == 502
    assert "internal n8n stack trace" not in response.text
    assert WEBHOOK_SECRET not in response.text


def test_support_message_redirect_response_maps_to_502(monkeypatch):
    seed_user_and_company()
    token = login()

    def fake_post(*args, **kwargs):
        return FakeResponse(status_code=302, body={"response": "redirect"})

    monkeypatch.setattr(n8n_client.requests, "post", fake_post)

    response = client.post(
        "/api/support/message",
        headers=auth_headers(token),
        json={"customer_message": "Hello"},
    )
    assert response.status_code == 502
    assert WEBHOOK_SECRET not in response.text


def test_support_message_malformed_upstream_json_maps_to_502(monkeypatch):
    seed_user_and_company()
    token = login()

    def fake_post(*args, **kwargs):
        return FakeResponse(invalid_json=True)

    monkeypatch.setattr(n8n_client.requests, "post", fake_post)

    response = client.post(
        "/api/support/message",
        headers=auth_headers(token),
        json={"customer_message": "Hello"},
    )
    assert response.status_code == 502


def test_support_gateway_logs_no_secrets(monkeypatch, caplog):
    seed_user_and_company()
    token = login()

    def fake_post(*args, **kwargs):
        return FakeResponse(body={"response": "ok"})

    monkeypatch.setattr(n8n_client.requests, "post", fake_post)

    with caplog.at_level("INFO"):
        response = client.post(
            "/api/support/message",
            headers=auth_headers(token),
            json={"customer_message": "Hello"},
        )

    assert response.status_code == 200
    assert WEBHOOK_SECRET not in caplog.text
    assert token not in caplog.text
    assert "request_id=" in caplog.text


# ---------------------------------------------------------------------------
# Static workflow boundary checks
# ---------------------------------------------------------------------------

WORKFLOW = Path(__file__).resolve().parents[2] / "n8n" / "workflow.json"
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def _workflow():
    return json.loads(WORKFLOW.read_text(encoding="utf-8"))


def _node(workflow, name):
    return next(node for node in workflow["nodes"] if node["name"] == name)


def test_workflow_webhook_requires_header_authentication():
    webhook = _node(_workflow(), "Webhook")
    assert webhook["parameters"].get("authentication") == "headerAuth"
    # No credential/secret is embedded in the exported workflow.
    assert "credentials" not in webhook


def test_workflow_does_not_invent_customer_identity():
    normalize = _node(_workflow(), "Normalize Webhook Input")
    assignments = {
        item["name"]: item["value"]
        for item in normalize["parameters"]["assignments"]["assignments"]
    }
    assert "CUST-1001" not in assignments["customer_id"]
    assert "company_id" in assignments
    assert "request_id" in assignments


def test_workflow_context_lookup_receives_company_context():
    retrieval = _node(_workflow(), "Backend Context Retrieval")
    body = retrieval["parameters"]["jsonBody"]
    assert "company_id:" in body
    assert "request_id:" in body
    assert "$('Normalize Webhook Input').first().json.company_id" in body
    # The backend credentials are referenced, never hardcoded.
    assert retrieval["parameters"]["authentication"] == "genericCredentialType"


def test_frontend_never_receives_n8n_location_or_credentials():
    offenders = []
    for path in FRONTEND.rglob("*"):
        if not path.is_file() or "node_modules" in path.parts or "dist" in path.parts:
            continue
        if path.suffix not in {".ts", ".tsx", ".json", ".md", ".example"} and path.name != ".env.example":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for marker in ("VITE_N8N_WEBHOOK_URL", "localhost:5678", "X-SupportPilot-Webhook-Secret"):
            if marker in text:
                offenders.append(f"{path}: {marker}")
    assert offenders == []
