"""Pytest bootstrap: force an isolated, disposable test database.

This module is imported by pytest before any ``test_*.py`` module, so the
environment variables below are in place before ``app.config`` and
``app.database`` are imported. Environment variables take precedence over the
``.env`` file in pydantic-settings, so a developer/production ``DATABASE_URL``
can never leak into the test session.

By default the suite uses a temporary SQLite file. To run against a disposable
local PostgreSQL container instead, set ``SUPPORTPILOT_TEST_POSTGRES_URL`` to a
``postgresql+psycopg2://...@127.0.0.1:<port>/supportpilot_test_*`` URL. Only
local databases whose name starts with ``supportpilot_test_`` are accepted;
the schema is created solely by ``alembic upgrade head`` (never ``create_all``).
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

import pytest

# Keep in sync with tests/db_utils.py (duplicated so conftest has no import
# dependency on pytest's sys.path layout).
TEST_DIR_PREFIX = "supportpilot_pytest_"
TEST_DB_PREFIX = "supportpilot_test_"
POSTGRES_TEST_DB_PREFIX = "supportpilot_test_"
POSTGRES_TEST_HOSTS = {"127.0.0.1", "localhost", "::1"}
POSTGRES_TEST_SCHEMES = {"postgresql", "postgresql+psycopg2"}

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


def _validated_postgres_test_url(raw: str) -> str:
    """Validate an explicitly supplied disposable local PostgreSQL URL."""
    value = (raw or "").strip()
    if not value:
        return ""
    parsed = urlparse(value)
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    database = unquote((parsed.path or "").lstrip("/"))
    if (
        scheme not in POSTGRES_TEST_SCHEMES
        or host not in POSTGRES_TEST_HOSTS
        or not database.startswith(POSTGRES_TEST_DB_PREFIX)
        or "/" in database
        or not database
    ):
        raise RuntimeError(
            "Refusing unsafe PostgreSQL test database URL: expected a local "
            "disposable postgresql+psycopg2 database named supportpilot_test_*"
        )
    return value


def _apply_postgres_migrations(database_url: str) -> None:
    from alembic import command
    from alembic.config import Config

    backend_root = Path(__file__).resolve().parents[1]
    config = Config(str(backend_root / "alembic.ini"))
    config.set_main_option("script_location", str(backend_root / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")


os.environ["APP_ENV"] = "test"
os.environ["SUPPORTPILOT_TEST_DB_DIR"] = str(_TEST_ROOT)
os.environ["SCHEMA_AUTO_CREATE"] = "false"
_POSTGRES_URL = _validated_postgres_test_url(
    os.environ.get("SUPPORTPILOT_TEST_POSTGRES_URL", "")
)
if _POSTGRES_URL:
    os.environ["DATABASE_URL"] = _POSTGRES_URL
    os.environ["SUPPORTPILOT_TEST_DB_BACKEND"] = "postgresql"
else:
    os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB.as_posix()}"
    os.environ["SUPPORTPILOT_TEST_DB_BACKEND"] = "sqlite"
    os.environ["SCHEMA_AUTO_CREATE"] = "true"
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

# Alembic imports the application config, so every test environment override
# above must be in place before migrations run.
if _POSTGRES_URL:
    _apply_postgres_migrations(_POSTGRES_URL)


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(_TEST_ROOT, ignore_errors=True)


@pytest.fixture(autouse=True)
def fake_llm_for_tests(monkeypatch):
    """Keep the suite deterministic and offline; never the application's AI.

    The real Ollama provider is covered by its own transport-level tests and an
    opt-in live test. Agent tests exercise orchestration with this test double.
    """

    from app.llm.contracts import LLMResponse, LLMStatus
    import app.agents.agents as agents_module
    import app.ai_routes as ai_routes_module

    class _FakeLLM:
        def __init__(self) -> None:
            self.calls = []

        def chat(self, messages, **kwargs):
            self.calls.append((tuple(messages), kwargs))
            user_text = ""
            for message in reversed(messages):
                if message.role == "user":
                    user_text = message.content
                    break
            return LLMResponse(
                content="TEST-LLM response.",
                model="test-model",
                provider="test",
                duration_ms=1,
            )

        def status(self):
            return LLMStatus(
                provider="test",
                available=True,
                model="test-model",
                installed_models=("test-model",),
                detail="Test AI provider.",
            )

    fake = _FakeLLM()
    monkeypatch.setattr(agents_module, "llm_service", fake)
    monkeypatch.setattr(ai_routes_module, "llm_service", fake)
    yield fake
