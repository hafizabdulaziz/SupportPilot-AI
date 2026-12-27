"""Customer platform: separate identity, OTP, directory, discovery and support.

All customer flows run against disposable SQLite and a test mailbox double.
No real email is sent and the seeded catalogue data lives only in the test DB.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

import pytest
from fastapi.testclient import TestClient

from app import auth_routes
from app.config import settings
from app.customers import accounts as accounts_module
from app.customers import relationships, support as support_module
from app.customers.catalogue import (
    catalogue_overview_text,
    company_packages,
    company_public_policies,
    company_services,
    load_catalogue,
)
from app.database import Base, SessionLocal, engine, get_db
from app.demo_seed import seed_demo_data
from app.discovery import assistant as discovery_assistant_module
from app.discovery.service import format_price, match_companies
from app.llm.contracts import LLMResponse
from app.llm.errors import LLMResponseError, LLMTimeoutError, LLMUnavailableError
from app.mail.errors import EmailDeliveryError, EmailNotConfiguredError
from app.main import app
from app.models import (
    Company,
    CompanyMembership,
    CompanyPackage,
    CompanyPolicy,
    CompanyService,
    Customer,
    CustomerAccount,
    CustomerCompanyRelationship,
    CustomerConversation,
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
    assert response.headers.get("X-Customer-Auth-Code") == "email_unavailable"
    assert "email" in response.json()["detail"].lower()
    db = SessionLocal()
    try:
        assert db.query(CustomerAccount).count() == 0
        assert db.query(CustomerEmailVerification).count() == 0
    finally:
        db.close()


def test_registration_smtp_failure_rolls_back_and_returns_503(monkeypatch):
    monkeypatch.setattr(
        accounts_module,
        "email_service",
        Mailbox(
            error=EmailDeliveryError(
                "The verification email could not be delivered. Please try again later."
            )
        ),
    )
    response = register("delivery.failure@example.com", "Delivery Failure")
    assert response.status_code == 503, response.text
    assert response.headers.get("X-Customer-Auth-Code") == "email_unavailable"
    assert "could not be delivered" in response.json()["detail"].lower()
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
    assert mailbox.sent[0]["ttl"] == 15


class _SkipFirstAccountLookupSession:
    """Simulates the race window between the existence check and INSERT."""

    def __init__(self, inner):
        self._inner = inner
        self._skipped = False

    def query(self, *entities, **kwargs):
        query = self._inner.query(*entities, **kwargs)
        if not self._skipped and entities and entities[0] is CustomerAccount:
            self._skipped = True
            return query.filter(CustomerAccount.id == -1)
        return query

    def __getattr__(self, name):
        return getattr(self._inner, name)


def test_concurrent_duplicate_registration_returns_safe_409_not_500(mailbox):
    assert register().status_code == 201
    assert len(mailbox.sent) == 1

    real_db = SessionLocal()
    racing = _SkipFirstAccountLookupSession(real_db)

    def override_get_db():
        yield racing

    app.dependency_overrides[get_db] = override_get_db
    try:
        response = register()
    finally:
        app.dependency_overrides.pop(get_db, None)
        real_db.close()

    assert response.status_code == 409, response.text
    assert response.headers.get("X-Customer-Auth-Code") == "verification_pending"
    assert "verify" in response.json()["detail"].lower() or "verification" in response.json()["detail"].lower()
    # The losing request must not send another code or leave partial state.
    assert len(mailbox.sent) == 1
    db = SessionLocal()
    try:
        assert db.query(CustomerAccount).count() == 1
        assert db.query(CustomerEmailVerification).count() == 1
    finally:
        db.close()


def test_duplicate_active_registration_race_returns_account_exists(mailbox):
    assert register().status_code == 201
    assert verify("new.customer@example.com", latest_code(mailbox)).status_code == 200

    real_db = SessionLocal()
    racing = _SkipFirstAccountLookupSession(real_db)

    def override_get_db():
        yield racing

    app.dependency_overrides[get_db] = override_get_db
    try:
        response = register()
    finally:
        app.dependency_overrides.pop(get_db, None)
        real_db.close()

    assert response.status_code == 409, response.text
    assert response.headers.get("X-Customer-Auth-Code") == "account_exists"
    assert "already exists" in response.json()["detail"].lower()


def test_customer_auth_mutations_validate_origin_when_present(mailbox):
    assert register().status_code == 201
    assert len(mailbox.sent) == 1

    bad_register = client.post(
        "/api/customer/auth/register",
        headers={"Origin": "https://evil.example"},
        json={
            "full_name": "Other Customer",
            "email": "other.customer@example.com",
            "password": PASSWORD,
        },
    )
    assert bad_register.status_code == 403
    assert len(mailbox.sent) == 1

    bad_login = client.post(
        "/api/customer/auth/login",
        headers={"Origin": "https://evil.example"},
        json={"email": "new.customer@example.com", "password": PASSWORD},
    )
    assert bad_login.status_code == 403

    assert verify("new.customer@example.com", latest_code(mailbox)).status_code == 200
    good_login = client.post(
        "/api/customer/auth/login",
        headers=ORIGIN_HEADERS,
        json={"email": "new.customer@example.com", "password": PASSWORD},
    )
    assert good_login.status_code == 200, good_login.text


def test_logout_without_credentials_is_idempotent_and_clears_cookie():
    for _ in range(2):
        out = client.post("/api/customer/auth/logout", headers=ORIGIN_HEADERS)
        assert out.status_code == 200, out.text
        set_cookie = out.headers.get("set-cookie", "").lower()
        assert set_cookie.startswith(settings.customer_refresh_cookie_name.lower() + "=")
        assert "max-age=0" in set_cookie


def test_login_and_registration_have_independent_rate_limit_buckets(mailbox):
    # The route decorators captured AUTH_RATE_LIMIT_PER_MINUTE=5 at import.
    auth_routes.auth_limiter.reset()
    for _ in range(5):
        attempt = client.post(
            "/api/customer/auth/login",
            json={"email": "nobody@example.com", "password": PASSWORD},
        )
        assert attempt.status_code == 401
    limited = client.post(
        "/api/customer/auth/login",
        json={"email": "nobody@example.com", "password": PASSWORD},
    )
    assert limited.status_code == 429
    # Exhausting the login bucket must not consume the registration bucket.
    created = register("bucket.customer@example.com", "Bucket Customer")
    assert created.status_code == 201, created.text


def test_pending_registration_and_unverified_login_return_recovery_codes(mailbox):
    created = register()
    assert created.status_code == 201, created.text
    assert "resend_cooldown_seconds" in created.json()

    duplicate = register()
    assert duplicate.status_code == 409
    assert duplicate.headers.get("X-Customer-Auth-Code") == "verification_pending"

    login_response = client.post(
        "/api/customer/auth/login",
        json={"email": "new.customer@example.com", "password": PASSWORD},
    )
    assert login_response.status_code == 403
    assert login_response.headers.get("X-Customer-Auth-Code") == "verification_required"

    assert verify("new.customer@example.com", latest_code(mailbox)).status_code == 200
    active_duplicate = register()
    assert active_duplicate.status_code == 409
    assert active_duplicate.headers.get("X-Customer-Auth-Code") == "account_exists"


def test_pending_recovery_includes_resend_cooldown_header(mailbox, monkeypatch):
    monkeypatch.setattr(settings, "customer_otp_resend_cooldown_seconds", 60)
    assert register().status_code == 201

    duplicate = register()
    assert duplicate.status_code == 409
    assert duplicate.headers.get("X-Customer-Auth-Code") == "verification_pending"
    duplicate_retry = int(duplicate.headers.get("Retry-After"))
    assert 1 <= duplicate_retry <= 60

    unverified_login = client.post(
        "/api/customer/auth/login",
        json={"email": "new.customer@example.com", "password": PASSWORD},
    )
    assert unverified_login.status_code == 403
    assert unverified_login.headers.get("X-Customer-Auth-Code") == "verification_required"
    login_retry = int(unverified_login.headers.get("Retry-After"))
    assert 1 <= login_retry <= 60


def test_registration_transaction_failure_rolls_back_without_leaking_details(
    mailbox, monkeypatch
):
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session as OrmSession

    def failing_commit(self):
        raise OperationalError(
            "INSERT", {}, Exception("simulated-database-detail")
        )

    with monkeypatch.context() as m:
        m.setattr(OrmSession, "commit", failing_commit)
        response = register()
    assert response.status_code == 503, response.text
    assert response.headers.get("X-Customer-Auth-Code") == "registration_unavailable"
    assert "simulated-database-detail" not in response.text
    assert "registration is temporarily unavailable" in response.json()["detail"].lower()
    assert len(mailbox.sent) == 1

    db = SessionLocal()
    try:
        assert db.query(CustomerAccount).count() == 0
        assert db.query(CustomerEmailVerification).count() == 0
    finally:
        db.close()


def test_login_session_commit_failure_returns_safe_503(mailbox, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session as OrmSession

    assert register().status_code == 201
    assert verify("new.customer@example.com", latest_code(mailbox)).status_code == 200
    client.cookies.clear()

    def failing_commit(self):
        raise OperationalError(
            "INSERT", {}, Exception("simulated-session-detail")
        )

    with monkeypatch.context() as m:
        m.setattr(OrmSession, "commit", failing_commit)
        response = client.post(
            "/api/customer/auth/login",
            json={"email": "new.customer@example.com", "password": PASSWORD},
        )
    assert response.status_code == 503, response.text
    assert "simulated-session-detail" not in response.text
    assert "access_token" not in response.json()
    assert "set-cookie" not in {k.lower() for k in response.headers.keys()}

    retry = client.post(
        "/api/customer/auth/login",
        json={"email": "new.customer@example.com", "password": PASSWORD},
    )
    assert retry.status_code == 200, retry.text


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
    for attempt in range(2):
        wrong = verify("new.customer@example.com", "000000")
        if attempt == 0:
            assert wrong.status_code == 400
            assert wrong.headers.get("X-Customer-Auth-Code") == "otp_invalid"
        else:
            assert wrong.status_code == 429
            assert wrong.headers.get("X-Customer-Auth-Code") == "otp_attempts_exceeded"
    # Even the correct code is now rejected; a new code is required.
    locked = verify("new.customer@example.com", latest_code(mailbox))
    assert locked.status_code == 429
    assert locked.headers.get("X-Customer-Auth-Code") == "otp_attempts_exceeded"


def test_otp_resend_cooldown_hourly_limit_and_old_code_invalidated(mailbox, monkeypatch):
    monkeypatch.setattr(settings, "customer_otp_resend_cooldown_seconds", 60)
    assert register().status_code == 201
    old_code = latest_code(mailbox)
    early = client.post(
        "/api/customer/auth/resend-code", json={"email": "new.customer@example.com"}
    )
    assert early.status_code == 429
    assert early.headers.get("X-Customer-Auth-Code") == "resend_cooldown"
    retry_after = int(early.headers.get("Retry-After"))
    assert 1 <= retry_after <= 60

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
    assert response.headers.get("X-Customer-Auth-Code") == "email_unavailable"
    db = SessionLocal()
    try:
        # Failed resend is rolled back: no extra verification row is left.
        assert db.query(CustomerEmailVerification).count() == 1
    finally:
        db.close()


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


def test_otp_specific_error_codes_for_expiry_and_attempt_limit(mailbox, monkeypatch):
    monkeypatch.setattr(settings, "customer_otp_resend_cooldown_seconds", 60)
    assert register().status_code == 201
    db = SessionLocal()
    try:
        row = db.query(CustomerEmailVerification).one()
        row.max_attempts = 1
        db.commit()
    finally:
        db.close()
    wrong = verify("new.customer@example.com", "000000")
    assert wrong.status_code == 429
    assert wrong.headers.get("X-Customer-Auth-Code") == "otp_attempts_exceeded"
    locked = verify("new.customer@example.com", latest_code(mailbox))
    assert locked.status_code == 429
    assert locked.headers.get("X-Customer-Auth-Code") == "otp_attempts_exceeded"
    # The exhausted code still enforces the resend cooldown.
    early = client.post(
        "/api/customer/auth/resend-code", json={"email": "new.customer@example.com"}
    )
    assert early.status_code == 429
    assert early.headers.get("X-Customer-Auth-Code") == "resend_cooldown"
    db = SessionLocal()
    try:
        row = db.query(CustomerEmailVerification).one()
        row.expires_at = _utcnow() - timedelta(minutes=1)
        row.attempts = 0
        row.consumed_at = None
        db.commit()
    finally:
        db.close()
    expired = verify("new.customer@example.com", latest_code(mailbox))
    assert expired.status_code == 400
    assert expired.headers.get("X-Customer-Auth-Code") == "otp_expired"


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


def test_logout_revokes_session_via_bearer_and_cookie_and_clears_cookie(mailbox):
    assert register().status_code == 201
    verified = verify("new.customer@example.com", latest_code(mailbox))
    assert verified.status_code == 200, verified.text
    token = verified.json()["access_token"]
    assert client.get("/api/customer/auth/me", headers=auth(token)).status_code == 200

    out = client.post("/api/customer/auth/logout", headers={**ORIGIN_HEADERS, **auth(token)})
    assert out.status_code == 200, out.text
    assert out.headers.get("set-cookie", "").lower().startswith(
        settings.customer_refresh_cookie_name.lower() + "="
    )
    assert client.get("/api/customer/auth/me", headers=auth(token)).status_code == 401
    assert client.post("/api/customer/auth/refresh", headers=ORIGIN_HEADERS).status_code == 401


def test_logout_with_bearer_only_revokes_the_session(mailbox):
    assert register().status_code == 201
    verified = verify("new.customer@example.com", latest_code(mailbox))
    assert verified.status_code == 200, verified.text
    token = verified.json()["access_token"]
    client.cookies.clear()
    out = client.post("/api/customer/auth/logout", headers={**ORIGIN_HEADERS, **auth(token)})
    assert out.status_code == 200, out.text
    assert client.get("/api/customer/auth/me", headers=auth(token)).status_code == 401


def test_logout_rejects_disallowed_origin_and_keeps_session(mailbox):
    assert register().status_code == 201
    verified = verify("new.customer@example.com", latest_code(mailbox))
    token = verified.json()["access_token"]
    bad = client.post(
        "/api/customer/auth/logout",
        headers={**auth(token), "Origin": "https://evil.example"},
    )
    assert bad.status_code == 403
    assert client.get("/api/customer/auth/me", headers=auth(token)).status_code == 200
    client.cookies.clear()
    assert client.post(
        "/api/customer/auth/logout", headers={**ORIGIN_HEADERS, **auth(token)}
    ).status_code == 200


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
    directory_body = response.json()
    assert "demo_data" not in directory_body
    companies = directory_body["companies"]
    assert len(companies) == 5
    assert {company["name"] for company in companies} == {
        "Webora Digital",
        "Motionova Studios",
        "Brandora Group",
        "Nexora Technologies",
        "Elevanta Consulting",
    }
    assert all("is_demo" not in company for company in companies)
    # The real owner company is not part of the customer directory.
    assert all(company["slug"] != "owner-company" for company in companies)

    webora = next(company for company in companies if company["slug"] == "webora-digital")
    detail = client.get(
        f"/api/customer/companies/{webora['id']}", headers=auth(token)
    ).json()
    assert detail["industry"] == "Web Development and Digital Marketing"
    assert detail["founded_year"] == 2018
    assert len(detail["services"]) >= 12
    business = next(
        package for package in detail["packages"] if package["name"] == "Business Website"
    )
    assert business["price_cents"] == 29900
    assert business["service_name"] == "Business Website Development"
    assert business["features"]
    assert business["duration"] == "3-4 weeks"
    assert any(policy["kind"] == "policy" for policy in detail["policies"])
    assert any(policy["kind"] == "faq" for policy in detail["policies"])
    assert detail["about"] and detail["mission"] and detail["vision"]
    assert len(detail["testimonials"]) == 3
    assert "is_demo" not in detail["testimonials"][0]
    assert "demo_data" not in detail
    assert detail["requirement_questions"]

    assert (
        client.get("/api/customer/companies/999999", headers=auth(token)).status_code
        == 404
    )



def test_catalogue_contact_metadata_never_exposes_placeholders(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "contacts@example.com")

    directory = client.get("/api/customer/companies", headers=auth(token)).json()
    assert len(directory["companies"]) == 5
    for company in directory["companies"]:
        payload = json.dumps(company).lower()
        assert company["website_url"] is None
        assert company["contact_email"] is None
        assert company["phone"] is None
        assert company["website_status"] == "not_provided"
        assert company["email_status"] == "not_provided"
        assert company["phone_status"] == "not_provided"
        assert company["location_status"] == "city_only"
        assert company["location"]
        for forbidden in ("example.com", "(demo)", "fictional"):
            assert forbidden not in payload

    webora = next(c for c in directory["companies"] if c["slug"] == "webora-digital")
    detail = client.get(
        f"/api/customer/companies/{webora['id']}", headers=auth(token)
    ).json()
    assert detail["location"] == "Lahore, Pakistan"
    assert detail["location_status"] == "city_only"
    assert detail["website_status"] == "not_provided"
    assert detail["email_status"] == "not_provided"
    assert detail["phone_status"] == "not_provided"
    for trigger in ("demo", "fictional", "example.com"):
        assert trigger not in json.dumps(detail).lower()


def test_reseeding_catalogue_retires_legacy_demo_pricing_notice(mailbox):
    seed_demo()
    db = SessionLocal()
    try:
        webora = db.query(Company).filter(Company.slug == "webora-digital").one()
        db.add(
            CompanyPolicy(
                company_id=webora.id,
                kind="terms",
                title="Demo pricing notice",
                content="All service descriptions and prices shown are fictional demonstration data.",
                is_public=True,
            )
        )
        db.commit()
    finally:
        db.close()

    seed_demo()
    token = register_and_login(mailbox, "legacy-notice@example.com")
    companies = client.get("/api/customer/companies", headers=auth(token)).json()["companies"]
    webora = next(c for c in companies if c["slug"] == "webora-digital")
    detail = client.get(
        f"/api/customer/companies/{webora['id']}", headers=auth(token)
    ).json()
    titles = {policy["title"] for policy in detail["policies"]}
    assert "Pricing notice" in titles
    assert "Demo pricing notice" not in titles
    assert "fictional demonstration" not in json.dumps(detail).lower()


def test_quote_packages_have_null_price_and_fixed_packages_are_positive(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "pricing@example.com")
    companies = client.get("/api/customer/companies", headers=auth(token)).json()[
        "companies"
    ]
    quote_codes = set()
    fixed_prices = {}
    fixed_count = 0
    for company in companies:
        detail = client.get(
            f"/api/customer/companies/{company['id']}", headers=auth(token)
        ).json()
        for package in detail["packages"]:
            if package["is_quote_based"]:
                assert package["price_cents"] is None
                quote_codes.add(package["code"])
            else:
                assert isinstance(package["price_cents"], int)
                assert package["price_cents"] > 0
                fixed_count += 1
                fixed_prices[(company["slug"], package["code"])] = package["price_cents"]
    assert fixed_count > 0
    assert quote_codes == {
        "custom-3d-production",
        "brand-launch-rollout",
        "systems-integration",
        "digital-transformation",
        "custom-engagement",
    }
    # The two previously zero-priced packages are published fixed-price
    # packages with a reasonable positive demonstration price.
    assert fixed_prices[("webora-digital", "custom-web-app-build")] == 299900
    assert fixed_prices[("nexora-technologies", "custom-software-build")] == 499900


def test_package_pricing_contract_and_database_reject_invalid_amounts(mailbox):
    from pydantic import ValidationError
    from sqlalchemy.exc import IntegrityError

    from app.schemas import CompanyPackageOut

    seed_demo()
    token = register_and_login(mailbox, "pricing-guard@example.com")
    companies = client.get("/api/customer/companies", headers=auth(token)).json()[
        "companies"
    ]
    sample = client.get(
        f"/api/customer/companies/{companies[0]['id']}", headers=auth(token)
    ).json()["packages"][0]

    base = {
        "id": sample["id"],
        "code": sample["code"],
        "name": sample["name"],
        "currency": sample["currency"],
        "service_id": sample["service_id"],
        "service_name": sample["service_name"],
    }
    for invalid in (
        {"is_quote_based": False, "price_cents": 0},
        {"is_quote_based": False, "price_cents": -100},
        {"is_quote_based": False, "price_cents": None},
        {"is_quote_based": True, "price_cents": 100},
    ):
        with pytest.raises(ValidationError):
            CompanyPackageOut(**base, **invalid)

    db = SessionLocal()
    try:
        fixed = (
            db.query(CompanyPackage)
            .filter(
                CompanyPackage.is_active.is_(True),
                CompanyPackage.is_quote_based.is_(False),
            )
            .first()
        )
        quote = (
            db.query(CompanyPackage)
            .filter(
                CompanyPackage.is_active.is_(True),
                CompanyPackage.is_quote_based.is_(True),
            )
            .first()
        )
        assert fixed is not None and quote is not None
        original_reference = quote.price_cents
        quote.price_cents = 100
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        quote.price_cents = original_reference
        fixed.price_cents = 0
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        fixed.price_cents = -500
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        fixed.price_cents = None
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_demo_company_owners_are_persisted_exposed_and_grounded_in_ai(
    mailbox, fake_llm
):
    seed_demo()
    token = register_and_login(mailbox)
    expected = {
        "webora-digital": "Hassan Raza",
        "motionova-studios": "Zara Qureshi",
        "brandora-group": "Daniyal Farooq",
        "nexora-technologies": "Mehreen Aslam",
        "elevanta-consulting": "Usman Tariq",
    }
    directory = client.get("/api/customer/companies", headers=auth(token)).json()[
        "companies"
    ]
    assert {row["slug"]: row["owner_name"] for row in directory} == expected
    expected_roles = {
        "webora-digital": "Founder & CEO",
        "motionova-studios": "Founder & Creative Director",
        "brandora-group": "Founder & Managing Partner",
        "nexora-technologies": "Founder & CEO",
        "elevanta-consulting": "Founder & CEO",
    }
    assert {row["slug"]: row["owner_role"] for row in directory} == expected_roles
    for row in directory:
        assert row["owner_name"] and row["owner_role"] and row["owner_bio"]

    webora = next(row for row in directory if row["slug"] == "webora-digital")
    detail = client.get(
        f"/api/customer/companies/{webora['id']}", headers=auth(token)
    ).json()
    assert detail["owner_name"] == "Hassan Raza"
    assert detail["owner_role"] == "Founder & CEO"
    assert "founder and ceo" in detail["owner_bio"].lower()
    assert "fictional" not in detail["owner_bio"].lower()

    # Owner facts come from persisted rows and reach company support + discovery.
    db = SessionLocal()
    try:
        company = db.query(Company).filter(Company.slug == "webora-digital").one()
        company.owner_name = "Persisted Owner Name"
        company.owner_role = "Persisted Owner Role"
        company.owner_bio = "Persisted owner biography for grounding."
        db.commit()
        company_id = company.id
    finally:
        db.close()

    response = support_message(token, company_id, "Who is the owner of this company?")
    assert response.status_code == 200, response.text
    prompt = fake_llm.calls[-1][0].content
    assert "Persisted Owner Name" in prompt
    assert "Persisted Owner Role" in prompt
    assert "Persisted owner biography" in prompt
    assert "never confuse the owner with staff, employees or customers" in prompt.lower()
    assert "Hassan Raza" not in prompt

    discovery = client.post(
        "/api/customer/discovery",
        headers=auth(token),
        json={"message": "Who owns Webora Digital?"},
    )
    assert discovery.status_code == 200, discovery.text
    discovery_prompt = fake_llm.calls[-1][0].content
    assert "Persisted Owner Name" in discovery_prompt


def test_missing_company_owner_is_reported_honestly_without_invention(
    mailbox, fake_llm
):
    seed_demo()
    token = register_and_login(mailbox)
    db = SessionLocal()
    try:
        company = db.query(Company).filter(Company.slug == "brandora-group").one()
        company.owner_name = None
        company.owner_role = None
        company.owner_bio = None
        db.commit()
        company_id = company.id
    finally:
        db.close()

    detail = client.get(
        f"/api/customer/companies/{company_id}", headers=auth(token)
    ).json()
    assert detail["owner_name"] is None
    assert detail["owner_bio"] is None

    response = support_message(token, company_id, "Who is the company owner?")
    assert response.status_code == 200, response.text
    prompt = fake_llm.calls[-1][0].content
    assert "No owner or founder is recorded" in prompt
    assert "Daniyal Farooq" not in prompt
    assert "never invent an owner if none is recorded" in prompt.lower()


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
    assert "USD 299.00" in system_prompt
    assert "fictional demonstration" not in system_prompt.lower()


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
    assert "has not verified" in prompt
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
    # The customer code is a shared secret; it must not be sent to the model.
    assert relationship["code"] not in verified_prompt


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


def test_general_company_support_works_without_relationship_or_code_and_creates_none(
    mailbox, fake_llm
):
    seed_demo()
    token = register_and_login(mailbox, "browse@example.com", "Browse Customer")
    companies = client.get("/api/customer/companies", headers=auth(token)).json()[
        "companies"
    ]
    brandora = next(c for c in companies if c["slug"] == "brandora-group")

    # Browsing the directory and opening a company profile creates nothing.
    detail = client.get(
        f"/api/customer/companies/{brandora['id']}", headers=auth(token)
    )
    assert detail.status_code == 200, detail.text
    assert detail.json()["owner_name"] == "Daniyal Farooq"
    assert client.get("/api/customer/relationships", headers=auth(token)).json() == []
    db = SessionLocal()
    try:
        account = (
            db.query(CustomerAccount)
            .filter(CustomerAccount.email == "browse@example.com")
            .one()
        )
        assert (
            db.query(CustomerCompanyRelationship)
            .filter(CustomerCompanyRelationship.customer_account_id == account.id)
            .count()
            == 0
        )
        # A support conversation for this account/company has no relationship.
        assert (
            db.query(CustomerConversation)
            .filter(
                CustomerConversation.customer_account_id == account.id,
                CustomerConversation.company_id == brandora["id"],
            )
            .count()
            == 0
        )
    finally:
        db.close()

    # General owner/services/pricing questions work with no relationship/code.
    answer = support_message(
        token,
        brandora["id"],
        "Who is the owner of Brandora Group?",
    )
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["verified"] is False
    assert body["response"]
    assert "company-specific code" not in body["response"].lower()
    prompt = fake_llm.calls[-1][0].content
    assert "Daniyal Farooq" in prompt
    assert "has not verified" in prompt
    assert "do not repeat a verification warning" in prompt.lower()
    assert "BRA-" not in prompt
    assert "customer code shown" not in prompt.lower()

    overview = support_message(
        token,
        brandora["id"],
        "List all services, packages, prices, policies and timelines",
    )
    assert overview.status_code == 200, overview.text
    assert overview.json()["intent"] == "catalogue_overview"
    assert "Logo" in overview.json()["response"] or "Brand" in overview.json()["response"]
    assert "verify" not in overview.json()["response"].lower()

    # Neither support nor history created a relationship or verification code.
    assert client.get("/api/customer/relationships", headers=auth(token)).json() == []
    db = SessionLocal()
    try:
        account = (
            db.query(CustomerAccount)
            .filter(CustomerAccount.email == "browse@example.com")
            .one()
        )
        assert (
            db.query(CustomerCompanyRelationship)
            .filter(CustomerCompanyRelationship.customer_account_id == account.id)
            .count()
            == 0
        )
        conversation = (
            db.query(CustomerConversation)
            .filter(
                CustomerConversation.customer_account_id == account.id,
                CustomerConversation.company_id == brandora["id"],
            )
            .one()
        )
        assert conversation.relationship_id is None
    finally:
        db.close()

    history = client.get(
        f"/api/customer/companies/{brandora['id']}/support/history",
        headers=auth(token),
    )
    assert history.status_code == 200, history.text
    history_messages = history.json()["messages"]
    assert [m["content"] for m in history_messages] == [
        "Who is the owner of Brandora Group?",
        body["response"],
        "List all services, packages, prices, policies and timelines",
        overview.json()["response"],
    ]

    # Streaming general support also works with no relationship.
    stream = client.post(
        f"/api/customer/companies/{brandora['id']}/support/stream",
        headers=auth(token),
        json={"message": "Tell me about Brandora Group"},
    )
    assert stream.status_code == 200, stream.text
    events = [json.loads(line) for line in stream.text.splitlines() if line.strip()]
    assert [event["type"] for event in events] == ["meta", "delta", "done"]
    assert events[0]["verified"] is False
    assert client.get("/api/customer/relationships", headers=auth(token)).json() == []


def test_purchase_specific_support_without_relationship_or_verified_code_hides_data(
    mailbox, fake_llm
):
    seed_demo()
    token = register_and_login(mailbox, "private@example.com", "Private Customer")
    company = company_by_slug("webora-digital")

    response = support_message(token, company.id, "Did my payment go through?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verified"] is False
    assert body["intent"] == "payment_verification_required"
    assert "verified" in body["response"].lower()
    assert fake_llm.calls == []
    assert client.get("/api/customer/relationships", headers=auth(token)).json() == []


def test_order_action_intentionally_creates_relationship_without_exposing_code(
    mailbox, fake_llm
):
    token, webora, detail = webora_company_and_packages(mailbox)
    assert client.get("/api/customer/relationships", headers=auth(token)).json() == []
    business = next(p for p in detail["packages"] if p["name"] == "Business Website")

    created = client.post(
        "/api/customer/orders",
        headers=auth(token),
        json={"company_id": webora["id"], "package_id": business["id"]},
    )
    assert created.status_code == 201, created.text
    rows = client.get("/api/customer/relationships", headers=auth(token)).json()
    assert len(rows) == 1
    assert rows[0]["company_id"] == webora["id"]
    assert rows[0]["code_verified"] is False
    assert "customer_code" not in rows[0]
    assert "WEB-" not in json.dumps(rows)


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


# ---------------------------------------------------------------------------
# Customer orders, quotations, staff management and streaming
# ---------------------------------------------------------------------------


def make_demo_staff(slug: str, email: str, role: str = "owner") -> dict:
    db = SessionLocal()
    try:
        company = db.query(Company).filter(Company.slug == slug).one()
        user = User(email=email, hashed_password=STAFF_HASH, is_active=True)
        db.add(user)
        db.flush()
        db.add(
            CompanyMembership(
                user_id=user.id,
                company_id=company.id,
                role=role,
                status="active",
            )
        )
        db.commit()
        return {"user_id": user.id, "company_id": company.id, "email": email}
    finally:
        db.close()


def webora_company_and_packages(mailbox):
    seed_demo()
    token = register_and_login(mailbox)
    companies = client.get("/api/customer/companies", headers=auth(token)).json()["companies"]
    webora = next(c for c in companies if c["slug"] == "webora-digital")
    detail = client.get(
        f"/api/customer/companies/{webora['id']}", headers=auth(token)
    ).json()
    return token, webora, detail


def test_chat_order_intent_prepares_draft_and_requires_explicit_confirmation(
    mailbox, fake_llm
):
    token, webora, detail = webora_company_and_packages(mailbox)
    business = next(p for p in detail["packages"] if p["name"] == "Business Website")

    response = support_message(
        token, webora["id"], "I want to order the Business Website package for my company"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "order_draft"
    assert body["order"]["status"] == "draft"
    assert body["order"]["total_cents"] == 29900
    assert body["order"]["payment_status"] == "not_applicable"
    assert body["order"]["items"][0]["package_id"] == business["id"]
    assert "not submitted" in body["response"].lower() or "nothing has been ordered" in body["response"].lower()
    assert "confirm_order" in body["actions"]
    # Order intents are handled deterministically from the database.
    assert fake_llm.calls == []

    order_id = body["order"]["id"]
    listed = client.get(
        f"/api/customer/orders?company_id={webora['id']}", headers=auth(token)
    )
    assert listed.status_code == 200, listed.text
    assert [row["order_ref"] for row in listed.json()] == [body["order"]["order_ref"]]

    confirmed = client.post(
        f"/api/customer/orders/{order_id}/confirm", headers=auth(token)
    )
    assert confirmed.status_code == 200, confirmed.text
    confirmed_body = confirmed.json()
    assert confirmed_body["status"] == "pending_payment"
    assert confirmed_body["payment_status"] == "manual_payment_pending"
    assert [event["event_type"] for event in confirmed_body["events"]] == [
        "draft_created",
        "confirmed",
    ]
    # Repeating confirmation is rejected and never claims payment.
    again = client.post(f"/api/customer/orders/{order_id}/confirm", headers=auth(token))
    assert again.status_code == 409

    # A status question is not an order intent and still goes to the LLM.
    question = support_message(token, webora["id"], "Where is my order?")
    assert question.status_code == 200, question.text
    assert question.json()["intent"] == "general"
    assert len(fake_llm.calls) == 1
    all_orders = client.get("/api/customer/orders", headers=auth(token)).json()
    assert len(all_orders) == 1


def test_chat_can_confirm_a_draft_explicitly_without_creating_duplicates(mailbox, fake_llm):
    token, webora, _detail = webora_company_and_packages(mailbox)
    first = support_message(token, webora["id"], "Please order the SEO Starter package")
    assert first.status_code == 200, first.text
    ref = first.json()["order"]["order_ref"]
    assert first.json()["order"]["status"] == "draft"

    # Same package mentioned again reuses the draft instead of duplicating it.
    again = support_message(token, webora["id"], "I want to order SEO Starter")
    assert again.json()["order"]["order_ref"] == ref
    assert len(client.get("/api/customer/orders", headers=auth(token)).json()) == 1

    confirmed = support_message(token, webora["id"], f"confirm {ref}")
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["intent"] == "order_confirmed"
    assert body["order"]["status"] == "pending_payment"
    assert "no online payment has been taken" in body["response"].lower()
    assert fake_llm.calls == []


def test_intake_questions_are_service_scoped_and_explain_optional_deadlines(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "intake@example.com")
    directory = client.get("/api/customer/companies", headers=auth(token)).json()
    assert len(directory["companies"]) == 5

    for summary in directory["companies"]:
        detail = client.get(
            f"/api/customer/companies/{summary['id']}", headers=auth(token)
        ).json()
        questions = detail["requirement_questions"]
        assert questions
        for question in questions:
            assert question["key"] and question["label"] and question["prompt"]
            assert question["placeholder"]
            assert isinstance(question["required"], bool)
            assert question["categories"]
        assert any(question["required"] for question in questions)
        deadline_questions = [
            question for question in questions if "deadline" in question["label"].lower()
        ]
        assert deadline_questions
        for question in deadline_questions:
            assert question["required"] is False
            assert "exact date is not required" in question["prompt"].lower()

        for service in detail["services"]:
            matched = [
                question
                for question in questions
                if service["category"] in question["categories"]
            ]
            assert len(matched) >= 4, (detail["slug"], service["category"])
            assert len({question["key"] for question in matched}) == len(matched)
            assert sum(1 for question in matched if question["required"]) == 1
            matched_deadlines = [
                question for question in matched if "deadline" in question["label"].lower()
            ]
            assert matched_deadlines
            assert all(question["required"] is False for question in matched_deadlines)
            assert all(
                "exact date is not required" in question["prompt"].lower()
                for question in matched_deadlines
            )

        if detail["slug"] == "webora-digital":
            for service in detail["services"]:
                keys = {
                    question["key"]
                    for question in questions
                    if service["category"] in question["categories"]
                }
                if service["category"] == "Web Development":
                    assert "website_type" in keys and "marketing_goal" not in keys
                if service["category"] == "Digital Marketing":
                    assert "marketing_goal" in keys and "website_type" not in keys
        if detail["slug"] == "brandora-group":
            for service in detail["services"]:
                if service["category"] == "Branding":
                    continue
                matched = [
                    question
                    for question in questions
                    if service["category"] in question["categories"]
                ]
                assert all(
                    "brand" not in question["key"].lower()
                    and "brand" not in question["label"].lower()
                    for question in matched
                )
        if detail["slug"] in {"nexora-technologies", "elevanta-consulting"}:
            assert all(
                "brand" not in question["key"].lower()
                and "brand" not in question["label"].lower()
                for question in questions
            )


def test_fixed_price_intake_answers_status_history_and_private_notes(mailbox):
    token, webora, detail = webora_company_and_packages(mailbox)
    business = next(p for p in detail["packages"] if p["name"] == "Business Website")
    make_demo_staff("webora-digital", "webora.intake.owner@example.com", role="owner")
    make_demo_staff("webora-digital", "webora.intake.analyst@example.com", role="analyst")
    answers = {
        "website_type": "Business website",
        "timeline": "No fixed deadline yet",
        "features": "Lead forms and WhatsApp enquiries",
    }

    created = client.post(
        "/api/customer/orders",
        headers=auth(token),
        json={
            "company_id": webora["id"],
            "package_id": business["id"],
            "requirements": answers,
        },
    )
    assert created.status_code == 201, created.text
    order = created.json()
    order_id = order["id"]
    assert order["status"] == "draft"
    assert order["payment_status"] == "not_applicable"
    assert order["total_cents"] == 29900
    assert order["requirements"] == answers
    assert order["customer_notes"] is None
    assert "internal_notes" not in order
    assert [event["event_type"] for event in order["events"]] == ["draft_created"]

    staff = staff_login("webora.intake.owner@example.com")
    analyst = staff_login("webora.intake.analyst@example.com")

    # Staff see the same exact answers the customer submitted.
    staff_list = client.get("/api/orders", headers=auth(staff))
    assert staff_list.status_code == 200, staff_list.text
    assert [row["id"] for row in staff_list.json()["orders"]] == [order_id]
    assert staff_list.json()["orders"][0]["requirements"] == answers
    assert staff_list.json()["orders"][0]["customer_notes"] is None

    # Notes are optional staff-only data; analysts can read orders but cannot edit notes.
    assert client.get(f"/api/orders/{order_id}", headers=auth(analyst)).status_code == 200
    denied = client.put(
        f"/api/orders/{order_id}/notes",
        headers=auth(analyst),
        json={"internal_notes": "Not allowed"},
    )
    assert denied.status_code == 403
    rejected_empty = client.put(
        f"/api/orders/{order_id}/notes",
        headers=auth(staff),
        json={"internal_notes": ""},
    )
    assert rejected_empty.status_code == 422

    # Explicit customer confirmation submits the order for manual/offline payment only.
    confirmed = client.post(f"/api/customer/orders/{order_id}/confirm", headers=auth(token))
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "pending_payment"
    assert confirmed.json()["payment_status"] == "manual_payment_pending"
    assert [event["event_type"] for event in confirmed.json()["events"]] == [
        "draft_created",
        "confirmed",
    ]

    noted = client.put(
        f"/api/orders/{order_id}/notes",
        headers=auth(staff),
        json={"internal_notes": "  Call customer before starting.  "},
    )
    assert noted.status_code == 200, noted.text
    assert noted.json()["internal_notes"] == "Call customer before starting."
    assert (
        client.get(f"/api/orders/{order_id}", headers=auth(staff)).json()["internal_notes"]
        == "Call customer before starting."
    )

    # Internal notes and staff-only fields never appear in any customer response.
    customer_detail = client.get(f"/api/customer/orders/{order_id}", headers=auth(token))
    customer_list = client.get("/api/customer/orders", headers=auth(token))
    assert customer_detail.status_code == 200 and customer_list.status_code == 200
    customer_payload = json.dumps(
        {"detail": customer_detail.json(), "list": customer_list.json()}
    ).lower()
    assert "call customer before starting" not in customer_payload
    assert "internal_notes" not in customer_detail.json()
    assert all("internal_notes" not in row for row in customer_list.json())
    assert customer_detail.json()["requirements"] == answers

    # Status changes preserve manual/offline payment honesty and the timeline history.
    moved = client.post(
        f"/api/orders/{order_id}/status",
        headers=auth(staff),
        json={"status": "in_progress", "note": "Manual payment arranged offline."},
    )
    assert moved.status_code == 200, moved.text
    assert moved.json()["status"] == "in_progress"
    assert moved.json()["payment_status"] == "manual_or_offline"
    assert moved.json()["internal_notes"] == "Call customer before starting."
    assert moved.json()["events"][-1]["event_type"] == "status_changed"
    assert moved.json()["events"][-1]["to_status"] == "in_progress"
    assert moved.json()["events"][-1]["note"] == "Manual payment arranged offline."

    skip = client.post(
        f"/api/orders/{order_id}/status",
        headers=auth(staff),
        json={"status": "pending_payment"},
    )
    assert skip.status_code == 409

    completed = client.post(
        f"/api/orders/{order_id}/status",
        headers=auth(staff),
        json={"status": "completed"},
    )
    assert completed.status_code == 200, completed.text
    completed_body = completed.json()
    assert completed_body["status"] == "completed"
    assert completed_body["completed_at"]
    assert completed_body["payment_status"] == "manual_or_offline"
    assert completed_body["internal_notes"] == "Call customer before starting."
    assert completed_body["events"][-1]["note"] == "Company marked the order completed."
    assert [event["event_type"] for event in completed_body["events"]] == [
        "draft_created",
        "confirmed",
        "status_changed",
        "status_changed",
    ]

    customer_final = client.get(f"/api/customer/orders/{order_id}", headers=auth(token))
    assert customer_final.status_code == 200
    final_body = customer_final.json()
    assert final_body["status"] == "completed"
    assert final_body["payment_status"] == "manual_or_offline"
    assert final_body["requirements"] == answers
    final_events = final_body["events"]
    assert [event["event_type"] for event in final_events] == [
        "draft_created",
        "confirmed",
        "status_changed",
        "status_changed",
    ]
    assert "Payment is manual/offline" in final_events[1]["note"]
    assert final_events[2]["note"] == "Manual payment arranged offline."
    assert final_events[3]["note"] == "Company marked the order completed."
    assert "call customer before starting" not in json.dumps(final_body).lower()


def test_quote_based_order_staff_quotation_and_customer_acceptance(mailbox, fake_llm):
    seed_demo()
    make_demo_staff("nexora-technologies", "nexora.staff@example.com", role="owner")
    token = register_and_login(mailbox, "buyer@example.com", "Buyer")
    companies = client.get("/api/customer/companies", headers=auth(token)).json()["companies"]
    nexora = next(c for c in companies if c["slug"] == "nexora-technologies")
    detail = client.get(
        f"/api/customer/companies/{nexora['id']}", headers=auth(token)
    ).json()
    quote_pkg = next(p for p in detail["packages"] if p["is_quote_based"])

    response = support_message(
        token, nexora["id"], f"I want to request a quote for {quote_pkg['name']}"
    )
    assert response.status_code == 200, response.text
    draft = response.json()["order"]
    assert draft["status"] == "draft"
    assert draft["items"][0]["is_quote_based"] is True
    assert draft["total_cents"] == 0
    assert fake_llm.calls == []

    order_id = draft["id"]
    submitted = client.post(
        f"/api/customer/orders/{order_id}/confirm", headers=auth(token)
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "quotation_requested"
    assert submitted.json()["payment_status"] == "not_applicable"

    staff_token = staff_login("nexora.staff@example.com")
    staff_orders = client.get("/api/orders", headers=auth(staff_token))
    assert staff_orders.status_code == 200, staff_orders.text
    assert [o["id"] for o in staff_orders.json()["orders"]] == [order_id]

    # A staff member cannot skip the quotation workflow with a status change.
    bad = client.post(
        f"/api/orders/{order_id}/status",
        headers=auth(staff_token),
        json={"status": "in_progress"},
    )
    assert bad.status_code == 409, bad.text

    quoted = client.post(
        f"/api/orders/{order_id}/quotation",
        headers=auth(staff_token),
        json={"quotation_amount_cents": 125000, "quotation_notes": "Manual demo quotation.", "send": True},
    )
    assert quoted.status_code == 200, quoted.text
    quoted_body = quoted.json()
    assert quoted_body["status"] == "quotation_sent"
    assert quoted_body["quotation_amount_cents"] == 125000
    assert quoted_body["quotation_ref"] == draft["order_ref"].replace("-ORD-", "-QUO-")

    # Customer sees the manual quotation and accepts it explicitly.
    seen = client.get(f"/api/customer/orders/{order_id}", headers=auth(token))
    assert seen.status_code == 200, seen.text
    assert seen.json()["status"] == "quotation_sent"
    assert seen.json()["quotation_amount_cents"] == 125000
    assert seen.json()["payment_status"] == "not_applicable"

    accepted = client.post(
        f"/api/customer/orders/{order_id}/accept-quotation", headers=auth(token)
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "pending_payment"
    assert accepted.json()["payment_status"] == "manual_payment_pending"

    in_progress = client.post(
        f"/api/orders/{order_id}/status",
        headers=auth(staff_token),
        json={"status": "in_progress", "note": "Manual payment arranged offline."},
    )
    assert in_progress.status_code == 200, in_progress.text
    assert in_progress.json()["status"] == "in_progress"
    assert in_progress.json()["payment_status"] == "manual_or_offline"

    completed = client.post(
        f"/api/orders/{order_id}/status",
        headers=auth(staff_token),
        json={"status": "completed"},
    )
    assert completed.status_code == 200, completed.text
    events = [event["event_type"] for event in completed.json()["events"]]
    assert events == [
        "draft_created",
        "confirmed",
        "quotation_sent",
        "quotation_accepted",
        "status_changed",
        "status_changed",
    ]
    assert all(event["actor_type"] in {"customer", "staff"} for event in completed.json()["events"])


def test_order_prices_are_server_side_and_tenant_isolated(mailbox):
    token, webora, detail = webora_company_and_packages(mailbox)
    business = next(p for p in detail["packages"] if p["name"] == "Business Website")
    companies = client.get("/api/customer/companies", headers=auth(token)).json()["companies"]
    elevanta = next(c for c in companies if c["slug"] == "elevanta-consulting")

    # Browser-supplied price fields are ignored; the catalogue price wins.
    created = client.post(
        "/api/customer/orders",
        headers=auth(token),
        json={
            "company_id": webora["id"],
            "package_id": business["id"],
            "price_cents": 1,
            "total_cents": 1,
            "requirements": {"business_name": "Demo Shop", "pages": 8},
        },
    )
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["total_cents"] == 29900
    assert order["items"][0]["unit_price_cents"] == 29900
    assert order["requirements"] == {"business_name": "Demo Shop", "pages": 8}

    # Cross-company package ids are rejected.
    wrong_company = client.post(
        "/api/customer/orders",
        headers=auth(token),
        json={"company_id": elevanta["id"], "package_id": business["id"]},
    )
    assert wrong_company.status_code == 404

    # A second customer cannot read or mutate the first customer's order.
    other_token = register_and_login(mailbox, "other@example.com", "Other")
    for method, path, body in (
        ("get", f"/api/customer/orders/{order['id']}", None),
        ("post", f"/api/customer/orders/{order['id']}/confirm", None),
        ("post", f"/api/customer/orders/{order['id']}/cancel", {}),
    ):
        response = getattr(client, method)(
            path,
            headers=auth(other_token),
            **({"json": body} if body is not None else {}),
        )
        assert response.status_code == 404, (method, path, response.text)
    assert client.get("/api/customer/orders", headers=auth(other_token)).json() == []

    # Staff are scoped to their own company too.
    make_demo_staff("webora-digital", "webora.staff@example.com", role="agent")
    make_demo_staff("elevanta-consulting", "elevanta.staff@example.com", role="owner")
    webora_staff = staff_login("webora.staff@example.com")
    elevanta_staff = staff_login("elevanta.staff@example.com")
    assert [o["id"] for o in client.get("/api/orders", headers=auth(webora_staff)).json()["orders"]] == [order["id"]]
    assert client.get("/api/orders", headers=auth(elevanta_staff)).json()["orders"] == []
    assert client.get(f"/api/orders/{order['id']}", headers=auth(elevanta_staff)).status_code == 404

    # Analyst can read but cannot mutate.
    make_demo_staff("webora-digital", "webora.analyst@example.com", role="analyst")
    analyst = staff_login("webora.analyst@example.com")
    assert client.get("/api/orders", headers=auth(analyst)).status_code == 200
    denied = client.post(
        f"/api/orders/{order['id']}/status",
        headers=auth(analyst),
        json={"status": "cancelled"},
    )
    assert denied.status_code == 403

    # Customer cancellation of a draft is allowed; closed orders reject changes.
    cancelled = client.post(
        f"/api/customer/orders/{order['id']}/cancel",
        headers=auth(token),
        json={"reason": "Changed my mind"},
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["events"][-1]["event_type"] == "cancelled"
    assert client.post(f"/api/customer/orders/{order['id']}/confirm", headers=auth(token)).status_code == 409


def test_support_stream_emits_ndjson_events_for_chat(mailbox, fake_llm):
    token, webora, _detail = webora_company_and_packages(mailbox)

    order_stream = client.post(
        f"/api/customer/companies/{webora['id']}/support/stream",
        headers=auth(token),
        json={"message": "I want to order the Business Website package"},
    )
    assert order_stream.status_code == 200, order_stream.text
    events = [json.loads(line) for line in order_stream.text.splitlines() if line.strip()]
    assert [event["type"] for event in events] == ["meta", "delta", "done"]
    assert events[0]["intent"] == "order_draft"
    assert events[-1]["order"]["status"] == "draft"
    assert "draft" in events[1]["content"].lower()
    assert fake_llm.calls == []

    answer_stream = client.post(
        f"/api/customer/companies/{webora['id']}/support/stream",
        headers=auth(token),
        json={"message": "Hello Webora, what do you do?"},
    )
    assert answer_stream.status_code == 200, answer_stream.text
    answer_events = [json.loads(line) for line in answer_stream.text.splitlines() if line.strip()]
    assert [event["type"] for event in answer_events] == ["meta", "delta", "done"]
    assert answer_events[1]["content"] == "TEST-AI answer."
    assert answer_events[-1]["model"] == "test-model"
    assert len(fake_llm.calls) == 1
    history = client.get(
        f"/api/customer/companies/{webora['id']}/support/history",
        headers=auth(token),
    ).json()["messages"]
    assert [(item["role"], item["content"]) for item in history[-2:]] == [
        ("user", "Hello Webora, what do you do?"),
        ("assistant", "TEST-AI answer."),
    ]


def test_discovery_uses_recent_history_and_reports_latency(mailbox, fake_llm):
    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    response = client.post(
        "/api/customer/discovery",
        headers=auth(token),
        json={
            "message": "How much does it cost?",
            "history": [
                {"role": "user", "content": "I need a logo and brand identity"},
                {"role": "assistant", "content": "Brandora Group can help."},
            ],
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["recommendations"][0]["company_name"] == "Brandora Group"
    assert isinstance(body["latency_ms"], int)
    messages = fake_llm.calls[-1]
    assert [message.role for message in messages] == ["system", "user", "assistant", "user"]
    prompt = messages[0].content
    assert "Brandora Group" in prompt
    assert "Logo Essentials" in prompt
    assert "fictional demonstration" not in prompt.lower()


# ---------------------------------------------------------------------------
# Verification states, context retrieval, payment safety and AI failures
# ---------------------------------------------------------------------------


def _relationship_row(token: str, company_id: int) -> dict:
    rows = client.get("/api/customer/relationships", headers=auth(token)).json()
    return next(row for row in rows if row["company_id"] == company_id)


def test_code_verification_state_is_distinct_and_persisted(mailbox, fake_llm):
    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    relationship = make_relationship("alpha@example.com", "webora-digital")
    add_purchase(
        relationship,
        ref="WEB-VERIFY-1",
        service="Business Website",
        details="Private delivery configuration for WEB-VERIFY-1.",
    )
    company_id = relationship["company_id"]

    # A relationship is not the same as code verification, and its expected
    # customer code is never exposed by the API.
    row = _relationship_row(token, company_id)
    assert row["code_verified"] is False
    assert row["code_verified_at"] is None
    assert "customer_code" not in row

    unverified = support_message(token, company_id, "Where is my order?")
    assert unverified.json()["verified"] is False
    assert "WEB-VERIFY-1" not in fake_llm.calls[-1][0].content

    wrong = client.post(
        f"/api/customer/companies/{company_id}/verify-code",
        headers=auth(token),
        json={"customer_code": "WEB-0000"},
    )
    assert wrong.status_code == 404
    assert _relationship_row(token, company_id)["code_verified"] is False

    # Explicit verification persists and is distinct from account/email auth.
    verified = client.post(
        f"/api/customer/companies/{company_id}/verify-code",
        headers=auth(token),
        json={"customer_code": relationship["code"]},
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["verified"] is True
    assert "customer_code" not in verified.json()
    row = _relationship_row(token, company_id)
    assert row["code_verified"] is True
    assert row["code_verified_at"]

    # Subsequent support turns do not need to resend the code.
    after = support_message(token, company_id, "Where is my order?")
    assert after.status_code == 200, after.text
    assert after.json()["verified"] is True
    assert "WEB-VERIFY-1" in fake_llm.calls[-1][0].content

    # A mismatched code in a support payload never grants context.
    mismatched = support_message(
        token, company_id, "Where is my order?", code="WEB-0000"
    )
    assert mismatched.json()["verified"] is False
    assert "WEB-VERIFY-1" not in fake_llm.calls[-1][0].content

    # The failed attempt did not erase the earlier explicit verification.
    again = support_message(token, company_id, "Where is my order?")
    assert again.json()["verified"] is True


def test_support_context_selects_relevant_far_catalogue_chunks_within_company(
    mailbox, fake_llm
):
    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    relationship = make_relationship("alpha@example.com", "webora-digital")
    company_id = relationship["company_id"]

    hosting = support_message(
        token, company_id, "How much is Managed Hosting and what does it include?"
    )
    assert hosting.status_code == 200, hosting.text
    prompt = fake_llm.calls[-1][0].content
    # Managed Hosting is the 21st Webora package; the old fixed 2400-char
    # prefix truncation dropped it. Relevance selection must include it.
    assert "Managed Hosting" in prompt
    assert "79.00" in prompt

    policy = support_message(
        token,
        company_id,
        "What is the revision policy and how long does a website take?",
    )
    assert policy.status_code == 200, policy.text
    prompt = fake_llm.calls[-1][0].content
    assert "Revision policy" in prompt
    assert "Further changes are quoted separately" in prompt
    assert "Starter sites take about two weeks" in prompt
    # No other company's unique catalogue rows may enter the prompt.
    assert "Brandora Group" not in prompt
    assert "Logo Essentials" not in prompt


def test_payment_question_is_backend_grounded_and_never_claims_paid(mailbox, fake_llm):
    token, webora, _detail = webora_company_and_packages(mailbox)
    company_id = webora["id"]

    draft = support_message(
        token, company_id, "I want to order the Business Website package"
    ).json()
    order_ref = draft["order"]["order_ref"]
    confirmed = support_message(token, company_id, f"confirm {order_ref}")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["order"]["status"] == "pending_payment"
    assert confirmed.json()["order"]["payment_status"] == "manual_payment_pending"
    assert fake_llm.calls == []

    # Unverified: no order detail is disclosed and the model is not asked.
    unverified = support_message(token, company_id, "Did my payment go through?")
    assert unverified.status_code == 200, unverified.text
    assert unverified.json()["intent"] == "payment_verification_required"
    assert unverified.json()["verified"] is False
    assert order_ref not in unverified.json()["response"]
    assert "manually/offline" in unverified.json()["response"].lower()
    assert fake_llm.calls == []

    db = SessionLocal()
    try:
        account = (
            db.query(CustomerAccount)
            .filter(CustomerAccount.email == "new.customer@example.com")
            .one()
        )
        relationship_row = (
            db.query(CustomerCompanyRelationship)
            .filter(
                CustomerCompanyRelationship.customer_account_id == account.id,
                CustomerCompanyRelationship.company_id == company_id,
            )
            .one()
        )
        customer_code = relationship_row.customer_code
    finally:
        db.close()
    verified = client.post(
        f"/api/customer/companies/{company_id}/verify-code",
        headers=auth(token),
        json={"customer_code": customer_code},
    )
    assert verified.status_code == 200, verified.text

    answer = support_message(token, company_id, "Did my payment go through?")
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["intent"] == "payment_info"
    assert body["verified"] is True
    text = body["response"]
    assert order_ref in text
    assert "manual/offline payment pending" in text.lower()
    assert "awaiting manual/offline payment" in text.lower()
    assert "no online payments" in text.lower()
    assert "paid" not in text.lower()
    assert "did not need to confirm" in text.lower() or "do not need to confirm" in text.lower()
    assert fake_llm.calls == []
    # The order state itself was never changed by chat claims.
    order = client.get(
        f"/api/customer/orders/{draft['order']['id']}", headers=auth(token)
    ).json()
    assert order["status"] == "pending_payment"
    assert order["payment_status"] == "manual_payment_pending"


class _TimeoutLLM:
    def __init__(self) -> None:
        self.calls: List[tuple] = []

    def chat(self, messages, **kwargs):
        self.calls.append(tuple(messages))
        raise LLMTimeoutError("AI provider timed out.")


def test_support_stream_timeout_reports_error_and_stays_retryable(
    mailbox, fake_llm, monkeypatch
):
    token, webora, _detail = webora_company_and_packages(mailbox)
    company_id = webora["id"]
    failing = _TimeoutLLM()
    monkeypatch.setattr(support_module, "llm_service", failing)

    timed_out = client.post(
        f"/api/customer/companies/{company_id}/support/stream",
        headers=auth(token),
        json={"message": "Tell me about Webora services"},
    )
    assert timed_out.status_code == 200, timed_out.text
    events = [json.loads(line) for line in timed_out.text.splitlines() if line.strip()]
    assert [event["type"] for event in events] == ["meta", "error"]
    assert events[-1]["code"] == "llm_timeout"
    assert "took too long" in events[-1]["detail"].lower()
    assert "ai provider timed out" not in events[-1]["detail"].lower()
    assert len(failing.calls) == 1

    # The failed user turn is retained for the customer's history but not
    # replayed to the model as an answered conversation turn.
    history = client.get(
        f"/api/customer/companies/{company_id}/support/history",
        headers=auth(token),
    ).json()["messages"]
    assert [(item["role"], item["content"]) for item in history] == [
        ("user", "Tell me about Webora services")
    ]

    monkeypatch.setattr(support_module, "llm_service", fake_llm)
    retried = client.post(
        f"/api/customer/companies/{company_id}/support/stream",
        headers=auth(token),
        json={"message": "Tell me about your design services"},
    )
    assert retried.status_code == 200, retried.text
    retry_events = [
        json.loads(line) for line in retried.text.splitlines() if line.strip()
    ]
    assert [event["type"] for event in retry_events] == ["meta", "delta", "done"]
    sent_messages = fake_llm.calls[-1]
    assert [(item.role, item.content) for item in sent_messages] == [
        ("system", sent_messages[0].content),
        ("user", "Tell me about your design services"),
    ]
    assert "Tell me about Webora services" not in sent_messages[0].content


def test_support_provider_unavailable_keeps_prompt_retryable_and_logs_no_secret(
    mailbox, monkeypatch, caplog
):
    from app.llm.errors import LLMUnavailableError

    seed_demo()
    token = register_and_login(mailbox, "alpha@example.com")
    relationship = make_relationship("alpha@example.com", "webora-digital")
    company_id = relationship["company_id"]
    secret_message = "My private setup note 998877"

    class UnavailableLLM:
        def __init__(self) -> None:
            self.calls: List[tuple] = []

        def chat(self, messages, **kwargs):
            self.calls.append(tuple(messages))
            raise LLMUnavailableError("AI provider is unavailable.")

    failing = UnavailableLLM()
    monkeypatch.setattr(support_module, "llm_service", failing)
    with caplog.at_level(logging.INFO):
        response = support_message(token, company_id, secret_message)
    assert response.status_code == 503, response.text
    assert response.json()["detail"]
    assert secret_message not in caplog.text
    # The user's message was persisted before the provider call, but no
    # assistant turn was invented.
    history = client.get(
        f"/api/customer/companies/{company_id}/support/history",
        headers=auth(token),
    ).json()["messages"]
    assert [(item["role"], item["content"]) for item in history] == [
        ("user", secret_message)
    ]


def test_customer_profile_name_update_is_self_scoped_and_keeps_email_read_only(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "profile@example.com", "Profile User")
    other_token = register_and_login(mailbox, "other-profile@example.com", "Other User")

    updated = client.patch(
        "/api/customer/auth/me",
        headers=auth(token),
        json={"full_name": "  Updated   Profile  ", "email": "attacker@example.com"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["full_name"] == "Updated Profile"
    assert body["email"] == "profile@example.com"

    me = client.get("/api/customer/auth/me", headers=auth(token)).json()
    assert me["full_name"] == "Updated Profile"
    assert me["email"] == "profile@example.com"

    # Another signed-in customer is unaffected; customer id/email are never taken from the body.
    other = client.get("/api/customer/auth/me", headers=auth(other_token)).json()
    assert other["full_name"] == "Other User"
    assert other["email"] == "other-profile@example.com"

    short = client.patch(
        "/api/customer/auth/me",
        headers=auth(token),
        json={"full_name": " x "},
    )
    assert short.status_code == 400
    assert client.get("/api/customer/auth/me", headers=auth(token)).json()["full_name"] == "Updated Profile"

    anonymous = client.patch("/api/customer/auth/me", json={"full_name": "No Session"})
    assert anonymous.status_code == 401


def test_greeting_state_is_backend_persisted_for_new_then_returning_customer(mailbox):
    seed_demo()
    created = register("greeting@example.com", "Greeting User")
    assert created.status_code == 201, created.text
    verified = verify("greeting@example.com", latest_code(mailbox))
    assert verified.status_code == 200, verified.text
    token = verified.json()["access_token"]
    client.cookies.clear()

    # First authenticated session: new customer, persisted by the backend.
    first = client.get("/api/customer/auth/me", headers=auth(token))
    assert first.status_code == 200, first.text
    assert first.json()["returning_customer"] is False
    # Repeated reads / session restoration keep the same persisted state.
    assert client.get("/api/customer/auth/me", headers=auth(token)).json()["returning_customer"] is False

    # A later successful sign-in marks the account as returning in the database.
    logged_in = client.post(
        "/api/customer/auth/login",
        json={"email": "greeting@example.com", "password": PASSWORD},
    )
    assert logged_in.status_code == 200, logged_in.text
    second_token = logged_in.json()["access_token"]
    client.cookies.clear()
    second = client.get("/api/customer/auth/me", headers=auth(second_token))
    assert second.status_code == 200, second.text
    assert second.json()["returning_customer"] is True

    db = SessionLocal()
    try:
        account = (
            db.query(CustomerAccount)
            .filter(CustomerAccount.email == "greeting@example.com")
            .one()
        )
        assert account.returning_customer is True
    finally:
        db.close()


def test_profile_theme_preference_is_backend_persisted_and_email_stays_read_only(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "theme-profile@example.com", "Theme User")
    other_token = register_and_login(mailbox, "other-theme@example.com", "Other Theme")

    initial = client.get("/api/customer/auth/me", headers=auth(token))
    assert initial.status_code == 200, initial.text
    assert initial.json()["theme_preference"] == "dark"

    updated = client.patch(
        "/api/customer/auth/me",
        headers=auth(token),
        json={"theme_preference": "light"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["theme_preference"] == "light"
    assert body["full_name"] == "Theme User"
    assert body["email"] == "theme-profile@example.com"
    assert body["returning_customer"] is False
    assert client.get("/api/customer/auth/me", headers=auth(token)).json()["theme_preference"] == "light"

    # Another customer's settings are isolated.
    other = client.get("/api/customer/auth/me", headers=auth(other_token)).json()
    assert other["theme_preference"] == "dark"

    invalid = client.patch(
        "/api/customer/auth/me",
        headers=auth(token),
        json={"theme_preference": "neon"},
    )
    assert invalid.status_code == 422
    no_changes = client.patch(
        "/api/customer/auth/me",
        headers=auth(token),
        json={"email": "attacker@example.com"},
    )
    assert no_changes.status_code == 400
    assert client.get("/api/customer/auth/me", headers=auth(token)).json()["email"] == "theme-profile@example.com"


def test_customer_password_change_requires_current_password_and_revokes_other_sessions(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "password-change@example.com", "Password User")
    other_token = login_customer("password-change@example.com")
    new_password = "BrandNewCustomerPass456!"

    wrong = client.post(
        "/api/customer/auth/change-password",
        headers=auth(token),
        json={"current_password": "WrongCurrentPass123!", "new_password": new_password},
    )
    assert wrong.status_code == 400
    assert wrong.json()["detail"] == "Current password is incorrect."

    same = client.post(
        "/api/customer/auth/change-password",
        headers=auth(token),
        json={"current_password": PASSWORD, "new_password": PASSWORD},
    )
    assert same.status_code == 400
    assert "different" in same.json()["detail"].lower()

    short = client.post(
        "/api/customer/auth/change-password",
        headers=auth(token),
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert short.status_code in (400, 422)

    changed = client.post(
        "/api/customer/auth/change-password",
        headers=auth(token),
        json={"current_password": PASSWORD, "new_password": new_password},
    )
    assert changed.status_code == 200, changed.text
    assert "updated" in changed.json()["message"].lower()

    # Current session stays valid; the other session is revoked.
    assert client.get("/api/customer/auth/me", headers=auth(token)).status_code == 200
    assert client.get("/api/customer/auth/me", headers=auth(other_token)).status_code == 401

    db = SessionLocal()
    try:
        account = (
            db.query(CustomerAccount)
            .filter(CustomerAccount.email == "password-change@example.com")
            .one()
        )
        assert account.hashed_password.startswith("$argon2id$")
        assert new_password not in account.hashed_password
        with pytest.raises(accounts_module.CustomerAccountError):
            accounts_module.login_customer(
                db, email="password-change@example.com", password=PASSWORD
            )
    finally:
        db.close()

    logged_in = client.post(
        "/api/customer/auth/login",
        json={"email": "password-change@example.com", "password": new_password},
    )
    assert logged_in.status_code == 200, logged_in.text
    assert client.get(
        "/api/customer/auth/me", headers=auth(logged_in.json()["access_token"])
    ).status_code == 200
    assert client.post(
        "/api/customer/auth/change-password",
        json={"current_password": new_password, "new_password": "AnotherPass789!"},
    ).status_code == 401


def test_customer_profile_reports_read_only_identity_metadata(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "metadata@example.com", "Metadata User")
    me = client.get("/api/customer/auth/me", headers=auth(token))
    assert me.status_code == 200, me.text
    body = me.json()
    assert body["email"] == "metadata@example.com"
    assert body["email_verified"] is True
    assert body["email_verified_at"]
    assert body["created_at"]
    assert body["is_active"] is True
    assert body["account_status"] == "active"
    assert body["identity"] == "customer"
    assert body["has_avatar"] is False
    assert body["avatar_updated_at"] is None


def test_customer_avatar_upload_replace_remove_is_authenticated_validated_and_isolated(
    mailbox,
):
    seed_demo()
    token = register_and_login(mailbox, "avatar@example.com", "Avatar User")
    other_token = register_and_login(mailbox, "other-avatar@example.com", "Other Avatar")

    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 32
    webp = b"RIFF\x10\x00\x00\x00WEBP" + b"\x00" * 32

    assert client.get("/api/customer/auth/avatar").status_code == 401
    assert client.get("/api/customer/auth/avatar", headers=auth(token)).status_code == 404

    # MIME declaration, magic bytes and size are all enforced by the backend.
    bad_type = client.post(
        "/api/customer/auth/avatar",
        headers=auth(token),
        files={"file": ("avatar.txt", b"hello", "text/plain")},
    )
    assert bad_type.status_code == 400
    mismatched = client.post(
        "/api/customer/auth/avatar",
        headers=auth(token),
        files={"file": ("avatar.png", jpeg, "image/png")},
    )
    assert mismatched.status_code == 400
    oversized = client.post(
        "/api/customer/auth/avatar",
        headers=auth(token),
        files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + b"x" * (1024 * 1024), "image/png")},
    )
    assert oversized.status_code == 413
    assert client.get("/api/customer/auth/me", headers=auth(token)).json()["has_avatar"] is False

    uploaded = client.post(
        "/api/customer/auth/avatar",
        headers=auth(token),
        files={"file": ("avatar.png", png, "image/png")},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["has_avatar"] is True
    assert uploaded.json()["avatar_updated_at"]
    fetched = client.get("/api/customer/auth/avatar", headers=auth(token))
    assert fetched.status_code == 200
    assert fetched.content == png
    assert fetched.headers["content-type"].startswith("image/png")
    assert fetched.headers["cache-control"] == "private, no-store"
    assert fetched.headers["x-content-type-options"] == "nosniff"

    # Another customer cannot read or change this avatar.
    assert client.get("/api/customer/auth/avatar", headers=auth(other_token)).status_code == 404
    assert client.delete("/api/customer/auth/avatar", headers=auth(other_token)).status_code == 200
    assert client.get("/api/customer/auth/avatar", headers=auth(token)).status_code == 200

    # Replace with JPEG, then WebP, then remove.
    replaced = client.post(
        "/api/customer/auth/avatar",
        headers=auth(token),
        files={"file": ("avatar.jpg", jpeg, "image/jpg")},
    )
    assert replaced.status_code == 200, replaced.text
    fetched = client.get("/api/customer/auth/avatar", headers=auth(token))
    assert fetched.content == jpeg
    assert fetched.headers["content-type"].startswith("image/jpeg")

    replaced_webp = client.post(
        "/api/customer/auth/avatar",
        headers=auth(token),
        files={"file": ("avatar.webp", webp, "image/webp")},
    )
    assert replaced_webp.status_code == 200, replaced_webp.text
    assert client.get("/api/customer/auth/avatar", headers=auth(token)).content == webp

    removed = client.delete("/api/customer/auth/avatar", headers=auth(token))
    assert removed.status_code == 200, removed.text
    assert removed.json()["has_avatar"] is False
    assert client.get("/api/customer/auth/avatar", headers=auth(token)).status_code == 404

    # The bytes are persisted on the database account row, not container disk.
    db = SessionLocal()
    try:
        account = (
            db.query(CustomerAccount)
            .filter(CustomerAccount.email == "avatar@example.com")
            .one()
        )
        assert account.avatar_data is None
        assert account.avatar_content_type is None
    finally:
        db.close()


def test_customer_session_management_and_safe_account_activity(mailbox):
    seed_demo()
    token = register_and_login(mailbox, "sessions@example.com", "Session User")
    other_token = login_customer("sessions@example.com")
    other_token_2 = login_customer("sessions@example.com")
    other_customer_token = register_and_login(
        mailbox, "sessions-other@example.com", "Other Session User"
    )

    listed = client.get("/api/customer/auth/sessions", headers=auth(token))
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert len(rows) == 3
    assert sum(1 for row in rows if row["current"]) == 1
    current_row = next(row for row in rows if row["current"])
    other_rows = [row for row in rows if not row["current"]]

    # The current session cannot be revoked through the per-session endpoint.
    current_attempt = client.delete(
        f"/api/customer/auth/sessions/{current_row['id']}", headers=auth(token)
    )
    assert current_attempt.status_code == 400
    assert client.get("/api/customer/auth/me", headers=auth(token)).status_code == 200

    # Another customer cannot revoke someone else's session.
    foreign_attempt = client.delete(
        f"/api/customer/auth/sessions/{other_rows[0]['id']}",
        headers=auth(other_customer_token),
    )
    assert foreign_attempt.status_code == 404
    assert client.get("/api/customer/auth/me", headers=auth(other_token)).status_code == 200

    revoked_one = client.delete(
        f"/api/customer/auth/sessions/{other_rows[0]['id']}", headers=auth(token)
    )
    assert revoked_one.status_code == 200, revoked_one.text
    assert revoked_one.json()["revoked_sessions"] == 1
    # Exactly the session identified by the row was revoked; the other stays.
    statuses = {
        client.get("/api/customer/auth/me", headers=auth(other_token)).status_code,
        client.get("/api/customer/auth/me", headers=auth(other_token_2)).status_code,
    }
    assert statuses == {200, 401}

    revoke_others = client.post(
        "/api/customer/auth/sessions/revoke-others", headers=auth(token)
    )
    assert revoke_others.status_code == 200, revoke_others.text
    assert revoke_others.json()["revoked_sessions"] == 1
    assert client.get("/api/customer/auth/me", headers=auth(other_token)).status_code == 401
    assert client.get("/api/customer/auth/me", headers=auth(other_token_2)).status_code == 401
    assert client.get("/api/customer/auth/me", headers=auth(token)).status_code == 200
    assert len(client.get("/api/customer/auth/sessions", headers=auth(token)).json()) == 1

    none_left = client.post(
        "/api/customer/auth/sessions/revoke-others", headers=auth(token)
    )
    assert none_left.status_code == 200
    assert none_left.json()["revoked_sessions"] == 0
    assert "no other active sessions" in none_left.json()["message"].lower()

    activity = client.get("/api/customer/auth/activity", headers=auth(token))
    assert activity.status_code == 200, activity.text
    events = activity.json()
    kinds = {event["kind"] for event in events}
    assert {"account_created", "email_verified", "signed_in", "signed_out"} <= kinds
    assert any(
        event["kind"] == "signed_in" and event["detail"] == "Current session"
        for event in events
    )
    serialized = json.dumps(events)
    assert "sessions@example.com" in serialized
    assert token not in serialized
    assert other_token not in serialized
    assert "password" not in serialized.lower()

    # Another customer only sees their own activity and sessions.
    other_activity = client.get(
        "/api/customer/auth/activity", headers=auth(other_customer_token)
    ).json()
    assert all("sessions@example.com" not in json.dumps(event) for event in other_activity)
    assert len(client.get("/api/customer/auth/sessions", headers=auth(other_customer_token)).json()) == 1


# ---------------------------------------------------------------------------
# Complete catalogue overviews and honest AI failure handling
# ---------------------------------------------------------------------------


def test_broad_catalogue_question_answers_completely_without_llm(mailbox, fake_llm):
    seed_demo()
    token = register_and_login(mailbox, "catalogue@example.com")
    relationship = make_relationship("catalogue@example.com", "webora-digital")
    company_id = relationship["company_id"]

    response = support_message(
        token,
        company_id,
        "List all services, packages, prices, policies and timelines for Webora Digital",
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "catalogue_overview"
    assert body["model"] == "rules"
    assert fake_llm.calls == []
    text = body["response"]
    # The deterministic overview is bounded and must never silently omit rows.
    assert len(text) <= 7200

    db = SessionLocal()
    try:
        company = db.query(Company).filter(Company.id == company_id).one()
        services = company_services(db, company_id)
        packages = company_packages(db, company_id)
        policies = company_public_policies(db, company_id)
    finally:
        db.close()
    assert company.name == "Webora Digital"
    assert len(services) >= 10 and len(packages) >= 10 and len(policies) >= 5
    for service in services:
        assert service.name in text
        if service.duration:
            assert service.duration in text
    for package in packages:
        assert package.name in text
        if package.is_quote_based:
            assert "custom quotation" in text
        else:
            assert format_price(package.price_cents, package.currency) in text
    for policy in policies:
        assert policy.title in text
    assert "fictional demonstration data" not in text.lower()
    assert "no online payments" in text.lower()

    # Specific questions still use the bounded retrieval + model path.
    specific = support_message(token, company_id, "What is the revision policy?")
    assert specific.status_code == 200, specific.text
    assert specific.json()["intent"] == "general"
    assert len(fake_llm.calls) == 1

    # Roman Urdu broad questions and the streaming endpoint use the same
    # deterministic, complete overview without calling the model.
    fake_llm.calls.clear()
    roman = support_message(
        token, company_id, "Webora ki saari services aur packages ki prices batao"
    )
    assert roman.status_code == 200, roman.text
    assert roman.json()["intent"] == "catalogue_overview"
    assert fake_llm.calls == []

    stream = client.post(
        f"/api/customer/companies/{company_id}/support/stream",
        headers=auth(token),
        json={"message": "Show me the complete catalogue overview"},
    )
    assert stream.status_code == 200, stream.text
    events = [json.loads(line) for line in stream.text.splitlines() if line.strip()]
    assert [event["type"] for event in events] == ["meta", "delta", "done"]
    assert events[0]["intent"] == "catalogue_overview"
    assert events[-1]["intent"] == "catalogue_overview"
    assert events[-1]["model"] == "rules"
    assert "Services and packages" in events[1]["content"]
    assert events[1]["content"] == text
    assert fake_llm.calls == []

    history = client.get(
        f"/api/customer/companies/{company_id}/support/history",
        headers=auth(token),
    ).json()["messages"]
    assert [item["role"] for item in history] == [
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert any("Services and packages" in item["content"] for item in history)


def test_catalogue_overview_is_bounded_with_an_explicit_notice():
    seed_demo()
    db = SessionLocal()
    try:
        company = db.query(Company).filter(Company.slug == "webora-digital").one()
        service = company_services(db, company.id)[0]
        for index in range(400):
            db.add(
                CompanyPackage(
                    company_id=company.id,
                    service_id=service.id,
                    code=f"BOUND-{index}",
                    name=f"Extra Package {index} With A Long Descriptive Name",
                    price_cents=1000 + index,
                    currency="USD",
                    sort_order=1000 + index,
                    is_active=True,
                )
            )
        db.commit()
        text = catalogue_overview_text(db, company)
    finally:
        db.close()
    assert len(text) <= 7200
    assert "Overview shortened to fit the response bound" in text
    assert "Webora Digital - public catalogue overview" in text


def test_support_stream_reports_incomplete_model_stream_without_persisting_partial(
    mailbox, monkeypatch
):
    seed_demo()
    token = register_and_login(mailbox, "incomplete@example.com")
    relationship = make_relationship("incomplete@example.com", "webora-digital")
    company_id = relationship["company_id"]

    class IncompleteStreamLLM:
        def __init__(self) -> None:
            self.calls: List[tuple] = []

        def chat(self, messages, **kwargs):
            raise AssertionError("streaming endpoint must use chat_stream")

        def chat_stream(self, messages, **kwargs):
            self.calls.append(tuple(messages))
            yield "Partial answer"
            raise LLMResponseError("AI provider ended the stream before completion.")

    failing = IncompleteStreamLLM()
    monkeypatch.setattr(support_module, "llm_service", failing)
    response = client.post(
        f"/api/customer/companies/{company_id}/support/stream",
        headers=auth(token),
        json={"message": "Tell me about Webora services"},
    )
    assert response.status_code == 200, response.text
    events = [json.loads(line) for line in response.text.splitlines() if line.strip()]
    assert [event["type"] for event in events] == ["meta", "delta", "error"]
    assert events[1]["content"] == "Partial answer"
    assert events[-1]["code"] == "llm_incomplete"
    assert "complete answer" in events[-1]["detail"].lower()
    assert "AI provider" not in events[-1]["detail"]
    assert len(failing.calls) == 1

    # Partial model output is never persisted as a completed assistant turn.
    history = client.get(
        f"/api/customer/companies/{company_id}/support/history",
        headers=auth(token),
    ).json()["messages"]
    assert [(item["role"], item["content"]) for item in history] == [
        ("user", "Tell me about Webora services")
    ]


def test_discovery_falls_back_to_persisted_catalogue_when_model_unavailable(
    mailbox, monkeypatch
):
    seed_demo()
    token = register_and_login(mailbox, "fallback@example.com")

    class FailingLLM:
        def __init__(self) -> None:
            self.calls: List[tuple] = []

        def chat(self, messages, **kwargs):
            self.calls.append(tuple(messages))
            raise LLMUnavailableError("AI provider is unavailable.")

    failing = FailingLLM()
    monkeypatch.setattr(discovery_assistant_module, "llm_service", failing)
    response = client.post(
        "/api/customer/discovery",
        headers=auth(token),
        json={"message": "I need an affordable website for my shop"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(failing.calls) == 1
    assert body["model"] == "rules"
    assert body["recommendations"][0]["company_name"] == "Webora Digital"
    answer = body["answer"]
    assert "temporarily unavailable" in answer.lower()
    assert "Webora Digital" in answer
    assert "Business Website" in answer
    assert "USD 299.00" in answer
    assert "fictional demonstration data" not in answer.lower()

    # No matching company still returns an honest grounded fallback answer.
    empty = client.post(
        "/api/customer/discovery",
        headers=auth(token),
        json={"message": "zzzzqqq"},
    )
    assert empty.status_code == 200, empty.text
    empty_body = empty.json()
    assert empty_body["model"] == "rules"
    assert empty_body["recommendations"] == []
    assert "temporarily unavailable" in empty_body["answer"].lower()
    assert "could not find" in empty_body["answer"].lower()
