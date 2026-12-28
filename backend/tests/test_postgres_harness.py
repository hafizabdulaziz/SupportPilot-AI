"""Safety tests for the disposable PostgreSQL test harness."""

from __future__ import annotations

import pytest
from sqlalchemy.engine.url import make_url

from db_utils import (
    UnsafeTestDatabaseError,
    assert_safe_postgres_test_engine,
    assert_safe_test_engine,
)


class _URLOnlyEngine:
    """Engine stand-in exposing only the parsed URL used by the safety guards.

    Building an actual SQLAlchemy Engine for ``postgresql+psycopg2`` eagerly
    imports the native ``psycopg2._psycopg`` DLL. These guard tests never open
    a connection and only inspect ``engine.url``, so loading the DBAPI would be
    unnecessary and can fail on Windows hosts where Application Control blocks
    the driver binary.
    """

    def __init__(self, url: str) -> None:
        self.url = make_url(url)


def _configure(monkeypatch, url: str) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("SUPPORTPILOT_TEST_DB_BACKEND", "postgresql")
    monkeypatch.setenv("SUPPORTPILOT_TEST_POSTGRES_URL", url)


def test_postgres_guard_rejects_non_local_or_non_test_databases(monkeypatch):
    for url in (
        "postgresql+psycopg2://u:p@db.example/supportpilot_test_ci",
        "postgresql+psycopg2://u:p@127.0.0.1:5432/supportpilot",
        "postgresql+psycopg2://u:p@127.0.0.1:5432/postgres",
    ):
        _configure(monkeypatch, url)
        engine = _URLOnlyEngine(url)
        with pytest.raises(UnsafeTestDatabaseError):
            assert_safe_postgres_test_engine(engine)


def test_postgres_guard_requires_explicit_opt_in_and_matching_engine(monkeypatch):
    url = "postgresql+psycopg2://u:p@127.0.0.1:5432/supportpilot_test_ci"
    _configure(monkeypatch, url)
    matching = _URLOnlyEngine(url)
    assert assert_safe_postgres_test_engine(matching) == "supportpilot_test_ci"
    assert assert_safe_test_engine(matching).name == "supportpilot_test_ci"

    other = _URLOnlyEngine(
        "postgresql+psycopg2://u:p@127.0.0.1:5432/supportpilot_test_other"
    )
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_postgres_test_engine(other)

    monkeypatch.setenv("SUPPORTPILOT_TEST_POSTGRES_URL", "")
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_postgres_test_engine(matching)


def test_postgres_guard_requires_matching_port(monkeypatch):
    url = "postgresql+psycopg2://u:p@127.0.0.1:5432/supportpilot_test_ci"
    _configure(monkeypatch, url)
    other_port = _URLOnlyEngine(
        "postgresql+psycopg2://u:p@127.0.0.1:6543/supportpilot_test_ci"
    )
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_postgres_test_engine(other_port)


def test_postgres_guard_rejects_non_test_environment(monkeypatch):
    url = "postgresql+psycopg2://u:p@127.0.0.1:5432/supportpilot_test_ci"
    _configure(monkeypatch, url)
    monkeypatch.setenv("APP_ENV", "production")
    engine = _URLOnlyEngine(url)
    with pytest.raises(UnsafeTestDatabaseError):
        assert_safe_postgres_test_engine(engine)
