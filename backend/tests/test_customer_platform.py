"""Customer platform: separate identity, OTP, directory, discovery and support.

All customer flows run against disposable SQLite and a test mailbox double.
No real email is sent and the fictional demo data lives only in the test DB.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.config import settings
from app.customers import accounts as accounts_module
from app.customers import relationships, support as support_module
from app.customers.catalogue import load_catalogue
from app.database import Base, SessionLocal, engine
from app.demo_seed import seed_demo_data
from app.discovery import assistant as discovery_assistant_module
from app.discovery.service import match_companies
from app.llm.contracts import LLMResponse
from app.mail.errors import EmailDeliveryError, EmailNotConfiguredError
from app.main import app
from app.models import (
    Company,
    CompanyMembership,
    CompanyPackage,
    CompanyService,
    Customer,
    CustomerAccount,
    CustomerCompanyRelationship,
    CustomerEmailVerification,
    CustomerPurchase,
    User,
)
from app.security import hash_password
from db_utils import reset_test_database

client = TestClient(app)

PASSWORD = "CustomerPass123!"
STAFF_PASSWORD = "Password123!"
STAFF_HASH = hash_password(STAFF_PASSWORD)

ORIGIN_HEADERS = {"Origin": "http://localhost:5173"}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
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
    monkeypatch.setattr(settings, "customer_otp_resend_cooldown_seconds", 0)
    monkeypatch.setattr(settings, "customer_otp_max_sends_per_hour", 20)
    monkeypatch.setattr(settings, "customer_otp_ttl_minutes", 15)
    monkeypatch.setattr(settings, "customer_otp_max_attempts", 5)
    monkeypatch.setattr(settings, "cors_origins", "http://localhost:5173")
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    client.cookies.clear()
    yield
    client.cookies.clear()


class Mailbox:
    def __init__(self, error: Optional[Exception] = None) -> None:
        self.sent: List[dict] = []
        self.error = error

    def send_verification_code(
        self,
        to_email: str,
        code: str,
        *,
        ttl_minutes: int,
        full_name: Optional[str] = None,
    ) -> None:
        if self.error is not None:
            raise self.error
        self.sent.append(
            {
                "to": to_email,
                "code": code,
                "ttl": ttl_minutes,
                "full_name": full_name,
            }
        )


@pytest.fixture
def mailbox(monkeypatch):
    box = Mailbox()
    monkeypatch.setattr(accounts_module, "email_service", box)
    return box


class FakeLLM:
    def __init__(self) -> None:
        self.calls: List[tuple] = []

    def chat(self, messages, **kwargs):
        self.calls.append(tuple(messages))
        return LLMResponse(
            content="TEST-AI answer.", model="test-model", provider="test", duration_ms=1
        )


@pytest.fixture
def fake_llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(support_module, "llm_service", fake)
    monkeypatch.setattr(discovery_assistant_module, "llm_service", fake)
    return fake


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def seed_staff_tenant(*, slug: str = "owner-company", email: str = "owner@example.com") -> dict:
    db = SessionLocal()
    try:
        user = User(email=email, hashed_password=STAFF_HASH, is_active=True)
        db.add(user)
        db.flush()
        company = Company(name="Owner Company", slug=slug, status="active")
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


def seed_demo() -> dict:
    db = SessionLocal()
    try:
        return seed_demo_data(db)
    finally:
        db.close()


def register(email: str = "new.customer@example.com", name: str = "New Customer"):
    return client.post(
        "/api/customer/auth/register",
        json={"full_name": name, "email": email, "password": PASSWORD},
    )


def latest_code(mailbox: Mailbox) -> str:
    return mailbox.sent[-1]["code"]


def verify(email: str, code: str):
    return client.post(
        "/api/customer/auth/verify-email", json={"email": email, "code": code}
    )


def register_and_login(
    mailbox: Mailbox,
    email: str = "new.customer@example.com",
    name: str = "New Customer",
) -> str:
    created = register(email, name)
    assert created.status_code == 201, created.text
    verified = verify(email, latest_code(mailbox))
    assert verified.status_code == 200, verified.text
    token = verified.json()["access_token"]
    client.cookies.clear()
    return token


def login_customer(email: str = "new.customer@example.com") -> str:
    response = client.post(
        "/api/customer/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    client.cookies.clear()
    return token


def auth(token: str) -> Dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def staff_login(email: str = "owner@example.com") -> str:
    response = client.post(
        "/api/auth/login", json={"email": email, "password": STAFF_PASSWORD}
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    client.cookies.clear()
    return token


def email_for(token: str) -> str:
    response = client.get("/api/customer/auth/me", headers=auth(token))
    assert response.status_code == 200, response.text
    return response.json()["email"]


def company_by_slug(slug: str) -> Company:
    db = SessionLocal()
    try:
        return db.query(Company).filter(Company.slug == slug).one()
    finally:
        db.close()


def make_relationship(email: str, slug: str) -> dict:
    db = SessionLocal()
    try:
        account = db.query(CustomerAccount).filter(CustomerAccount.email == email).one()
        company = db.query(Company).filter(Company.slug == slug).one()
        relationship = relationships.get_or_create_relationship(db, account, company)
        return {
            "id": relationship.id,
            "code": relationship.customer_code,
            "company_id": company.id,
            "customer_id": relationship.company_customer_id,
        }
    finally:
        db.close()


def add_purchase(relationship: dict, *, ref: str, service: str, details: str, amount: int = 29900):
    db = SessionLocal()
    try:
        db.add(
            CustomerPurchase(
                company_id=relationship["company_id"],
                customer_id=relationship["customer_id"],
                service_name=service,
                purchase_ref=ref,
                amount_cents=amount,
                currency="USD",
                status="in_progress",
                details=details,
                purchased_at=_utcnow() - timedelta(days=5),
            )
        )
        db.commit()
    finally:
        db.close()


def support_message(token: str, company_id: int, message: str, code: Optional[str] = None):
    payload = {"message": message}
    if code is not None:
        payload["customer_code"] = code
    return client.post(
        f"/api/customer/companies/{company_id}/support",
        headers=auth(token),
        json=payload,
    )


# ---------------------------------------------------------------------------
# Identity separation and existing staff login
# ---------------------------------------------------------------------------


def test_customer_and_staff_identities_are_separate_and_owner_login_is_preserved(mailbox):
    tenant = seed_staff_tenant()
    customer_token = register_and_login(mailbox)

    staff_token = staff_login()
    assert client.get("/api/auth/me", headers=auth(staff_token)).status_code == 200
    # A customer token is never a company-workspace token.
    assert client.get("/api/auth/me", headers=auth(customer_token)).status_code == 401
    # A staff token is never a customer token.
    assert (
        client.get("/api/customer/auth/me", headers=auth(staff_token)).status_code
        == 401
    )

    db = SessionLocal()
    try:
        # No artificial CompanyMembership was created for the customer.
        assert db.query(CompanyMembership).count() == 1
        assert db.query(CustomerAccount).count() == 1
        assert db.query(CompanyMembership).one().company_id == tenant["company_id"]
    finally:
        db.close()
    # The owner can still sign in after customer activity.
    assert staff_login().startswith("ey")


# ---------------------------------------------------------------------------
# Registration, OTP lifecycle and email honesty
# ---------------------------------------------------------------------------


def test_registration_requires_email_configuration_and_leaves_no_partial_account(
    monkeypatch,
):
    monkeypatch.setattr(
        accounts_module, "email_service", Mailbox(error=EmailNotConfiguredError())
    )
    response = register()
    assert response.status_code == 503, response.text
    assert "email" in response.json()["detail"].lower()
    db = SessionLocal()
    try:
        assert db.query(CustomerAccount).count() == 0
        assert db.query(CustomerEmailVerification).count() == 0
    finally:
        db.close()


def test_register_verify_login_and_single_use_otp(mailbox):
    response = register()
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["verification_required"] is True
    assert latest_code(mailbox) not in response.text
    assert mailbox.sent[0]["ttl"] == 15

    db = SessionLocal()
    try:
        account = db.query(CustomerAccount).one()
        assert account.is_active is False
        assert account.email_verified_at is None
        assert account.hashed_password.startswith("$argon2id$")
    finally:
        db.close()

    # Wrong code does not activate the account.
    assert verify("new.customer@example.com", "000000").status_code == 400
    verified = verify("new.customer@example.com", latest_code(mailbox))
    assert verified.status_code == 200, verified.text
    token = verified.json()["access_token"]
    assert client.get("/api/customer/auth/me", headers=auth(token)).json()[
        "email_verified"
    ] is True

    # Single use: the same code cannot verify again.
    assert verify("new.customer@example.com", latest_code(mailbox)).status_code == 409
    assert login_customer().startswith("ey")


def test_registration_passes_the_registered_name_to_the_mailer(mailbox):
    assert register(name="Abdul Aziz").status_code == 201
    assert mailbox.sent[0]["full_name"] == "Abdul Aziz"


def test_duplicate_email_is_rejected_before_and_after_verification(mailbox):
    assert register().status_code == 201
    assert register().status_code == 409
    verify("new.customer@example.com", latest_code(mailbox))
    again = register()
    assert again.status_code == 409
    assert "already exists" in again.json()["detail"].lower()


def test_otp_expiry_is_enforced(mailbox):
    assert register().status_code == 201
    db = SessionLocal()
    try:
        row = db.query(CustomerEmailVerification).one()
        row.expires_at = _utcnow() - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()
    response = verify("new.customer@example.com", latest_code(mailbox))
    assert response.status_code == 400
    assert "expired" in response.json()["detail"].lower()


def test_otp_incorrect_attempts_are_limited(mailbox):
    assert register().status_code == 201
    db = SessionLocal()
    try:
        row = db.query(CustomerEmailVerification).one()
        row.max_attempts = 2
        db.commit()
    finally:
        db.close()
    for _ in range(2):
        assert verify("new.customer@example.com", "000000").status_code == 400
    # Even the correct code is now rejected; a new code is required.
    assert verify("new.customer@example.com", latest_code(mailbox)).status_code == 400


def test_otp_resend_cooldown_hourly_limit_and_old_code_invalidated(mailbox, monkeypatch):
    monkeypatch.setattr(settings, "customer_otp_resend_cooldown_seconds", 60)
    assert register().status_code == 201
    old_code = latest_code(mailbox)
    assert client.post(
        "/api/customer/auth/resend-code", json={"email": "new.customer@example.com"}
    ).status_code == 429

    db = SessionLocal()
    try:
        row = db.query(CustomerEmailVerification).order_by(
            CustomerEmailVerification.id.desc()
        ).first()
        row.created_at = _utcnow() - timedelta(seconds=61)
        db.commit()
    finally:
        db.close()
    resent = client.post(
        "/api/customer/auth/resend-code", json={"email": "new.customer@example.com"}
    )
    assert resent.status_code == 200, resent.text
    new_code = latest_code(mailbox)
    assert new_code != old_code
    assert verify("new.customer@example.com", old_code).status_code == 400

    # Hourly cap counts every code issued in the last hour.
    monkeypatch.setattr(settings, "customer_otp_resend_cooldown_seconds", 0)
    monkeypatch.setattr(settings, "customer_otp_max_sends_per_hour", 2)
    limited = client.post(
        "/api/customer/auth/resend-code", json={"email": "new.customer@example.com"}
    )
    assert limited.status_code == 429
    assert verify("new.customer@example.com", new_code).status_code == 200


def test_resend_for_unknown_email_is_generic_and_sends_nothing(mailbox):
    response = client.post(
        "/api/customer/auth/resend-code", json={"email": "nobody@example.com"}
    )
    assert response.status_code == 200
    assert "if an unverified account exists" in response.json()["message"].lower()
    assert mailbox.sent == []


def test_resend_email_failure_is_honest(mailbox, monkeypatch):
    assert register().status_code == 201
    monkeypatch.setattr(
        accounts_module, "email_service", Mailbox(error=EmailDeliveryError("boom"))
    )
    response = client.post(
        "/api/customer/auth/resend-code", json={"email": "new.customer@example.com"}
    )
    assert response.status_code == 503


def test_unverified_customer_cannot_login(mailbox):
    assert register().status_code == 201
    response = client.post(
        "/api/customer/auth/login",
        json={"email": "new.customer@example.com", "password": PASSWORD},
    )
    assert response.status_code == 403
    assert "verify" in response.json()["detail"].lower()


def test_otp_is_never_written_to_logs_or_api_responses(mailbox, caplog):
    with caplog.at_level(logging.DEBUG):
        response = register()
        code = latest_code(mailbox)
        verify("new.customer@example.com", code)
    assert code not in caplog.text
    assert code not in response.text


# ---------------------------------------------------------------------------
# Refresh-token rotation and logout
# ---------------------------------------------------------------------------


def test_customer_refresh_rotation_reuse_detection_and_logout(mailbox):
    assert register().status_code == 201
    assert verify("new.customer@example.com", latest_code(mailbox)).status_code == 200
    cookie_name = settings.customer_refresh_cookie_name
    original = client.cookies.get(cookie_name)
    assert original

    refreshed = client.post("/api/customer/auth/refresh", headers=ORIGIN_HEADERS)
    assert refreshed.status_code == 200, refreshed.text
    rotated = client.cookies.get(cookie_name)
    assert rotated and rotated != original

    # Replaying the rotated-out token revokes the whole session.
    client.cookies.clear()
    replay = client.post(
        "/api/customer/auth/refresh",
        headers={**ORIGIN_HEADERS, "Cookie": f"{cookie_name}={original}"},
    )
    assert replay.status_code == 401
    # The rotated token is dead too, because the session was revoked.
    client.cookies.clear()
    after = client.post(
        "/api/customer/auth/refresh",
        headers={**ORIGIN_HEADERS, "Cookie": f"{cookie_name}={rotated}"},
    )
    assert after.status_code == 401
    assert client.post("/api/customer/auth/logout").status_code == 200


# ---------------------------------------------------------------------------
# Directory and discovery
# ---------------------------------------------------------------------------


def test_company_directory_requires_authentication():
    assert client.get("/api/customer/companies").status_code == 401
    assert client.post("/api/customer/discovery", json={"message": "website"}).status_code == 401


def test_directory_and_detail_expose_only_seeded_public_data(mailbox):
    seed_staff_tenant()
    seed_demo()
    token = register_and_login(mailbox)

    response = client.get("/api/customer/companies", headers=auth(token))
    assert response.status_code == 200, response.text
    companies = response.json()["companies"]
    assert len(companies) == 5
    assert {company["name"] for company in companies} == {
        "Webora Digital",
        "Motionova Studios",
        "Brandora Group",
        "Nexora Technologies",
        "Elevanta Consulting",
    }
    assert all(company["is_demo"] for company in companies)
    # The real owner company is not part of the customer directory.
    assert all(company["slug"] != "owner-company" for company in companies)

    webora = next(company for company in companies if company["slug"] == "webora-digital")
    detail = client.get(
        f"/api/customer/companies/{webora['id']}", headers=auth(token)
    ).json()
    assert detail["industry"] == "Web Development and Digital Marketing"
    assert detail["founded_year"] == 2018
    assert len(detail["services"]) == 7
    business = next(
        package for package in detail["packages"] if package["name"] == "Business Website"
    )
    assert business["price_cents"] == 29900
    assert business["service_name"] == "Business Website Development"
    assert any(policy["kind"] == "policy" for policy in detail["policies"])
    assert any(policy["kind"] == "faq" for policy in detail["policies"])

    assert (
        client.get("/api/customer/companies/999999", headers=auth(token)).status_code
        == 404
    )


def test_recommendation_matching_uses_the_persisted_catalogue(mailbox):
    seed_demo()
    db = SessionLocal()
    try:
        catalogue = load_catalogue(db)
    finally:
        db.close()
    cases = {
        "I need a website for my business": "Webora Digital",
        "I need a logo and brand identity": "Brandora Group",
        "I want a 2D animation explainer": "Motionova Studios",
        "I need AI automation and a CRM": "Nexora Technologies",
        "I need business strategy and market research": "Elevanta Consulting",
    }
    for query, expected in cases.items():
        matches = match_companies(query, catalogue)
        assert matches, query
        assert matches[0].name == expected, (query, matches)


def test_discovery_api_is_authenticated_and_grounded(mailbox, fake_llm):
    seed_demo()
    token = register_and_login(mailbox)
    response = client.post(
        "/api/customer/discovery",
        headers=auth(token),
        json={"message": "I need an affordable website for my shop"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer"] == "TEST-AI answer."
    assert body["recommendations"][0]["company_name"] == "Webora Digital"
    system_prompt = fake_llm.calls[-1][0].content
    assert "Webora Digital" in system_prompt
    assert "Business Website" in system_prompt
    assert "$299.00" in system_prompt
    assert "fictional demonstration" in system_prompt.lower()


def test_discovery_prompt_contains_only_public_catalogue_data(
    mailbox, fake_llm
):
    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    relationship = make_relationship("alpha@example.com", "webora-digital")
    add_purchase(
        relationship,
        ref="WEB-PRIVATE-9",
        service="Secret Retainer",
        details="Private account note that must never reach discovery.",
    )

    response = client.post(
        "/api/customer/discovery",
        headers=auth(token),
        json={"message": "I need a website for my business"},
    )
    assert response.status_code == 200, response.text
    prompt = fake_llm.calls[-1][0].content
    assert "Webora Digital" in prompt
    assert "alpha@example.com" not in prompt
    assert "WEB-PRIVATE-9" not in prompt
    assert "Secret Retainer" not in prompt
    assert "Private account note" not in prompt


# ---------------------------------------------------------------------------
# Customer codes, purchases and cross-customer isolation
# ---------------------------------------------------------------------------


def test_customer_code_is_company_scoped_and_ownership_checked(mailbox):
    seed_demo()
    token_a = register_and_login(mailbox, "alpha@example.com", "Alpha Customer")
    token_b = register_and_login(mailbox, "beta@example.com", "Beta Customer")
    webora = make_relationship("alpha@example.com", "webora-digital")
    motionova = make_relationship("alpha@example.com", "motionova-studios")

    ok = client.post(
        f"/api/customer/companies/{webora['company_id']}/verify-code",
        headers=auth(token_a),
        json={"customer_code": webora["code"]},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["verified"] is True

    wrong_company = client.post(
        f"/api/customer/companies/{motionova['company_id']}/verify-code",
        headers=auth(token_a),
        json={"customer_code": webora["code"]},
    )
    assert wrong_company.status_code == 404

    not_owner = client.post(
        f"/api/customer/companies/{webora['company_id']}/verify-code",
        headers=auth(token_b),
        json={"customer_code": webora["code"]},
    )
    assert not_owner.status_code == 404
    # The error never confirms whether the code exists for someone else.
    assert "could not verify" in not_owner.json()["detail"].lower()

    no_relationship = client.get(
        f"/api/customer/companies/{webora['company_id']}/purchases",
        headers=auth(token_b),
    )
    assert no_relationship.status_code == 404


def test_purchase_history_is_relationship_scoped(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    webora = make_relationship("alpha@example.com", "webora-digital")
    motionova = make_relationship("alpha@example.com", "motionova-studios")
    add_purchase(webora, ref="WEB-OWN-1", service="Business Website", details="website work")
    add_purchase(motionova, ref="MOT-OWN-1", service="2D Animation", details="animation work", amount=34900)

    webora_rows = client.get(
        f"/api/customer/companies/{webora['company_id']}/purchases", headers=auth(token)
    ).json()
    motionova_rows = client.get(
        f"/api/customer/companies/{motionova['company_id']}/purchases", headers=auth(token)
    ).json()
    assert [row["purchase_ref"] for row in webora_rows] == ["WEB-OWN-1"]
    assert [row["purchase_ref"] for row in motionova_rows] == ["MOT-OWN-1"]

    relationships_response = client.get(
        "/api/customer/relationships", headers=auth(token)
    ).json()
    assert {row["company_name"] for row in relationships_response} == {
        "Webora Digital",
        "Motionova Studios",
    }
    detail = client.get(
        f"/api/customer/relationships/{webora['company_id']}", headers=auth(token)
    ).json()
    assert [row["purchase_ref"] for row in detail["purchases"]] == ["WEB-OWN-1"]


# ---------------------------------------------------------------------------
# Company-specific support
# ---------------------------------------------------------------------------


def test_support_context_requires_backend_code_verification(mailbox, fake_llm):
    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    relationship = make_relationship("alpha@example.com", "webora-digital")
    add_purchase(
        relationship,
        ref="WEB-SECRET-77",
        service="E-commerce Website",
        details="Private delivery configuration for order WEB-SECRET-77.",
    )
    company_id = relationship["company_id"]

    unverified = support_message(token, company_id, "Where is my order?")
    assert unverified.status_code == 200, unverified.text
    assert unverified.json()["verified"] is False
    prompt = fake_llm.calls[-1][0].content
    assert "NOT verified" in prompt
    assert "WEB-SECRET-77" not in prompt
    assert "Private delivery configuration" not in prompt

    wrong = support_message(token, company_id, "Where is my order?", code="WEB-0000")
    assert wrong.json()["verified"] is False
    assert "WEB-SECRET-77" not in fake_llm.calls[-1][0].content

    verified = support_message(
        token, company_id, "Where is my order?", code=relationship["code"]
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["verified"] is True
    verified_prompt = fake_llm.calls[-1][0].content
    assert "WEB-SECRET-77" in verified_prompt
    assert relationship["code"] in verified_prompt


def test_support_conversations_are_company_scoped(mailbox, fake_llm):
    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    webora = make_relationship("alpha@example.com", "webora-digital")
    motionova = make_relationship("alpha@example.com", "motionova-studios")

    assert support_message(token, webora["company_id"], "Hello Webora").status_code == 200
    webora_history = client.get(
        f"/api/customer/companies/{webora['company_id']}/support/history",
        headers=auth(token),
    ).json()["messages"]
    motionova_history = client.get(
        f"/api/customer/companies/{motionova['company_id']}/support/history",
        headers=auth(token),
    ).json()["messages"]
    assert [message["content"] for message in webora_history] == [
        "Hello Webora",
        "TEST-AI answer.",
    ]
    assert motionova_history == []


def test_support_reports_provider_failure_honestly(mailbox, monkeypatch):
    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    relationship = make_relationship("alpha@example.com", "webora-digital")

    class FailingLLM:
        def chat(self, messages, **kwargs):
            from app.llm.errors import LLMUnavailableError

            raise LLMUnavailableError("down")

    monkeypatch.setattr(support_module, "llm_service", FailingLLM())
    response = support_message(token, relationship["company_id"], "Hello?")
    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Seeding
# ---------------------------------------------------------------------------


def test_demo_seed_is_idempotent_and_preserves_existing_owner_data():
    tenant = seed_staff_tenant()
    seed_demo()
    db = SessionLocal()
    try:
        first = {
            "companies": db.query(Company).count(),
            "services": db.query(CompanyService).count(),
            "packages": db.query(CompanyPackage).count(),
            "accounts": db.query(CustomerAccount).count(),
            "relationships": db.query(CustomerCompanyRelationship).count(),
            "purchases": db.query(CustomerPurchase).count(),
            "customer_rows": db.query(Customer).count(),
        }
        owner_before = (
            db.query(User).filter(User.id == tenant["user_id"]).one().email,
            db.query(Company).filter(Company.id == tenant["company_id"]).one().name,
        )
    finally:
        db.close()

    seed_demo()

    db = SessionLocal()
    try:
        second = {
            "companies": db.query(Company).count(),
            "services": db.query(CompanyService).count(),
            "packages": db.query(CompanyPackage).count(),
            "accounts": db.query(CustomerAccount).count(),
            "relationships": db.query(CustomerCompanyRelationship).count(),
            "purchases": db.query(CustomerPurchase).count(),
            "customer_rows": db.query(Customer).count(),
        }
        owner_after = (
            db.query(User).filter(User.id == tenant["user_id"]).one().email,
            db.query(Company).filter(Company.id == tenant["company_id"]).one().name,
        )
        demo_company = db.query(Company).filter(Company.slug == "webora-digital").one()
        assert demo_company.is_demo is True
        owner_company = db.query(Company).filter(Company.id == tenant["company_id"]).one()
        assert owner_company.is_demo is False
    finally:
        db.close()

    assert first == second
    assert first["companies"] == 6  # owner company + five fictional companies
    assert first["accounts"] == 10
    assert first["relationships"] == 10
    assert first["purchases"] == 10
    assert owner_before == owner_after
    # The existing owner can still sign in after seeding.
    assert staff_login().startswith("ey")


def test_demo_seed_never_overwrites_a_non_demo_company():
    db = SessionLocal()
    try:
        db.add(
            Company(
                name="Real Webora",
                slug="webora-digital",
                status="active",
                is_demo=False,
            )
        )
        db.commit()
    finally:
        db.close()

    seed_demo()

    db = SessionLocal()
    try:
        company = db.query(Company).filter(Company.slug == "webora-digital").one()
        assert company.name == "Real Webora"
        assert company.is_demo is False
        # No catalogue rows were attached to the real company.
        assert (
            db.query(CompanyService)
            .filter(CompanyService.company_id == company.id)
            .count()
            == 0
        )
    finally:
        db.close()
