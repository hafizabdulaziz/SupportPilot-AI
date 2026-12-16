"""Regression tests for the destructive-test-database safeguards."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from app.database import Base, engine
from db_utils import (
    FORBIDDEN_DATABASE_NAMES,
    UnsafeTestDatabaseError,
    assert_safe_test_engine,
    assert_safe_test_path,
    create_test_database,
    drop_test_database,
    is_postgres_test_mode,
    reset_test_database,
)


def test_engine_points_at_isolated_test_database():
    if is_postgres_test_mode():
        assert engine.url.get_backend_name() == "postgresql"
        assert engine.url.host in {"127.0.0.1", "localhost", "::1"}
        assert engine.url.database.startswith("supportpilot_test_")
        assert engine.url.database != "support"
        return
    path = assert_safe_test_engine(engine)
    assert path.name.startswith("supportpilot_test_")
    assert path.name != "support.db"


def test_engine_is_not_an_application_database():
    if is_postgres_test_mode():
        assert engine.url.database.startswith("supportpilot_test_")
        assert engine.url.database not in {"support", "postgres"}
        return
    configured = Path(os.environ["SUPPORTPILOT_TEST_DB_DIR"]).resolve()
    engine_db = Path(engine.url.database).resolve()

    assert engine_db.parent == configured
    # Never the backend dev/prod database or the root database.
    assert engine_db.name not in FORBIDDEN_DATABASE_NAMES
    assert engine_db != (configured.parent / "support.db")


def test_guard_rejects_non_test_environment(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_test_engine(engine)


def test_guard_rejects_application_database_names(monkeypatch):
    root = Path(os.environ["SUPPORTPILOT_TEST_DB_DIR"]).resolve()
    for name in ("support.db", "test_verification.db"):
        with pytest.raises(UnsafeTestDatabaseError):
            assert_safe_test_path(root / name)


def test_guard_rejects_database_outside_test_root(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_test_path(Path.cwd() / "supportpilot_test_outside.db")


def test_guard_rejects_test_root_inside_repository(monkeypatch):
    repo_root = Path(__file__).resolve().parents[2]
    fake_root = repo_root / "supportpilot_pytest_fake"
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("SUPPORTPILOT_TEST_DB_DIR", str(fake_root))
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_test_path(fake_root / "supportpilot_test_x.db")


def test_guard_rejects_database_without_test_prefix(monkeypatch):
    root = Path(os.environ["SUPPORTPILOT_TEST_DB_DIR"]).resolve()
    monkeypatch.setenv("APP_ENV", "test")
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_test_path(root / "random.db")


def test_guard_rejects_application_database_engine(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    backend_support_db = Path(__file__).resolve().parents[1] / "support.db"
    unsafe_engine = create_engine(f"sqlite:///{backend_support_db.as_posix()}")
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_test_engine(unsafe_engine)
    # Destructive helpers must refuse before touching the file.
    for helper in (reset_test_database, drop_test_database, create_test_database):
        with pytest.raises(UnsafeTestDatabaseError):
            helper(unsafe_engine, Base)


def test_guard_rejects_forbidden_name_inside_test_root(monkeypatch):
    root = Path(os.environ["SUPPORTPILOT_TEST_DB_DIR"]).resolve()
    monkeypatch.setenv("APP_ENV", "test")
    forbidden_engine = create_engine(f"sqlite:///{(root / 'support.db').as_posix()}")
    with pytest.raises(UnsafeTestDatabaseError):
        reset_test_database(forbidden_engine, Base)


def test_guard_rejects_in_memory_database():
    memory_engine = create_engine("sqlite:///:memory:")
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_test_engine(memory_engine)


def test_destructive_helpers_refuse_non_test_app_env(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    with pytest.raises(UnsafeTestDatabaseError):
        drop_test_database(engine, Base)
    with pytest.raises(UnsafeTestDatabaseError):
        reset_test_database(engine, Base)
    with pytest.raises(UnsafeTestDatabaseError):
        create_test_database(engine, Base)
