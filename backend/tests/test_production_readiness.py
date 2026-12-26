"""Tests for Phase 10 production readiness: configuration, observability,
health/readiness, backup/recovery and Alembic migrations."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker

from app.config import Settings, settings
from app.database import Base, get_db
from app.limiter import client_ip_key
from app.main import app
from app.models import Company
from app.observability import (
    JsonFormatter,
    RedactionFilter,
    RequestIdFilter,
    redact_sensitive,
    request_id_var,
    sanitize_request_id,
)
from app.schema_revision import (
    REVISION_MISSING_HISTORY,
    REVISION_OK,
    REVISION_OUTDATED,
    REVISION_UNEXPECTED,
    expected_head,
    known_revisions,
    revision_status,
    schema_auto_creation_allowed,
)
from scripts.backup_sqlite import (
    create_sqlite_backup,
    prune_backups,
    verify_sqlite_database,
)
from scripts.restore_sqlite import restore_sqlite_backup

client = TestClient(app)
BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEST_FERNET_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="


# ---------------------------------------------------------------------------
# Configuration validation
# ---------------------------------------------------------------------------


def test_app_env_and_log_settings_are_validated():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, app_env="staging")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, log_level="VERBOSE")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, log_format="xml")

    valid = Settings(
        _env_file=None, app_env="PRODUCTION ", log_level="debug", log_format="JSON"
    )
    assert valid.app_env == "production"
    assert valid.log_level == "DEBUG"
    assert valid.log_format == "json"
    assert valid.is_production() is True


def test_production_configuration_rejects_unsafe_values_without_leaking_secrets(
    monkeypatch,
):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "jwt_secret", "short")
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "cors_origins", "*")
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    monkeypatch.setattr(settings, "trusted_proxy_ips", "")
    monkeypatch.setattr(settings, "integration_encryption_key", "")
    problems = settings.security_configuration_problems()
    joined = "; ".join(problems)
    assert "JWT_SECRET is shorter" in joined
    assert "COOKIE_SECURE must be true" in joined
    assert "CORS_ORIGINS must not contain '*'" in joined
    assert "TRUSTED_PROXY_IPS must be set" in joined
    assert "INTEGRATION_ENCRYPTION_KEY is not set" in joined
    # Secret values never appear in the problem descriptions.
    assert "short" not in joined.replace("shorter", "")


def test_production_warnings_are_non_fatal_and_tenant_safe(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "rate_limit_storage_uri", "")
    monkeypatch.setattr(settings, "database_url", "sqlite:///./support.db")
    warnings = settings.production_warnings()
    joined = "; ".join(warnings)
    assert "RATE_LIMIT_STORAGE_URI" in joined
    assert "SQLite" in joined
    monkeypatch.setattr(settings, "app_env", "development")
    assert settings.production_warnings() == []


class _FakeClient:
    def __init__(self, host: str) -> None:
        self.host = host


class _FakeRequest:
    def __init__(self, host: str, forwarded: str | None = None) -> None:
        self.client = _FakeClient(host)
        self.headers = {} if forwarded is None else {"x-forwarded-for": forwarded}


def test_forwarded_headers_are_only_trusted_from_configured_proxies(monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    monkeypatch.setattr(settings, "trusted_proxy_ips", "127.0.0.1/32, 10.0.0.0/8")

    trusted = _FakeRequest("127.0.0.1", "203.0.113.9, 10.1.1.1")
    assert client_ip_key(trusted) == "203.0.113.9"

    # A spoofed leftmost entry is ignored: the rightmost untrusted hop (the one
    # appended by the trusted proxy) wins.
    spoofed_prefix = _FakeRequest("127.0.0.1", "1.2.3.4, 203.0.113.9, 10.1.1.1")
    assert client_ip_key(spoofed_prefix) == "203.0.113.9"

    untrusted_peer = _FakeRequest("192.0.2.5", "203.0.113.9")
    assert client_ip_key(untrusted_peer) == "192.0.2.5"

    # Invalid forwarded values fall back to the real peer address.
    spoofed_value = _FakeRequest("127.0.0.1", "not-an-ip")
    assert client_ip_key(spoofed_value) == "127.0.0.1"

    monkeypatch.setattr(settings, "trusted_proxy_ips", "")
    no_proxy_list = _FakeRequest("127.0.0.1", "203.0.113.9")
    assert client_ip_key(no_proxy_list) == "127.0.0.1"

    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    disabled = _FakeRequest("127.0.0.1", "203.0.113.9")
    assert client_ip_key(disabled) == "127.0.0.1"

    monkeypatch.setattr(settings, "trusted_proxy_ips", "not-a-cidr")
    assert settings.trusted_proxy_networks() == []


# ---------------------------------------------------------------------------
# Request correlation, logging and redaction
# ---------------------------------------------------------------------------


def test_request_id_is_echoed_generated_and_sanitized():
    supplied = client.get("/health/live", headers={"X-Request-ID": "req-abc-12345678"})
    assert supplied.status_code == 200
    assert supplied.headers["X-Request-ID"] == "req-abc-12345678"

    generated = client.get("/health/live")
    assert len(generated.headers["X-Request-ID"]) == 32

    for unsafe in ("short", "bad id with spaces", "x" * 100, "abc;def;ghijkl"):
        response = client.get("/health/live", headers={"X-Request-ID": unsafe})
        assert response.headers["X-Request-ID"] != unsafe
        assert len(response.headers["X-Request-ID"]) == 32
        assert unsafe not in response.text

    assert sanitize_request_id("valid-id-123") == "valid-id-123"
    assert sanitize_request_id("invalid id") is None
    assert sanitize_request_id("") is None


def test_json_logging_includes_request_id_and_redacts_secrets():
    token = request_id_var.set("req-12345678")
    try:
        record = logging.LogRecord(
            "supportpilot.test", logging.INFO, __file__, 10, "hello %s", ("world",), None
        )
        RequestIdFilter().filter(record)
        payload = json.loads(JsonFormatter().format(record))
        assert payload["request_id"] == "req-12345678"
        assert payload["message"] == "hello world"
        assert payload["level"] == "INFO"
        assert payload["logger"] == "supportpilot.test"
        assert payload["timestamp"]
    finally:
        request_id_var.reset(token)


def test_redaction_filter_removes_tokens_passwords_and_jwts():
    jwt = (
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0."
        "dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
    )
    message = (
        f"Authorization: Bearer abc123token password=hunter2 "
        f"api_key=super-secret jwt={jwt}"
    )
    record = logging.LogRecord(
        "supportpilot.test", logging.WARNING, __file__, 20, message, (), None
    )
    RedactionFilter().filter(record)
    rendered = record.getMessage()
    assert "abc123token" not in rendered
    assert "hunter2" not in rendered
    assert "super-secret" not in rendered
    assert jwt not in rendered
    assert "[REDACTED" in rendered
    assert redact_sensitive("sha256=" + "a" * 64) == "sha256=[REDACTED]"


# ---------------------------------------------------------------------------
# Health and readiness
# ---------------------------------------------------------------------------


def test_health_live_and_ready_endpoints():
    live = client.get("/health/live")
    assert live.status_code == 200
    assert live.json() == {"status": "alive"}

    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "database_status": "connected"}

    # Existing health endpoint is preserved.
    legacy = client.get("/health")
    assert legacy.status_code == 200
    assert legacy.json()["database_status"] == "connected"


def test_readiness_reports_503_without_leaking_database_details():
    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("could not connect to sqlite:///secret/path/support.db")

        def close(self):
            pass

    def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    try:
        response = client.get("/health/ready")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database_status": "unavailable"}
    assert "sqlite" not in response.text.lower()
    assert "secret" not in response.text.lower()


def test_sqlite_pragma_listener_is_a_noop_for_non_sqlite_connections():
    from app.database import set_sqlite_pragma

    class FakeCursor:
        def __init__(self):
            self.statements = []

        def execute(self, statement):
            self.statements.append(statement)

        def close(self):
            pass

    class FakeConnection:
        def __init__(self):
            self.fake_cursor = FakeCursor()

        def cursor(self):
            return self.fake_cursor

    fake = FakeConnection()
    set_sqlite_pragma(fake, None)
    assert fake.fake_cursor.statements == []

    real = sqlite3.connect(":memory:")
    try:
        set_sqlite_pragma(real, None)
        assert real.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        real.close()


def test_cors_rejects_unknown_origins_and_allows_configured_ones():
    allowed = client.options(
        "/health/live",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    denied = client.options(
        "/health/live",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert denied.headers.get("access-control-allow-origin") is None


# ---------------------------------------------------------------------------
# SQLite backup and restore
# ---------------------------------------------------------------------------


def _make_database(path: Path, rows: list[str], *, wal: bool = False) -> sqlite3.Connection:
    connection = sqlite3.connect(str(path))
    if wal:
        connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    for name in rows:
        connection.execute("INSERT INTO items (name) VALUES (?)", (name,))
    connection.commit()
    return connection


def test_sqlite_backup_uses_online_api_and_is_verified(tmp_path):
    source = tmp_path / "support.db"
    writer = _make_database(source, ["first"], wal=True)
    # A second live connection simulates the running application in WAL mode.
    live = sqlite3.connect(str(source))
    backup_path = create_sqlite_backup(source, tmp_path / "backups" / "backup.db")
    assert backup_path.exists()
    assert verify_sqlite_database(backup_path)

    writer.execute("INSERT INTO items (name) VALUES ('second')")
    writer.commit()
    check = sqlite3.connect(str(backup_path))
    try:
        assert check.execute("SELECT name FROM items").fetchall() == [("first",)]
    finally:
        check.close()
    live.close()
    writer.close()


def test_backup_refuses_missing_source_and_existing_destination(tmp_path):
    with pytest.raises(FileNotFoundError):
        create_sqlite_backup(tmp_path / "missing.db", tmp_path / "backup.db")
    source = tmp_path / "support.db"
    connection = _make_database(source, [])
    connection.close()
    destination = tmp_path / "existing.db"
    destination.write_bytes(b"occupied")
    with pytest.raises(FileExistsError):
        create_sqlite_backup(source, destination)


def test_prune_backups_keeps_newest(tmp_path):
    prefix = "supportpilot-backup-"
    paths = []
    for index, name in enumerate(["old", "middle", "new"]):
        path = tmp_path / f"{prefix}{name}.db"
        path.write_bytes(b"x")
        os.utime(path, (1000 + index, 1000 + index))
        paths.append(path)
    removed = prune_backups(tmp_path, prefix, 2)
    assert removed == [paths[0]]
    assert not paths[0].exists()
    assert paths[1].exists() and paths[2].exists()


def test_restore_requires_confirmation_and_snapshots_target(tmp_path):
    backup_source = tmp_path / "backup_source.db"
    connection = _make_database(backup_source, ["old"])
    connection.close()
    backup = create_sqlite_backup(backup_source, tmp_path / "backup.db")

    target = tmp_path / "target.db"
    target_connection = _make_database(target, ["current"])
    target_connection.close()

    with pytest.raises(PermissionError):
        restore_sqlite_backup(backup, target, confirm=False)

    summary = restore_sqlite_backup(backup, target, confirm=True)
    assert summary["safety_copy"]
    assert Path(summary["safety_copy"]).exists()
    restored = sqlite3.connect(str(target))
    try:
        assert restored.execute("SELECT name FROM items").fetchall() == [("old",)]
    finally:
        restored.close()
    snapshot = sqlite3.connect(summary["safety_copy"])
    try:
        assert snapshot.execute("SELECT name FROM items").fetchall() == [("current",)]
    finally:
        snapshot.close()


# ---------------------------------------------------------------------------
# Alembic migrations
# ---------------------------------------------------------------------------


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


def test_fresh_database_upgrade_matches_metadata(tmp_path):
    database_file = tmp_path / "fresh.db"
    url = f"sqlite:///{database_file.as_posix()}"
    config = _alembic_config(url)
    command.upgrade(config, "head")
    # Idempotent second run.
    command.upgrade(config, "head")

    fresh_engine = create_engine(url)
    try:
        tables = set(inspect(fresh_engine).get_table_names())
        assert set(Base.metadata.tables) <= tables
        assert "alembic_version" in tables
        Session = sessionmaker(bind=fresh_engine)
        with Session() as session:
            assert revision_status(session) == REVISION_OK
            # Repeated checks are stable and read-only.
            assert revision_status(session) == REVISION_OK
    finally:
        fresh_engine.dispose()


def test_greeting_migration_backfills_existing_customers_as_returning(tmp_path):
    database_file = tmp_path / "greeting_migration.db"
    url = f"sqlite:///{database_file.as_posix()}"
    config = _alembic_config(url)
    command.upgrade(config, "a9b8c7d6e5f4")
    migration_engine = create_engine(url)
    try:
        with migration_engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO customer_accounts "
                    "(email, full_name, hashed_password, is_active, email_verified_at) "
                    "VALUES (:email, :name, :hashed, :active, :verified)"
                ),
                {
                    "email": "legacy@example.com",
                    "name": "Legacy Customer",
                    "hashed": "$argon2id$legacy",
                    "active": True,
                    "verified": "2026-01-01 00:00:00",
                },
            )
        command.upgrade(config, "head")
        with migration_engine.connect() as connection:
            row = connection.execute(
                text(
                    "SELECT returning_customer, theme_preference "
                    "FROM customer_accounts WHERE email = :email"
                ),
                {"email": "legacy@example.com"},
            ).one()
        assert bool(row[0]) is True
        assert row[1] == "dark"
    finally:
        migration_engine.dispose()


def test_contact_and_quote_pricing_migration_backfills_legacy_catalogue(tmp_path):
    database_file = tmp_path / "contact_pricing_migration.db"
    url = f"sqlite:///{database_file.as_posix()}"
    config = _alembic_config(url)
    command.upgrade(config, "f5a6b7c8d9e0")
    migration_engine = create_engine(url)
    try:
        with migration_engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO companies "
                    "(name, slug, status, is_demo, website, support_email, support_phone, "
                    "location, owner_name, owner_role, owner_bio, created_at) "
                    "VALUES (:name, :slug, :status, :is_demo, :website, :email, :phone, "
                    ":location, :owner, :role, :bio, CURRENT_TIMESTAMP)"
                ),
                {
                    "name": "Webora Digital",
                    "slug": "webora-digital",
                    "status": "active",
                    "is_demo": True,
                    "website": "https://webora.example.com",
                    "email": "support@webora.example.com",
                    "phone": "+92-42-555-0101 (demo)",
                    "location": "Lahore, Pakistan (fictional studio)",
                    "owner": "Hassan Raza",
                    "role": "Founder & Chief Executive Officer",
                    "bio": "Legacy bio",
                },
            )
            company_id = connection.execute(
                text("SELECT id FROM companies WHERE slug = 'webora-digital'")
            ).scalar_one()
            connection.execute(
                text(
                    "INSERT INTO company_services "
                    "(company_id, code, name, is_active, is_quote_based, sort_order) "
                    "VALUES (:company_id, 'web-apps', 'Web Apps', 1, 1, 0)"
                ),
                {"company_id": company_id},
            )
            service_id = connection.execute(
                text("SELECT id FROM company_services WHERE company_id = :company_id"),
                {"company_id": company_id},
            ).scalar_one()
            for code, name in (
                ("custom-web-app-build", "Custom Web Application Build"),
                ("custom-3d-production", "Custom 3D Production"),
            ):
                connection.execute(
                    text(
                        "INSERT INTO company_packages "
                        "(company_id, service_id, code, name, price_cents, currency, "
                        "is_active, is_demo, is_quote_based, sort_order) "
                        "VALUES (:company_id, :service_id, :code, :name, 0, 'USD', "
                        "1, 1, 1, 0)"
                    ),
                    {
                        "company_id": company_id,
                        "service_id": service_id,
                        "code": code,
                        "name": name,
                    },
                )
        command.upgrade(config, "head")
        with migration_engine.connect() as connection:
            company = connection.execute(
                text(
                    "SELECT website, website_status, support_email, email_status, "
                    "support_phone, phone_status, location, location_status, "
                    "owner_name, owner_role FROM companies WHERE slug = 'webora-digital'"
                )
            ).one()
            assert company[:8] == (
                None, "not_provided", None, "not_provided",
                None, "not_provided", "Lahore, Pakistan", "city_only",
            )
            assert company[8] == "Hassan Raza"
            assert company[9] == "Founder & CEO"
            fixed = connection.execute(
                text(
                    "SELECT price_cents, is_quote_based FROM company_packages "
                    "WHERE code = 'custom-web-app-build'"
                )
            ).one()
            quote = connection.execute(
                text(
                    "SELECT price_cents, is_quote_based FROM company_packages "
                    "WHERE code = 'custom-3d-production'"
                )
            ).one()
            assert fixed[0] == 299900 and not bool(fixed[1])
            assert quote[0] is None and bool(quote[1])
    finally:
        migration_engine.dispose()


def test_existing_database_is_stamped_without_data_loss(tmp_path):
    database_file = tmp_path / "existing.db"
    url = f"sqlite:///{database_file.as_posix()}"
    existing_engine = create_engine(url)
    Base.metadata.create_all(existing_engine)
    Session = sessionmaker(bind=existing_engine)
    with Session() as session:
        company = Company(name="Existing Co", slug="existing-co", status="active")
        session.add(company)
        session.commit()
        company_id = company.id

    config = _alembic_config(url)
    command.stamp(config, "head")
    command.upgrade(config, "head")  # no-op: already at head

    with Session() as session:
        preserved = session.get(Company, company_id)
        assert preserved is not None
        assert preserved.slug == "existing-co"
        assert session.execute(text("SELECT COUNT(*) FROM companies")).scalar() == 1
        assert revision_status(session) == REVISION_OK
    existing_engine.dispose()


# ---------------------------------------------------------------------------
# Schema revision verification (AUD-01)
# ---------------------------------------------------------------------------


def _set_revision(session, revision: str | None) -> None:
    session.execute(
        text("CREATE TABLE IF NOT EXISTS alembic_version (version_num VARCHAR(32) NOT NULL)")
    )
    session.execute(text("DELETE FROM alembic_version"))
    if revision is not None:
        session.execute(
            text("INSERT INTO alembic_version (version_num) VALUES (:rev)"),
            {"rev": revision},
        )
    session.commit()


def test_production_schema_auto_creation_is_disabled():
    assert schema_auto_creation_allowed("development") is True
    assert schema_auto_creation_allowed("test") is True
    assert schema_auto_creation_allowed("production") is False
    assert schema_auto_creation_allowed("PRODUCTION ") is False


def test_revision_status_detects_missing_outdated_and_unexpected(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'revision.db').as_posix()}"
    revision_engine = create_engine(url)
    Session = sessionmaker(bind=revision_engine)
    head = expected_head()
    assert head
    assert head in known_revisions()
    try:
        with Session() as session:
            # No alembic_version table at all.
            assert revision_status(session) == REVISION_MISSING_HISTORY
            # The failed lookup must not poison the session for later checks.
            _set_revision(session, head)
            assert revision_status(session) == REVISION_OK
            _set_revision(session, "deadbeefdead")
            assert revision_status(session) == REVISION_UNEXPECTED
            # An older (ancestor) revision is "outdated", not "unexpected".
            monkeypatch.setattr(
                "app.schema_revision.known_revisions",
                lambda: frozenset({head, "older-revision"}),
            )
            _set_revision(session, "older-revision")
            assert revision_status(session) == REVISION_OUTDATED
            # Multiple recorded heads are unexpected.
            session.execute(
                text("INSERT INTO alembic_version (version_num) VALUES ('second')")
            )
            session.commit()
            assert revision_status(session) == REVISION_UNEXPECTED
    finally:
        revision_engine.dispose()


def test_readiness_enforces_schema_revision_in_production(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'ready.db').as_posix()}"
    ready_engine = create_engine(url)
    Session = sessionmaker(bind=ready_engine)

    def override_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    monkeypatch.setattr(settings, "app_env", "production")
    try:
        # Database reachable but no migration history -> not ready.
        response = client.get("/health/ready")
        assert response.status_code == 503
        assert response.json() == {"status": "not_ready", "schema_status": "not_current"}
        assert expected_head() not in response.text

        with Session() as session:
            _set_revision(session, expected_head())
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"

        with Session() as session:
            _set_revision(session, "unknown-revision")
        outdated = client.get("/health/ready")
        assert outdated.status_code == 503
        assert "unknown-revision" not in outdated.text

        # Liveness stays independent of database/schema state.
        assert client.get("/health/live").status_code == 200
    finally:
        app.dependency_overrides.pop(get_db, None)
        ready_engine.dispose()


def test_deploy_env_examples_are_type_valid_and_secure():
    repo_root = Path(__file__).resolve().parents[2]

    def parse_env(path: Path) -> dict[str, str]:
        values: dict[str, str] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            cleaned = line.strip()
            if not cleaned or cleaned.startswith("#") or "=" not in cleaned:
                continue
            key, value = cleaned.split("=", 1)
            values[key.strip()] = value.strip()
        return values

    production_values = parse_env(repo_root / "deploy" / ".env.example")
    assert production_values["APP_ENV"] == "production"
    assert production_values["COOKIE_SECURE"].lower() == "true"
    for placeholder in (
        "POSTGRES_PASSWORD",
        "JWT_SECRET",
        "INTEGRATION_ENCRYPTION_KEY",
        "API_KEY",
        "N8N_WEBHOOK_SECRET",
    ):
        assert production_values[placeholder].startswith("replace_with"), placeholder

    # Env-file keys are upper-case; Settings field names are lower-case.
    production_settings = Settings(
        _env_file=None, **{key.lower(): value for key, value in production_values.items()}
    )
    assert production_settings.is_production()
    assert production_settings.security_configuration_problems() == []
    assert production_settings.allowed_origins()
    assert "*" not in production_settings.allowed_origins()

    development_values = parse_env(repo_root / "deploy" / ".env.development.example")
    development_settings = Settings(
        _env_file=None, **{key.lower(): value for key, value in development_values.items()}
    )
    assert development_settings.app_env == "development"
    assert development_settings.cookie_secure is False
    assert development_settings.is_production() is False
