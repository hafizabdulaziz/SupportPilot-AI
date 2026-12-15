"""Pytest bootstrap: force an isolated, disposable test database.

This module is imported by pytest before any ``test_*.py`` module, so the
environment variables below are in place before ``app.config`` and
``app.database`` are imported. Environment variables take precedence over the
``.env`` file in pydantic-settings, so a developer/production ``DATABASE_URL``
can never leak into the test session.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

# Keep in sync with tests/db_utils.py (duplicated so conftest has no import
# dependency on pytest's sys.path layout).
TEST_DIR_PREFIX = "supportpilot_pytest_"
TEST_DB_PREFIX = "supportpilot_test_"

_TEST_ROOT = Path(tempfile.mkdtemp(prefix=TEST_DIR_PREFIX))
_TEST_DB = _TEST_ROOT / f"{TEST_DB_PREFIX}session.db"

# Defense in depth: validate the disposable location before any application
# module can read DATABASE_URL. The test root must never be inside the repo.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_RESOLVED_ROOT = _TEST_ROOT.resolve()
if (
    not _RESOLVED_ROOT.name.startswith(TEST_DIR_PREFIX)
    or not _TEST_DB.name.startswith(TEST_DB_PREFIX)
    or _RESOLVED_ROOT == _REPO_ROOT
    or _REPO_ROOT in _RESOLVED_ROOT.parents
):
    raise RuntimeError(f"Refusing unsafe test database location: {_RESOLVED_ROOT}")

os.environ["APP_ENV"] = "test"
os.environ["SUPPORTPILOT_TEST_DB_DIR"] = str(_TEST_ROOT)
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
# Never inherit a shared/network rate-limit store from a developer .env file.
os.environ["RATE_LIMIT_STORAGE_URI"] = ""
# Test-only signing secret (>= 32 chars). Never used outside the test session.
os.environ["JWT_SECRET"] = "test-only-jwt-secret-" + ("x" * 40)
os.environ["JWT_ISSUER"] = "supportpilot-api"
os.environ["JWT_AUDIENCE"] = "supportpilot-web"
os.environ["API_KEY"] = "test-secret-key"
os.environ["COOKIE_SECURE"] = "false"
os.environ["COOKIE_SAME_SITE"] = "Lax"
os.environ["CORS_ORIGINS"] = (
    "http://localhost:5173,http://localhost:3000,http://testserver"
)
os.environ["AUTH_RATE_LIMIT_PER_MINUTE"] = "5"
os.environ["LOGIN_ACCOUNT_RATE_LIMIT_PER_MINUTE"] = "20"
os.environ["AUTHENTICATED_RATE_LIMIT_PER_MINUTE"] = "15"
os.environ["TRUST_PROXY_HEADERS"] = "false"
# Disposable test-only Fernet key for integration credential encryption tests.
os.environ["INTEGRATION_ENCRYPTION_KEY"] = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TEST_ROOT, ignore_errors=True)
