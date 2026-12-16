"""Safety helpers for test database isolation.

The application engine is created from ``DATABASE_URL``. Tests must never be
allowed to run ``drop_all()``/``create_all()`` (or any other destructive
operation) against an application database. The helpers in this module turn
that assumption into a positively verified property.

Isolation contract
------------------
* ``APP_ENV`` must be exactly ``test``.
* SQLite default: ``SUPPORTPILOT_TEST_DB_DIR`` must point to a disposable
  directory whose name starts with ``supportpilot_pytest_`` outside the repo,
  and the database file must be a direct child named ``supportpilot_test_*``.
* PostgreSQL opt-in: ``SUPPORTPILOT_TEST_DB_BACKEND=postgresql`` and an
  explicit local ``SUPPORTPILOT_TEST_POSTGRES_URL`` whose database name starts
  with ``supportpilot_test_``. Destructive helpers only truncate application
  tables in that disposable database; the schema itself is managed exclusively
  by Alembic migrations (``create_all`` is never used for PostgreSQL tests).
* Application database names (``support.db`` etc.) are always rejected.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.engine.url import make_url


class UnsafeTestDatabaseError(RuntimeError):
    """Raised when a destructive test operation would target a non-test DB."""


TEST_DIR_PREFIX = "supportpilot_pytest_"
TEST_DB_PREFIX = "supportpilot_test_"
POSTGRES_TEST_DB_PREFIX = "supportpilot_test_"
POSTGRES_TEST_HOSTS = {"127.0.0.1", "localhost", "::1"}
POSTGRES_TEST_SCHEMES = {"postgresql", "postgresql+psycopg2"}
FORBIDDEN_DATABASE_NAMES = {
    "support.db",
    "support.db.bak",
    "test_verification.db",
}


def _backend_root() -> Path:
    # db_utils.py lives in backend/tests/, so parents[1] is backend/.
    return Path(__file__).resolve().parents[1]


def _repo_root() -> Path:
    return _backend_root().parent


def is_postgres_test_mode() -> bool:
    return os.getenv("SUPPORTPILOT_TEST_DB_BACKEND", "").strip().lower() == "postgresql"


def configured_test_root() -> Path:
    raw = os.getenv("SUPPORTPILOT_TEST_DB_DIR")
    if not raw:
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: SUPPORTPILOT_TEST_DB_DIR is not set."
        )
    return Path(raw).resolve()


def assert_safe_test_path(db_path: Path) -> Path:
    """Validate that ``db_path`` is a disposable test DB inside the test root."""
    if os.getenv("APP_ENV") != "test":
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: APP_ENV is not 'test'."
        )

    resolved_db = Path(db_path).resolve()
    resolved_root = configured_test_root()

    if not resolved_root.name.startswith(TEST_DIR_PREFIX):
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: test root is not a pytest temp dir."
        )

    backend_root = _backend_root()
    repo_root = _repo_root()
    for forbidden_root in (backend_root, repo_root):
        if resolved_root == forbidden_root or forbidden_root in resolved_root.parents:
            raise UnsafeTestDatabaseError(
                "Refusing destructive DB operation: test root is inside the repository."
            )

    if resolved_db.parent != resolved_root:
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: database is not a direct child of the test root."
        )

    if resolved_db.name in FORBIDDEN_DATABASE_NAMES:
        raise UnsafeTestDatabaseError(
            f"Refusing destructive DB operation on application database {resolved_db.name!r}."
        )

    if not resolved_db.name.startswith(TEST_DB_PREFIX):
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: database name lacks the test prefix."
        )

    return resolved_db


def assert_safe_postgres_test_engine(engine: Engine) -> str:
    """Validate an explicitly opted-in disposable local PostgreSQL test engine."""
    if os.getenv("APP_ENV") != "test":
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: APP_ENV is not 'test'."
        )
    if not is_postgres_test_mode():
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: PostgreSQL test mode is not enabled."
        )
    if engine.url.get_backend_name() != "postgresql":
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: test engine is not PostgreSQL."
        )
    configured = os.getenv("SUPPORTPILOT_TEST_POSTGRES_URL", "").strip()
    if not configured:
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: SUPPORTPILOT_TEST_POSTGRES_URL is not set."
        )
    try:
        configured_url = make_url(configured)
    except Exception as exc:
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: PostgreSQL test URL is invalid."
        ) from exc
    if (engine.url.host or "").lower() not in POSTGRES_TEST_HOSTS:
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: PostgreSQL test host is not local."
        )
    database = engine.url.database or ""
    if not database.startswith(POSTGRES_TEST_DB_PREFIX) or "/" in database:
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: PostgreSQL test database lacks the test prefix."
        )
    default_port = 5432
    if (
        (configured_url.host or "").lower() != (engine.url.host or "").lower()
        or (configured_url.port or default_port)
        != (engine.url.port or default_port)
        or (configured_url.database or "") != database
    ):
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: engine does not match the opted-in test database."
        )
    return database


def assert_safe_test_engine(engine: Engine) -> Path:
    """Validate an SQLAlchemy engine before running destructive test setup.

    In PostgreSQL test mode validates the local disposable PostgreSQL target
    and returns its database name as a path-compatible value; in the default
    SQLite mode preserves the original file-path validation.
    """
    if os.getenv("APP_ENV") != "test":
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: APP_ENV is not 'test'."
        )

    if is_postgres_test_mode():
        return Path(assert_safe_postgres_test_engine(engine))

    if engine.url.get_backend_name() != "sqlite":
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: test engine is not SQLite."
        )

    database = engine.url.database
    if not database or database == ":memory:":
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: test DB must be an isolated file."
        )

    db_path = Path(database)
    if not db_path.is_absolute():
        db_path = (Path.cwd() / db_path).resolve()

    return assert_safe_test_path(db_path)


def _assert_postgres_schema_migrated(engine: Engine, base) -> None:
    tables = set(inspect(engine).get_table_names())
    expected = set(base.metadata.tables)
    if "alembic_version" not in tables or not expected.issubset(tables):
        raise UnsafeTestDatabaseError(
            "PostgreSQL test schema is not migrated: run Alembic upgrade head "
            "(create_all is not supported for PostgreSQL tests)."
        )


def _truncate_postgres_test_tables(engine: Engine, base) -> None:
    _assert_postgres_schema_migrated(engine, base)
    tables = [
        table.name
        for table in base.metadata.sorted_tables
        if table.name != "alembic_version"
    ]
    if not tables:
        return
    quoted = ", ".join(f'"{name}"' for name in tables)
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))


def create_test_database(engine: Engine, base) -> None:
    """Create all tables (SQLite), or verify migrated schema (PostgreSQL)."""
    assert_safe_test_engine(engine)
    if is_postgres_test_mode():
        _assert_postgres_schema_migrated(engine, base)
        return
    base.metadata.create_all(bind=engine)


def drop_test_database(engine: Engine, base) -> None:
    """Drop all tables (SQLite), or clear test rows (PostgreSQL)."""
    assert_safe_test_engine(engine)
    if is_postgres_test_mode():
        _truncate_postgres_test_tables(engine, base)
        return
    base.metadata.drop_all(bind=engine)


def reset_test_database(engine: Engine, base) -> None:
    """Reset test tables without touching production data or PostgreSQL schema."""
    assert_safe_test_engine(engine)
    if is_postgres_test_mode():
        _truncate_postgres_test_tables(engine, base)
        return
    base.metadata.drop_all(bind=engine)
    base.metadata.create_all(bind=engine)
