"""Safety helpers for test database isolation.

The application engine is created from ``DATABASE_URL``. Tests must never be
allowed to run ``drop_all()``/``create_all()`` (or any other destructive
operation) against an application database. The helpers in this module turn
that assumption into a positively verified property.

Isolation contract
------------------
* ``APP_ENV`` must be exactly ``test``.
* ``SUPPORTPILOT_TEST_DB_DIR`` must point to a disposable directory whose name
  starts with ``supportpilot_pytest_`` and which lives outside the repository.
* The SQLite database file must be a direct child of that directory and its
  name must start with ``supportpilot_test_``.
* Application database names (``support.db`` etc.) are always rejected.
"""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy.engine import Engine


class UnsafeTestDatabaseError(RuntimeError):
    """Raised when a destructive test operation would target a non-test DB."""


TEST_DIR_PREFIX = "supportpilot_pytest_"
TEST_DB_PREFIX = "supportpilot_test_"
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


def assert_safe_test_engine(engine: Engine) -> Path:
    """Validate an SQLAlchemy engine before running destructive test setup."""
    if os.getenv("APP_ENV") != "test":
        raise UnsafeTestDatabaseError(
            "Refusing destructive DB operation: APP_ENV is not 'test'."
        )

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


def create_test_database(engine: Engine, base) -> None:
    """Create all tables, but only after the safety guard passes."""
    assert_safe_test_engine(engine)
    base.metadata.create_all(bind=engine)


def drop_test_database(engine: Engine, base) -> None:
    """Drop all tables, but only after the safety guard passes."""
    assert_safe_test_engine(engine)
    base.metadata.drop_all(bind=engine)


def reset_test_database(engine: Engine, base) -> None:
    """Drop and recreate all tables, but only after the safety guard passes."""
    assert_safe_test_engine(engine)
    base.metadata.drop_all(bind=engine)
    base.metadata.create_all(bind=engine)

