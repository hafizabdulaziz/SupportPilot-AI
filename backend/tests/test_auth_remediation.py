"""Regression coverage for the Step 5.5 authentication remediation.

Covers session/company binding, transactional refresh, fail-closed revocation,
cookie/CSRF policy, rate limiting, dependency/claim hardening and security
logging. Endpoint tests exercise the real FastAPI wiring (not only services).
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from jose import jwt as jose_jwt

from app import auth_routes, jwt_utils, refresh_tokens as rt
from app import security as security_module
from app.auth_migrations import apply_auth_session_schema
from app.config import settings, validate_startup_configuration
from app.database import engine, SessionLocal, Base
from app.main import app
from app.models import (
    AccessTokenRecord,
    Company,
    CompanyMembership,
    RefreshToken,
    RefreshTokenFamily,
    User,
)
from app.security import hash_password
from db_utils import reset_test_database

client = TestClient(app)
ORIGIN = "http://localhost:5173"
PASSWORD = "Password123!"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")
    monkeypatch.setattr(settings, "login_account_rate_limit_per_minute", 50)
    reset_test_database(engine, Base)
    auth_routes.auth_limiter.reset()
    auth_routes.reset_login_throttle()
    yield


def make_user(db, email="user@example.com", is_active=True):
    user = User(email=email, hashed_password=hash_password(PASSWORD), is_active=is_active)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def make_company(db, slug):
    company = Company(name=slug, slug=slug, status="active")
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


def make_membership(db, user, company, status="active"):
    membership = CompanyMembership(
        user_id=user.id, company_id=company.id, role="owner", status=status
    )
    db.add(membership)
    db.commit()
    db.refresh(membership)
    return membership


def refresh_cookie(response) -> str:
    for part in response.headers.get("set-cookie", "").split(";"):
        part = part.strip()
        if part.startswith("refresh_token="):
            return part.split("=", 1)[1]
    raise AssertionError("refresh_token cookie not set")


def login(email="user@example.com"):
    return client.post("/api/auth/login", json={"email": email, "password": PASSWORD})


def do_refresh(raw, origin=ORIGIN):
    headers = {"Cookie": f"refresh_token={raw}"}
    if origin is not None:
        headers["Origin"] = origin
    return client.post("/api/auth/refresh", headers=headers)


def me(access_token):
    return client.get("/api/auth/me", headers={"Authorization": f"Bearer {access_token}"})


# ---------------------------------------------------------------------------
# Company context survives refresh; deterministic default selection
# ---------------------------------------------------------------------------

def test_refresh_after_switch_keeps_company_b():
    db = SessionLocal()
    try:
        user = make_user(db)
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user, company_a)
        make_membership(db, user, company_b)
        company_a_id, company_b_id = company_a.id, company_b.id
    finally:
        db.close()

    r = login()
    assert r.status_code == 200
    assert r.json()["company_id"] == company_a_id
    access = r.json()["access_token"]
    raw = refresh_cookie(r)

    r2 = client.post(
        "/api/auth/switch-company",
        json={"company_id": company_b_id},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert r2.status_code == 200
    assert r2.json()["company_id"] == company_b_id

    r3 = do_refresh(raw)
    assert r3.status_code == 200
    assert r3.json()["company_id"] == company_b_id

    r4 = me(r3.json()["access_token"])
    assert r4.status_code == 200
    assert r4.json()["company_id"] == company_b_id


def test_default_company_selection_is_deterministic_not_insertion_order():
    db = SessionLocal()
    try:
        user = make_user(db)
        # Company B is inserted first (lower membership id).
        company_b = make_company(db, "comp-b")
        company_a = make_company(db, "comp-a")
        make_membership(db, user, company_b)
        make_membership(db, user, company_a)
        company_a_id, company_b_id = company_a.id, company_b.id
    finally:
        db.close()

    r = login()
    assert r.json()["company_id"] == company_b_id
    raw = refresh_cookie(r)

    r2 = client.post(
        "/api/auth/switch-company",
        json={"company_id": company_a_id},
        headers={"Authorization": f"Bearer {r.json()['access_token']}"},
    )
    assert r2.status_code == 200

    r3 = do_refresh(raw)
    assert r3.status_code == 200
    assert r3.json()["company_id"] == company_a_id


def test_switch_revokes_superseded_token_registry_row():
    db = SessionLocal()
    try:
        user = make_user(db)
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user, company_a)
        make_membership(db, user, company_b)
        company_b_id = company_b.id
    finally:
        db.close()

    r = login()
    old_access = r.json()["access_token"]
    old_jti = jwt_utils.verify_token_signature(old_access)["jti"]

    r2 = client.post(
        "/api/auth/switch-company",
        json={"company_id": company_b_id},
        headers={"Authorization": f"Bearer {old_access}"},
    )
    assert r2.status_code == 200
    assert me(old_access).status_code == 401

    db = SessionLocal()
    try:
        record = db.query(AccessTokenRecord).filter(AccessTokenRecord.token_id == old_jti).first()
        assert record is not None and record.revoked is True
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Refresh context rejection is fail-closed and leaves no orphaned token
# ---------------------------------------------------------------------------

def test_suspended_membership_after_login_rejects_me_and_refresh_without_orphan():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
        user_id = user.id
    finally:
        db.close()

    r = login()
    access = r.json()["access_token"]
    raw = refresh_cookie(r)

    db = SessionLocal()
    try:
        db.query(CompanyMembership).filter(CompanyMembership.user_id == user_id).update(
            {"status": "suspended"}
        )
        db.commit()
    finally:
        db.close()

    assert me(access).status_code == 403
    r2 = do_refresh(raw)
    assert r2.status_code == 403

    db = SessionLocal()
    try:
        row = rt.get_refresh_token_by_raw(db, raw)
        family = db.query(RefreshTokenFamily).filter(
            RefreshTokenFamily.id == row.family_id
        ).first()
        # No replacement token was created, and the session is revoked.
        tokens = db.query(RefreshToken).filter(RefreshToken.family_id == row.family_id).all()
        assert len(tokens) == 1
        assert tokens[0].revoked is True
        assert family.revoked_at is not None
    finally:
        db.close()


def test_inactive_company_after_login_rejects_refresh():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
        company_id = company.id
    finally:
        db.close()

    r = login()
    raw = refresh_cookie(r)

    db = SessionLocal()
    try:
        db.query(Company).filter(Company.id == company_id).update({"status": "suspended"})
        db.commit()
    finally:
        db.close()

    assert do_refresh(raw).status_code == 403


def test_refresh_rotation_failure_rolls_back_and_token_stays_usable(monkeypatch):
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    r = login()
    raw = refresh_cookie(r)

    with monkeypatch.context() as m:
        def boom():
            raise RuntimeError("injected rotation failure")

        m.setattr(rt, "generate_refresh_token", boom)
        r2 = do_refresh(raw)
        assert r2.status_code == 503

    # The failed refresh must not have revoked the presented token.
    db = SessionLocal()
    try:
        row = rt.get_refresh_token_by_raw(db, raw)
        assert row is not None and row.revoked is False
    finally:
        db.close()

    r3 = do_refresh(raw)
    assert r3.status_code == 200


def test_legacy_session_without_company_fails_closed():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
        # Legacy-style session with no persisted company context.
        raw = rt.issue_refresh_token(db, user.id, company_id=None)
    finally:
        db.close()

    r = do_refresh(raw)
    assert r.status_code == 401

    db = SessionLocal()
    try:
        row = rt.get_refresh_token_by_raw(db, raw)
        family = db.query(RefreshTokenFamily).filter(
            RefreshTokenFamily.id == row.family_id
        ).first()
        assert family.revoked_at is not None
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Fail-closed access-token revocation
# ---------------------------------------------------------------------------

def test_unregistered_access_token_rejected():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
        family = rt.create_token_family(db, user.id, company_id=company.id)
        token = jwt_utils.create_access_token(
            subject=user.id, extra_claims={"cid": company.id, "sid": family.sid}
        )
        # Deliberately do not register the token.
    finally:
        db.close()

    r = me(token)
    assert r.status_code == 401


def test_registry_database_failure_fails_closed():
    token = jwt_utils.create_access_token(subject=1)

    class BrokenSession:
        def query(self, *args, **kwargs):
            raise RuntimeError("database unavailable")

    with pytest.raises(jwt_utils.InvalidTokenError):
        jwt_utils.verify_access_token(token, db=BrokenSession())


def test_revoked_access_token_rejected():
    db = SessionLocal()
    try:
        user = make_user(db)
        token = jwt_utils.create_access_token(subject=user.id)
        rt.register_access_token(db, token, user_id=user.id)
        rt.revoke_access_token(db, token)
        with pytest.raises(jwt_utils.InvalidTokenError):
            jwt_utils.verify_access_token(token, db=db)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Cookie policy
# ---------------------------------------------------------------------------

def test_cookie_flags_and_clearing_are_consistent():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    r = login()
    sc = r.headers.get("set-cookie", "")
    assert "HttpOnly" in sc
    assert "SameSite=Lax" in sc
    assert "Path=/" in sc
    assert "Max-Age=604800" in sc
    assert "Secure" not in sc  # development default

    r2 = client.post(
        "/api/auth/logout", headers={"Authorization": f"Bearer {r.json()['access_token']}"}
    )
    clear = r2.headers.get("set-cookie", "")
    assert "Max-Age=0" in clear
    assert "HttpOnly" in clear
    assert "SameSite=Lax" in clear
    assert "Path=/" in clear


# ---------------------------------------------------------------------------
# CSRF / Origin policy
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "origin,expected",
    [
        (ORIGIN, 200),
        ("http://evil.example", 403),
        (None, 403),
        ("null", 403),
        ("not a url", 403),
    ],
)
def test_refresh_origin_policy(origin, expected):
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    r = login()
    raw = refresh_cookie(r)
    assert do_refresh(raw, origin=origin).status_code == expected


def test_login_rejects_disallowed_origin():
    r = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": PASSWORD},
        headers={"Origin": "http://evil.example"},
    )
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

def test_refresh_endpoint_is_rate_limited():
    for _ in range(5):
        r = do_refresh("unknown-token")
        assert r.status_code == 401
    r = do_refresh("unknown-token")
    assert r.status_code == 429


def test_account_aware_login_throttle(monkeypatch):
    monkeypatch.setattr(settings, "login_account_rate_limit_per_minute", 2)
    auth_routes.reset_login_throttle()
    assert login().status_code == 401
    assert login().status_code == 401
    assert login().status_code == 429


def test_auth_endpoints_share_one_limiter():
    assert auth_routes.auth_limiter is app.state.limiter


# ---------------------------------------------------------------------------
# JWT hardening (claims, algorithms, issuer/audience, weak secret)
# ---------------------------------------------------------------------------

def _base_claims(**overrides):
    now = datetime.now(timezone.utc)
    claims = {
        "sub": "1",
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "jti": "test-jti",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    claims.update(overrides)
    return claims


def test_missing_required_claim_rejected():
    claims = _base_claims()
    claims.pop("jti")
    token = jose_jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
    with pytest.raises(jwt_utils.InvalidTokenError):
        jwt_utils.verify_token_signature(token)


def test_future_iat_rejected():
    token = jose_jwt.encode(
        _base_claims(iat=datetime.now(timezone.utc) + timedelta(hours=1)),
        settings.jwt_secret,
        algorithm="HS256",
    )
    with pytest.raises(jwt_utils.InvalidTokenError):
        jwt_utils.verify_token_signature(token)


def test_alg_none_rejected():
    import base64

    valid = jose_jwt.encode(_base_claims(), settings.jwt_secret, algorithm="HS256")
    _, payload, _ = valid.split(".")
    none_header = (
        base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    )
    token = f"{none_header}.{payload}."
    with pytest.raises(jwt_utils.InvalidTokenError):
        jwt_utils.verify_token_signature(token)


def test_wrong_algorithm_rejected():
    token = jose_jwt.encode(_base_claims(), settings.jwt_secret, algorithm="HS384")
    with pytest.raises(jwt_utils.InvalidTokenError):
        jwt_utils.verify_token_signature(token)


def test_missing_issuer_rejected():
    claims = _base_claims()
    claims.pop("iss")
    token = jose_jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
    with pytest.raises(jwt_utils.InvalidTokenError):
        jwt_utils.verify_token_signature(token)


def test_missing_audience_rejected():
    claims = _base_claims()
    claims.pop("aud")
    token = jose_jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
    with pytest.raises(jwt_utils.InvalidTokenError):
        jwt_utils.verify_token_signature(token)


def test_missing_or_weak_secret_fails_closed():
    original = settings.jwt_secret
    try:
        settings.jwt_secret = ""
        with pytest.raises(jwt_utils.JWTConfigurationError):
            jwt_utils.get_jwt_secret()
        settings.jwt_secret = "short"
        with pytest.raises(jwt_utils.JWTConfigurationError):
            jwt_utils.get_jwt_secret()
        settings.jwt_secret = "x" * settings.jwt_secret_min_length
        assert jwt_utils.get_jwt_secret() == "x" * settings.jwt_secret_min_length
    finally:
        settings.jwt_secret = original


def test_auth_endpoint_returns_503_when_signing_secret_missing(monkeypatch):
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    r = login()
    token = r.json()["access_token"]

    with monkeypatch.context() as m:
        m.setattr(settings, "jwt_secret", "")
        assert login().status_code == 503
        assert me(token).status_code == 503


def test_refresh_token_type_is_validated():
    db = SessionLocal()
    try:
        user = make_user(db)
        raw = rt.issue_refresh_token(db, user.id)
        db.query(RefreshToken).filter(RefreshToken.token_hash == rt.hash_token(raw)).update(
            {"token_type": "access"}
        )
        db.commit()
        with pytest.raises(rt.InvalidRefreshTokenError):
            rt.rotate_refresh_token(db, raw)
    finally:
        db.close()


def test_expired_access_token_records_are_cleaned_up():
    db = SessionLocal()
    try:
        user = make_user(db)
        db.add(
            AccessTokenRecord(
                token_id="expired-jti",
                user_id=user.id,
                revoked=False,
                expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            )
        )
        db.commit()
        assert rt.delete_expired_access_tokens(db) >= 1
        assert db.get(AccessTokenRecord, "expired-jti") is None
    finally:
        db.close()


def test_password_length_is_bounded():
    r = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": "x" * 1025},
    )
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# Atomic logout, timing equalization, security logging
# ---------------------------------------------------------------------------

def test_logout_rolls_back_atomically_on_failure(monkeypatch):
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    r = login()
    access = r.json()["access_token"]
    raw = refresh_cookie(r)

    with monkeypatch.context() as m:
        m.setattr(
            auth_routes,
            "revoke_access_tokens_for_user",
            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("injected failure")),
        )
        assert client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {access}"}
        ).status_code == 503

    # Rolled back: refresh token not revoked and access token still works.
    db = SessionLocal()
    try:
        row = rt.get_refresh_token_by_raw(db, raw)
        assert row.revoked is False
    finally:
        db.close()
    assert me(access).status_code == 200

    # Retry succeeds and revokes everything.
    assert client.post(
        "/api/auth/logout", headers={"Authorization": f"Bearer {access}"}
    ).status_code == 200
    assert me(access).status_code == 401


def test_unknown_email_uses_dummy_argon2_verification(monkeypatch):
    calls = []
    original = security_module.verify_password

    def recording_verify(password, hashed):
        calls.append(hashed)
        return original(password, hashed)

    monkeypatch.setattr(auth_routes, "verify_password", recording_verify)
    r = client.post(
        "/api/auth/login", json={"email": "ghost@example.com", "password": "whatever"}
    )
    assert r.status_code == 401
    assert calls == [auth_routes._DUMMY_PASSWORD_HASH]


def test_security_logs_never_contain_secrets(caplog):
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    caplog.set_level(logging.DEBUG, logger="app")
    r = login()
    access = r.json()["access_token"]
    raw = refresh_cookie(r)

    # Trigger replay logging as well.
    r2 = do_refresh(raw)
    raw2 = refresh_cookie(r2)
    do_refresh(raw)

    logged = caplog.text
    assert "auth.login.succeeded" in logged
    assert "auth.refresh.replay_detected" in logged
    assert PASSWORD not in logged
    assert access not in logged
    assert raw not in logged
    assert raw2 not in logged


# ---------------------------------------------------------------------------
# Additional hardening coverage (session, errors, migration, dependencies)
# ---------------------------------------------------------------------------

def test_verify_access_token_requires_database_context():
    token = jwt_utils.create_access_token(subject=1)
    with pytest.raises(jwt_utils.InvalidTokenError):
        jwt_utils.verify_access_token(token, db=None)


def test_verify_token_signature_rejects_empty_secret():
    token = jwt_utils.create_access_token(subject=1)
    for bad_secret in ("", "   "):
        with pytest.raises(jwt_utils.JWTConfigurationError):
            jwt_utils.verify_token_signature(token, secret=bad_secret)


def test_malformed_sub_claim_rejected_without_500():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
        family = rt.create_token_family(db, user.id, company_id=company.id)
        token = jwt_utils.create_access_token(
            subject="not-a-number",
            extra_claims={"cid": company.id, "sid": family.sid},
        )
        rt.register_access_token(db, token, user_id=user.id, session_id=family.sid)
    finally:
        db.close()

    r = me(token)
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid access token context."


def test_malformed_cid_claim_rejected_without_500():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
        family = rt.create_token_family(db, user.id, company_id=company.id)
        token = jwt_utils.create_access_token(
            subject=user.id,
            extra_claims={"cid": "not-a-number", "sid": family.sid},
        )
        rt.register_access_token(db, token, user_id=user.id, session_id=family.sid)
    finally:
        db.close()

    r = me(token)
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid access token context."


def test_session_identifier_mismatch_and_revocation_fail_closed():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
        family = rt.create_token_family(db, user.id, company_id=company.id)

        mismatched = jwt_utils.create_access_token(
            subject=user.id,
            extra_claims={"cid": company.id, "sid": "wrong-session-id"},
        )
        rt.register_access_token(
            db, mismatched, user_id=user.id, session_id="wrong-session-id"
        )

        valid_sid = family.sid
        revoked_family_token = jwt_utils.create_access_token(
            subject=user.id,
            extra_claims={"cid": company.id, "sid": valid_sid},
        )
        rt.register_access_token(
            db, revoked_family_token, user_id=user.id, session_id=valid_sid
        )
    finally:
        db.close()

    assert me(mismatched).status_code == 401

    db = SessionLocal()
    try:
        db.query(RefreshTokenFamily).filter(RefreshTokenFamily.sid == valid_sid).update(
            {"revoked_at": datetime.now(timezone.utc).replace(tzinfo=None)}
        )
        db.commit()
    finally:
        db.close()

    assert me(revoked_family_token).status_code == 401


def test_refresh_commit_failure_rolls_back_without_orphan(monkeypatch):
    from sqlalchemy.orm import Session as OrmSession

    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    r = login()
    raw = refresh_cookie(r)

    def failing_commit(self):
        raise RuntimeError("injected commit failure")

    with monkeypatch.context() as m:
        m.setattr(OrmSession, "commit", failing_commit)
        r2 = do_refresh(raw)
        assert r2.status_code == 503

    db = SessionLocal()
    try:
        row = rt.get_refresh_token_by_raw(db, raw)
        tokens = (
            db.query(RefreshToken)
            .filter(RefreshToken.family_id == row.family_id)
            .all()
        )
        # Rotation was rolled back: no replacement token, old token still usable.
        assert len(tokens) == 1
        assert tokens[0].revoked is False
    finally:
        db.close()

    assert do_refresh(raw).status_code == 200


def test_inactive_user_after_login_rejects_me_and_refresh():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
        user_id = user.id
    finally:
        db.close()

    r = login()
    access = r.json()["access_token"]
    raw = refresh_cookie(r)

    db = SessionLocal()
    try:
        db.query(User).filter(User.id == user_id).update({"is_active": False})
        db.commit()
    finally:
        db.close()

    assert me(access).status_code == 403
    assert do_refresh(raw).status_code == 403


def test_production_cookie_policy_and_clearing_match(monkeypatch):
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "cookie_secure", True)
    monkeypatch.setattr(settings, "cookie_same_site", "Lax")

    r = login()
    sc = r.headers.get("set-cookie", "")
    assert sc.startswith("__Host-refresh_token=")
    assert "HttpOnly" in sc
    assert "Secure" in sc
    assert "SameSite=Lax" in sc
    assert "Path=/" in sc
    assert "Domain=" not in sc
    assert "Max-Age=604800" in sc

    r2 = client.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {r.json()['access_token']}"},
    )
    clear = r2.headers.get("set-cookie", "")
    assert clear.startswith("__Host-refresh_token=")
    assert "Max-Age=0" in clear
    assert "HttpOnly" in clear
    assert "Secure" in clear
    assert "SameSite=Lax" in clear
    assert "Path=/" in clear
    assert "Domain=" not in clear


def test_production_configuration_refuses_insecure_cookie(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "cookie_secure", False)
    problems = settings.security_configuration_problems()
    assert any("COOKIE_SECURE" in problem for problem in problems)
    with pytest.raises(RuntimeError):
        validate_startup_configuration()


def test_cookie_samesite_none_requires_secure(monkeypatch):
    monkeypatch.setattr(settings, "cookie_same_site", "None")
    monkeypatch.setattr(settings, "cookie_secure", False)
    problems = settings.security_configuration_problems()
    assert any("COOKIE_SAME_SITE=None" in problem for problem in problems)


def test_security_configuration_flags_empty_identity_claims(monkeypatch):
    monkeypatch.setattr(settings, "jwt_issuer", "  ")
    monkeypatch.setattr(settings, "jwt_audience", "")
    monkeypatch.setattr(settings, "refresh_token_cookie_name", "")
    problems = settings.security_configuration_problems()
    assert any("JWT_ISSUER" in problem for problem in problems)
    assert any("JWT_AUDIENCE" in problem for problem in problems)
    assert any("REFRESH_TOKEN_COOKIE_NAME" in problem for problem in problems)


def test_production_rejects_wildcard_cors_origin(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "cookie_secure", True)
    monkeypatch.setattr(settings, "cors_origins", "*")
    problems = settings.security_configuration_problems()
    assert any("CORS_ORIGINS" in problem for problem in problems)


@pytest.mark.parametrize("origin", ["null", "not a url", "http://evil.example"])
def test_login_rejects_bad_origin_when_present(origin):
    r = client.post(
        "/api/auth/login",
        json={"email": "user@example.com", "password": PASSWORD},
        headers={"Origin": origin},
    )
    assert r.status_code == 403


def test_logout_rejects_disallowed_origin_before_revocation():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    r = login()
    access = r.json()["access_token"]

    r2 = client.post(
        "/api/auth/logout",
        headers={"Authorization": f"Bearer {access}", "Origin": "http://evil.example"},
    )
    assert r2.status_code == 403
    # The rejected request must not revoke the still-valid session.
    assert me(access).status_code == 200


def test_switch_company_rejects_disallowed_origin():
    db = SessionLocal()
    try:
        user = make_user(db)
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user, company_a)
        make_membership(db, user, company_b)
        company_a_id, company_b_id = company_a.id, company_b.id
    finally:
        db.close()

    r = login()
    access = r.json()["access_token"]
    assert r.json()["company_id"] == company_a_id

    r2 = client.post(
        "/api/auth/switch-company",
        json={"company_id": company_b_id},
        headers={"Authorization": f"Bearer {access}", "Origin": "http://evil.example"},
    )
    assert r2.status_code == 403

    profile = me(access)
    assert profile.status_code == 200
    assert profile.json()["company_id"] == company_a_id


def test_401_responses_include_www_authenticate_header():
    r = me("not-a-valid-token")
    assert r.status_code == 401
    assert r.headers.get("www-authenticate") == "Bearer"


def test_logout_endpoint_is_rate_limited():
    for _ in range(5):
        r = client.post(
            "/api/auth/logout",
            headers={"Authorization": "Bearer not-a-jwt"},
        )
        assert r.status_code == 401
    r = client.post(
        "/api/auth/logout",
        headers={"Authorization": "Bearer not-a-jwt"},
    )
    assert r.status_code == 429


def test_switch_company_endpoint_is_rate_limited():
    db = SessionLocal()
    try:
        user = make_user(db)
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user, company_a)
        make_membership(db, user, company_b)
        company_b_id = company_b.id
    finally:
        db.close()

    r = login()
    access = r.json()["access_token"]

    for _ in range(5):
        r = client.post(
            "/api/auth/switch-company",
            json={"company_id": company_b_id},
            headers={"Authorization": f"Bearer {access}"},
        )
        assert r.status_code == 200
        access = r.json()["access_token"]

    r = client.post(
        "/api/auth/switch-company",
        json={"company_id": company_b_id},
        headers={"Authorization": f"Bearer {access}"},
    )
    assert r.status_code == 429


def test_me_endpoint_is_rate_limited():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db, "comp-a")
        make_membership(db, user, company)
    finally:
        db.close()

    access = login().json()["access_token"]
    for _ in range(15):
        assert me(access).status_code == 200
    assert me(access).status_code == 429


def test_python_jose_version_is_patched():
    from importlib.metadata import version

    parts = tuple(int(part) for part in version("python-jose").split(".")[:3])
    assert parts >= (3, 4, 0)


def test_auth_session_schema_migration_is_idempotent(tmp_path):
    from sqlalchemy import create_engine

    db_file = tmp_path / "legacy_auth.db"
    migration_engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    with migration_engine.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE refresh_token_families ("
            "id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, "
            "revoked_at DATETIME, created_at DATETIME)"
        )
        conn.exec_driver_sql(
            "CREATE TABLE access_token_records ("
            "token_id VARCHAR PRIMARY KEY, user_id INTEGER NOT NULL, "
            "revoked BOOLEAN, expires_at DATETIME)"
        )
        conn.exec_driver_sql(
            "INSERT INTO refresh_token_families (id, user_id) VALUES (1, 1)"
        )

    applied = apply_auth_session_schema(migration_engine)
    assert "refresh_token_families.sid" in applied
    assert "refresh_token_families.company_id" in applied
    assert "access_token_records.session_id" in applied

    with migration_engine.connect() as conn:
        family_columns = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(refresh_token_families)")
        }
        access_columns = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(access_token_records)")
        }
    assert {"sid", "company_id"} <= family_columns
    assert "session_id" in access_columns

    assert apply_auth_session_schema(migration_engine) == []
