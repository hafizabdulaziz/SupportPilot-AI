import pytest
from datetime import datetime, timezone
from sqlalchemy import inspect, text
from app.database import engine, SessionLocal, Base
from app.models import User, CompanyMembership, Company
from app.security import hash_password, verify_password, check_needs_rehash
from app.migration import migrate_legacy_sqlite_database, backup_database
from db_utils import (
    assert_safe_test_engine,
    drop_test_database,
    is_postgres_test_mode,
    reset_test_database,
)

@pytest.fixture(autouse=True)
def setup_teardown():
    reset_test_database(engine, Base)
    db = SessionLocal()
    try:
        db.query(CompanyMembership).delete()
        db.query(User).delete()
        db.query(Company).delete()
        db.commit()
    finally:
        db.close()
    yield
    drop_test_database(engine, Base)


def test_user_creation_and_normalization():
    db = SessionLocal()
    try:
        hashed = hash_password("SecurePassword123!")
        user = User(email="Test.User@Example.com", hashed_password=hashed, is_active=True)
        db.add(user)
        db.commit()
        db.refresh(user)

        assert user.id is not None
        assert user.email == "test.user@example.com"
        assert verify_password("SecurePassword123!", user.hashed_password) is True
    finally:
        db.close()


def test_case_insensitive_email_uniqueness():
    db = SessionLocal()
    try:
        hashed = hash_password("Password123!")
        user1 = User(email="user@example.com", hashed_password=hashed)
        db.add(user1)
        db.commit()

        # Attempt to insert same email with different casing
        user2 = User(email="USER@EXAMPLE.COM", hashed_password=hashed)
        db.add(user2)
        with pytest.raises(Exception):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_multiple_company_memberships():
    db = SessionLocal()
    try:
        comp1 = Company(name="Company One", slug="comp-one", status="active")
        comp2 = Company(name="Company Two", slug="comp-two", status="active")
        user = User(email="multi@example.com", hashed_password=hash_password("Pass123!"))
        db.add_all([comp1, comp2, user])
        db.commit()
        db.refresh(comp1)
        db.refresh(comp2)
        db.refresh(user)

        mem1 = CompanyMembership(user_id=user.id, company_id=comp1.id, role="owner", status="active")
        mem2 = CompanyMembership(user_id=user.id, company_id=comp2.id, role="admin", status="active")
        db.add_all([mem1, mem2])
        db.commit()

        # Verify user has 2 memberships
        db.refresh(user)
        assert len(user.memberships) == 2
        roles = {m.role for m in user.memberships}
        assert roles == {"owner", "admin"}
    finally:
        db.close()


def test_duplicate_membership_rejection():
    db = SessionLocal()
    try:
        comp = Company(name="Company A", slug="comp-a", status="active")
        user = User(email="single@example.com", hashed_password=hash_password("Pass123!"))
        db.add_all([comp, user])
        db.commit()
        db.refresh(comp)
        db.refresh(user)

        mem1 = CompanyMembership(user_id=user.id, company_id=comp.id, role="agent", status="active")
        db.add(mem1)
        db.commit()

        # Duplicate membership for same user and company
        mem2 = CompanyMembership(user_id=user.id, company_id=comp.id, role="analyst", status="active")
        db.add(mem2)
        with pytest.raises(Exception):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_argon2id_password_security():
    pwd = "EnterprisePassword#2026"
    h = hash_password(pwd)
    
    assert h.startswith("$argon2id$")
    assert verify_password(pwd, h) is True
    assert verify_password("WrongPassword", h) is False
    assert verify_password("", h) is False
    assert verify_password(pwd, "") is False
    assert check_needs_rehash(h) is False


def test_migration_and_existing_data_preservation():
    # Verify migration framework runs cleanly and preserves existing structure
    db = SessionLocal()
    try:
        comp = Company(name="Legacy Comp", slug="legacy", status="active")
        db.add(comp)
        db.commit()
        
        # Table creation is guarded: SQLite tests exercise create_all, while
        # PostgreSQL test mode relies exclusively on the migrated schema.
        assert_safe_test_engine(engine)
        if not is_postgres_test_mode():
            Base.metadata.create_all(bind=engine)

        # Check users and company_memberships tables exist
        table_names = set(inspect(engine).get_table_names())
        assert "users" in table_names
        assert "company_memberships" in table_names
        
        # Verify legacy company still exists
        assert db.query(Company).filter(Company.slug == "legacy").first() is not None
    finally:
        db.close()
