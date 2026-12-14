import pytest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from app.config import settings
from app.database import engine, SessionLocal, Base
from app import jwt_utils
from app import refresh_tokens as rt
from app.jwt_utils import InvalidTokenError
from app.refresh_tokens import (
    InvalidRefreshTokenError,
    RefreshTokenReplayError,
    get_refresh_token_by_raw,
    issue_refresh_token,
    rotate_refresh_token,
    register_access_token,
    revoke_access_token,
    revoke_access_tokens_for_user,
    revoke_user_tokens,
)
from app.migration import backup_database
from app.models import (
    Company,
    CompanyMembership,
    RefreshToken,
    RefreshTokenFamily,
    User,
)
from app.security import hash_password
from app.membership import MembershipError, resolve_company_membership
from db_utils import drop_test_database, reset_test_database


@pytest.fixture(autouse=True)
def clean_db(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "test-jwt-secret-value-1234567890-abcdef")
    monkeypatch.setattr(settings, "jwt_access_token_expiry", 900)
    monkeypatch.setattr(settings, "jwt_refresh_token_expiry", 604800)
    reset_test_database(engine, Base)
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


# ---------------------------------------------------------------------------
# JWT access token creation and verification
# ---------------------------------------------------------------------------

def test_access_token_creation_and_verification():
    token = jwt_utils.create_access_token(subject=1)
    claims = jwt_utils.verify_token_signature(token)
    assert claims["sub"] == "1"
    assert claims["type"] == "access"
    assert claims["jti"]
    assert claims["iat"] is not None
    assert claims["exp"] > claims["iat"]


def test_access_token_secret_from_config(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "another-secret-value-1234567890-abcdef")
    token = jwt_utils.create_access_token(subject=1)
    claims = jwt_utils.verify_token_signature(
        token, secret="another-secret-value-1234567890-abcdef"
    )
    assert claims["sub"] == "1"


def test_missing_jwt_secret_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "")
    with pytest.raises(RuntimeError):
        jwt_utils.create_access_token(subject=1)


def test_access_token_expired(monkeypatch):
    monkeypatch.setattr(settings, "jwt_access_token_expiry", -10)
    token = jwt_utils.create_access_token(subject=1)
    with pytest.raises(InvalidTokenError):
        jwt_utils.verify_token_signature(token)


def test_invalid_signature():
    token = jwt_utils.create_access_token(subject=1)
    with pytest.raises(InvalidTokenError):
        jwt_utils.verify_token_signature(token, secret="wrong-secret")


def test_garbage_token_rejected():
    with pytest.raises(InvalidTokenError):
        jwt_utils.verify_token_signature("not-a-jwt")


def test_wrong_token_type_rejected():
    token = jwt_utils.create_access_token(subject=1)
    with pytest.raises(InvalidTokenError):
        # Token is an access token, but verified as refresh type
        jwt_utils.verify_token_signature(token, expected_type="refresh")

    refresh_token_jwt = jwt_utils.create_access_token(subject=1, token_type="refresh")
    with pytest.raises(InvalidTokenError):
        jwt_utils.verify_token_signature(refresh_token_jwt, expected_type="access")


# ---------------------------------------------------------------------------
# Company membership validation
# ---------------------------------------------------------------------------

def test_active_membership_allows_access():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company)
        u, m, c = resolve_company_membership(db, user.id, company.id)
        assert m.user_id == user.id
        assert c.id == company.id
    finally:
        db.close()


def test_inactive_user_rejected():
    db = SessionLocal()
    try:
        user = make_user(db, is_active=False)
        company = make_company(db)
        make_membership(db, user, company)
        with pytest.raises(MembershipError):
            resolve_company_membership(db, user.id, company.id)
    finally:
        db.close()


def test_suspended_membership_rejected():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company, status="suspended")
        with pytest.raises(MembershipError):
            resolve_company_membership(db, user.id, company.id)
    finally:
        db.close()


def test_pending_membership_rejected():
    db = SessionLocal()
    try:
        user = make_user(db)
        company = make_company(db)
        make_membership(db, user, company, status="pending_invite")
        with pytest.raises(MembershipError):
            resolve_company_membership(db, user.id, company.id)
    finally:
        db.close()


def test_access_to_other_company_context_rejected():
    db = SessionLocal()
    try:
        user = make_user(db)
        company_a = make_company(db, "comp-a")
        company_b = make_company(db, "comp-b")
        make_membership(db, user, company_a)
        # User has no membership in company_b -> access must be rejected
        with pytest.raises(MembershipError):
            resolve_company_membership(db, user.id, company_b.id)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Refresh token rotation
# ---------------------------------------------------------------------------

def test_refresh_token_rotation_issues_new_token_and_invalidates_old():
    db = SessionLocal()
    try:
        user = make_user(db)
        raw1 = issue_refresh_token(db, user.id)
        raw2 = rotate_refresh_token(db, raw1)

        # New token differs from old
        assert raw1 != raw2

        # Old token is revoked
        row1 = get_refresh_token_by_raw(db, raw1)
        assert row1 is not None
        assert row1.revoked is True

        # New token is usable and in the same family
        row2 = get_refresh_token_by_raw(db, raw2)
        assert row2 is not None
        assert row2.revoked is False
        assert row2.family_id == row1.family_id

        # The new token can be rotated again
        raw3 = rotate_refresh_token(db, raw2)
        assert raw3 != raw2
        row2b = get_refresh_token_by_raw(db, raw2)
        assert row2b.revoked is True
    finally:
        db.close()


def test_old_refresh_token_rejected_after_rotation():
    db = SessionLocal()
    try:
        user = make_user(db)
        raw1 = issue_refresh_token(db, user.id)
        raw2 = rotate_refresh_token(db, raw1)
        # Using the old token again must fail
        with pytest.raises(RefreshTokenReplayError):
            rotate_refresh_token(db, raw1)
        # Replay detection revokes the whole family, so the newer token is dead too
        with pytest.raises(RefreshTokenReplayError):
            rotate_refresh_token(db, raw2)
    finally:
        db.close()


def test_refresh_token_replay_revokes_family():
    db = SessionLocal()
    try:
        user = make_user(db)
        raw1 = issue_refresh_token(db, user.id)
        raw2 = rotate_refresh_token(db, raw1)

        # Replay of the old token
        with pytest.raises(RefreshTokenReplayError):
            rotate_refresh_token(db, raw1)

        # Family must be fully revoked
        family_id = db.query(RefreshToken).filter(
            RefreshToken.token_hash == rt.hash_token(raw1)
        ).first().family_id
        rows = db.query(RefreshToken).filter(RefreshToken.family_id == family_id).all()
        assert len(rows) >= 1
        for r in rows:
            assert r.revoked is True
        family = db.get(RefreshTokenFamily, family_id)
        assert family.revoked_at is not None
    finally:
        db.close()


def test_expired_refresh_token_cannot_be_rotated():
    db = SessionLocal()
    try:
        user = make_user(db)
        raw1 = issue_refresh_token(db, user.id)
        # Force expiry
        db.query(RefreshToken).filter(
            RefreshToken.token_hash == rt.hash_token(raw1)
        ).update({"expires_at": datetime.now(timezone.utc) - timedelta(seconds=1)})
        db.commit()
        with pytest.raises(InvalidRefreshTokenError):
            rotate_refresh_token(db, raw1)
    finally:
        db.close()


def test_logout_revokes_all_user_refresh_tokens():
    db = SessionLocal()
    try:
        user = make_user(db)
        raw1 = issue_refresh_token(db, user.id)
        raw2 = rotate_refresh_token(db, raw1)
        # Logout
        revoke_user_tokens(db, user.id)

        # Both tokens in the family are revoked
        row1 = get_refresh_token_by_raw(db, raw1)
        row2 = get_refresh_token_by_raw(db, raw2)
        assert row1.revoked is True
        assert row2.revoked is True

        # Presenting old token now fails (revoked)
        with pytest.raises(RefreshTokenReplayError):
            rotate_refresh_token(db, raw1)
    finally:
        db.close()


def test_rotation_never_stores_raw_token_in_db():
    db = SessionLocal()
    try:
        user = make_user(db)
        raw1 = issue_refresh_token(db, user.id)
        # Raw token must never be stored
        result = db.execute(
            text("SELECT COUNT(*) FROM refresh_tokens WHERE token_hash = :h"),
            {"h": raw1},
        ).fetchone()
        assert result[0] == 0
        # Stored digest matches sha256 of raw
        row = get_refresh_token_by_raw(db, raw1)
        assert row.token_hash == rt.hash_token(raw1)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Logout and access token revocation
# ---------------------------------------------------------------------------

def test_access_token_registration_and_revocation():
    db = SessionLocal()
    try:
        user = make_user(db)
        token = jwt_utils.create_access_token(subject=user.id)
        record = register_access_token(db, token, user_id=user.id)
        assert record.revoked is False

        # Verify with db session: allowed while not revoked
        claims = jwt_utils.verify_access_token(token, db=db)
        assert claims["sub"] == str(user.id)

        # Revoke via single-token revocation
        revoked = revoke_access_token(db, token)
        assert revoked is True

        # Now verification must fail
        with pytest.raises(InvalidTokenError):
            jwt_utils.verify_access_token(token, db=db)
    finally:
        db.close()


def test_logout_revokes_access_tokens_for_user():
    db = SessionLocal()
    try:
        user = make_user(db)
        token = jwt_utils.create_access_token(subject=user.id)
        register_access_token(db, token, user_id=user.id)
        revoke_access_tokens_for_user(db, user.id)
        with pytest.raises(InvalidTokenError):
            jwt_utils.verify_access_token(token, db=db)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Database transaction safety
# ---------------------------------------------------------------------------

def test_rotation_rolls_back_on_failure(monkeypatch):
    db = SessionLocal()
    try:
        user = make_user(db)
        raw1 = issue_refresh_token(db, user.id)
    finally:
        db.close()

    def boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(rt, "generate_refresh_token", boom)
    s = SessionLocal()
    try:
        with pytest.raises(RuntimeError):
            rotate_refresh_token(s, raw1)
        s.rollback()
    finally:
        s.close()

        # Old token must still be usable (revocation was rolled back atomically)
        db2 = SessionLocal()
        try:
            row = get_refresh_token_by_raw(db2, raw1)
            assert row is not None
            assert row.revoked is False
        finally:
            db2.close()


def test_concurrent_rotation_of_same_token():
    db = SessionLocal()
    try:
        user = make_user(db)
        raw1 = issue_refresh_token(db, user.id)
        db.close()

        def attempt(_):
            s = SessionLocal()
            try:
                new_raw = rotate_refresh_token(s, raw1)
                return ("ok", new_raw)
            except Exception as e:
                return ("err", type(e).__name__)
            finally:
                s.close()

        with ThreadPoolExecutor(max_workers=2) as ex:
            results = list(ex.map(attempt, [0, 1]))

        oks = [r for r in results if r[0] == "ok"]
        errs = [r for r in results if r[0] == "err"]
        assert len(oks) == 1
        assert any("Replay" in r[1] for r in errs)

        # Family revoked due to reuse detection
        db2 = SessionLocal()
        try:
            rows = db2.query(RefreshToken).all()
            for r in rows:
                assert r.revoked is True
        finally:
            db2.close()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Backup smoke test (existing mechanism preserved)
# ---------------------------------------------------------------------------

def test_backup_smoke(tmp_path):
    import sqlite3

    db_file = str(tmp_path / "backup_smoke.db")
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE t (id INTEGER)")
    conn.commit()
    conn.close()
    backup_path = backup_database(db_file)
    assert backup_path.endswith(".bak")
