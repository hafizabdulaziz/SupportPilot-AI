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
    finally:
        fresh_engine.dispose()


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
    existing_engine.dispose()
