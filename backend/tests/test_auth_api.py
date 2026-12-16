import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app import auth_routes
from app.config import settings
from app.database import engine, SessionLocal, Base
from app.main import app
from app.models import Company, CompanyMembership, User
from app.security import hash_password
from db_utils import drop_test_database, reset_test_database

client = TestClient(app)

# Browsers send Origin on POST requests. Refresh is cookie-authenticated and
# requires an allowed Origin.
ALLOWED_ORIGIN = "http://localhost:5173"


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield
    drop_test_database(engine, Base)


def make_user(db, email="user@example.com", is_active=True) -> User:
    u = User(
        email=email,
        hashed_password=hash_password("Password123!"),
        is_active=is_active,
    )
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


def make_company(db, slug="comp-a") -> Company:
    c = Company(name=slug, slug=slug, status="active")
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


def make_membership(db, user: User, company: Company, status="active") -> CompanyMembership:
    m = CompanyMembership(
        user_id=user.id,
        company_id=company.id,
        role="owner",
        status=status,
    )
    db.add(m)
    db.commit()
    db.refresh(m)
    return m


def extract_refresh_token(response) -> str:
    sc = response.headers.get("set-cookie")
    for part in sc.split(";"):
        if part.strip().startswith("refresh_token="):
            return part.strip().split("=", 1)[1]
    raise AssertionError("refresh_token cookie not set")


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

def test_login_success_sets_cookie_and_access_token():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
        user_id = user.id
        company_id = company.id
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    assert r.status_code == 200
    data = r.json()
    assert "access_token" in data
    assert "refresh_token" not in data
    assert data["company_id"] == company_id

    sc = r.headers.get("set-cookie", "")
    assert "refresh_token=" in sc
    assert "HttpOnly" in sc
    assert "Path=/" in sc
    assert "SameSite=Lax" in sc

    # Access token carries the company context cid
    from jose import jwt as jose_jwt

    claims = jose_jwt.decode(
        data["access_token"],
        settings.jwt_secret,
        algorithms=["HS256"],
        audience=settings.jwt_audience,
        issuer=settings.jwt_issuer,
    )
    assert claims["sub"] == str(user_id)
    assert claims["type"] == "access"
    assert claims["cid"] == company_id


def test_login_incorrect_password_generic_error():
    db = SessionLocal()
    try:
        make_user(db)
    finally:
        db.close()
    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "wrong"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid email or password."


def test_login_unknown_email_generic_error():
    r = client.post("/api/auth/login", json={"email": "ghost@example.com", "password": "whatever"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid email or password."


def test_login_inactive_user_rejected():
    db = SessionLocal()
    try:
        make_user(db, is_active=False)
    finally:
        db.close()
    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    assert r.status_code == 401


def test_login_user_without_active_membership_rejected():
    db = SessionLocal()
    try:
        make_user(db)
    finally:
        db.close()
    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# Refresh
# ---------------------------------------------------------------------------

def test_refresh_success_rotates_tokens():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    raw1 = extract_refresh_token(r)

    r2 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw1}", "Origin": ALLOWED_ORIGIN})
    assert r2.status_code == 200
    data = r2.json()
    assert "access_token" in data
    assert "refresh_token" not in data
    raw2 = extract_refresh_token(r2)
    assert raw2 != raw1

    # Old refresh token must be rejected (replay)
    r3 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw1}", "Origin": ALLOWED_ORIGIN})
    assert r3.status_code == 401


def test_refresh_replay_revokes_family():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    raw1 = extract_refresh_token(r)
    r2 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw1}", "Origin": ALLOWED_ORIGIN})
    raw2 = extract_refresh_token(r2)

    # Replay of old token
    r3 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw1}", "Origin": ALLOWED_ORIGIN})
    assert r3.status_code == 401
    # Family revoked: the newest token is also unusable
    r4 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw2}", "Origin": ALLOWED_ORIGIN})
    assert r4.status_code == 401


def test_refresh_rejects_suspended_membership():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
        user_id = user.id
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    raw1 = extract_refresh_token(r)

    db = SessionLocal()
    try:
        db.query(CompanyMembership).filter(CompanyMembership.user_id == user_id).update(
            {"status": "suspended"}
        )
        db.commit()
    finally:
        db.close()

    r2 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw1}", "Origin": ALLOWED_ORIGIN})
    assert r2.status_code == 403


def test_refresh_rejects_inactive_company():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
        company_id = company.id
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    raw1 = extract_refresh_token(r)

    db = SessionLocal()
    try:
        db.query(Company).filter(Company.id == company_id).update({"status": "suspended"})
        db.commit()
    finally:
        db.close()

    r2 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw1}", "Origin": ALLOWED_ORIGIN})
    assert r2.status_code == 403


def test_refresh_csrf_origin_rejected():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    raw1 = extract_refresh_token(r)
    r2 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw1}", "Origin": "http://evil.com"})
    assert r2.status_code == 403


# ---------------------------------------------------------------------------
# Logout
# ---------------------------------------------------------------------------

def test_logout_revokes_tokens_and_is_idempotent():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    access_token = r.json()["access_token"]
    raw1 = extract_refresh_token(r)

    r2 = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {access_token}"})
    assert r2.status_code == 200

    # Logout must clear the refresh token cookie
    sc = r2.headers.get("set-cookie", "")
    assert "refresh_token=" in sc
    assert "Max-Age=0" in sc

    # Access token revoked: /me must reject it
    r3 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert r3.status_code == 401

    # Refresh token family revoked: refresh with old cookie must fail
    r4 = client.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={raw1}", "Origin": ALLOWED_ORIGIN})
    assert r4.status_code == 401

    # Logout is idempotent
    r5 = client.post("/api/auth/logout", headers={"Authorization": f"Bearer {access_token}"})
    assert r5.status_code == 200


# ---------------------------------------------------------------------------
# /me
# ---------------------------------------------------------------------------

def test_me_without_token_rejected():
    r = client.get("/api/auth/me")
    assert r.status_code == 401


def test_me_invalid_token_rejected():
    r = client.get("/api/auth/me", headers={"Authorization": "Bearer not-a-token"})
    assert r.status_code == 401


def test_me_valid_token_returns_profile():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
        company_id = company.id
        company_name = company.name
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    access_token = r.json()["access_token"]
    r2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    assert r2.status_code == 200
    data = r2.json()
    assert data["email"] == "user@example.com"
    assert data["company_id"] == company_id
    assert data["company_name"] == company_name
    assert data["role"] == "owner"
    assert len(data["memberships"]) == 1


# ---------------------------------------------------------------------------
# Company switch
# ---------------------------------------------------------------------------

def test_switch_company_revokes_superseded_session_context():
    db = SessionLocal()
    try:
        user = make_user(db)
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user, company_a)
        make_membership(db, user, company_b)
        company_a_id = company_a.id
        company_b_id = company_b.id
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    old_access = r.json()["access_token"]

    # Switch to company B
    r2 = client.post("/api/auth/switch-company", json={"company_id": company_b_id},
                      headers={"Authorization": f"Bearer {old_access}"})
    assert r2.status_code == 200
    new_access = r2.json()["access_token"]
    assert r2.json()["company_id"] == company_b_id

    # New token context is company B
    r3 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {new_access}"})
    assert r3.status_code == 200
    assert r3.json()["company_id"] == company_b_id

    # The superseded company-A access token can no longer authenticate under
    # this session (one active company context per session).
    r4 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {old_access}"})
    assert r4.status_code == 401
    assert r4.json()["detail"] == "Invalid access token."


def test_switch_company_to_other_users_company_rejected():
    db = SessionLocal()
    try:
        user1 = make_user(db, email="user1@example.com")
        user2 = make_user(db, email="user2@example.com")
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user1, company_a)
        make_membership(db, user2, company_b)
        company_b_id = company_b.id
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user1@example.com", "password": "Password123!"})
    access_token = r.json()["access_token"]
    r2 = client.post("/api/auth/switch-company", json={"company_id": company_b_id},
                      headers={"Authorization": f"Bearer {access_token}"})
    assert r2.status_code == 403


def test_switch_company_to_suspended_membership_rejected():
    db = SessionLocal()
    try:
        user = make_user(db)
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user, company_a)
        make_membership(db, user, company_b, status="suspended")
        company_b_id = company_b.id
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    access_token = r.json()["access_token"]
    r2 = client.post("/api/auth/switch-company", json={"company_id": company_b_id},
                      headers={"Authorization": f"Bearer {access_token}"})
    assert r2.status_code == 403


def test_switch_company_to_pending_membership_rejected():
    db = SessionLocal()
    try:
        user = make_user(db)
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user, company_a)
        make_membership(db, user, company_b, status="pending_invite")
        company_b_id = company_b.id
    finally:
        db.close()

    r = client.post("/api/auth/login", json={"email": "user@example.com", "password": "Password123!"})
    access_token = r.json()["access_token"]
    r2 = client.post("/api/auth/switch-company", json={"company_id": company_b_id},
                      headers={"Authorization": f"Bearer {access_token}"})
    assert r2.status_code == 403


def test_forged_cid_context_rejected():
    db = SessionLocal()
    try:
        user1 = make_user(db, email="user1@example.com")
        user1_id = user1.id
        company_b = make_company(db, "comp-b")
        company_b_id = company_b.id
        # user1 has no membership in company_b
    finally:
        db.close()

    from app import jwt_utils
    from app.refresh_tokens import create_token_family, register_access_token

    # Build a structurally valid session/token for a company the user is not
    # a member of. The revoked-registry check passes, but membership must fail.
    db = SessionLocal()
    try:
        family = create_token_family(db, user1_id, company_id=company_b_id)
        token = jwt_utils.create_access_token(
            subject=user1_id,
            extra_claims={"cid": company_b_id, "sid": family.sid},
        )
        register_access_token(db, token, user_id=user1_id, session_id=family.sid)
    finally:
        db.close()

    r = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

def test_login_rate_limit():
    for _ in range(5):
        r = client.post("/api/auth/login", json={"email": "x@example.com", "password": "y"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"email": "x@example.com", "password": "y"})
    assert r.status_code == 429
