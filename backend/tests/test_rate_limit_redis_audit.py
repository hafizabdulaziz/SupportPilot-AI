"""AUD-08: rate-limit configuration and shared-storage policy tests.

The live Redis round-trip tests live in ``test_rate_limit_redis_integration.py``
and only run when ``SUPPORTPILOT_TEST_REDIS_URL`` points at a disposable local
Redis instance.
"""

from __future__ import annotations

import pytest

from app.config import Settings, settings
from app.limiter import build_limiter, in_memory_fallback_allowed


def _settings(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_shared_storage_can_be_required_without_leaking_uri_values():
    required = _settings(
        app_env="production",
        rate_limit_storage_uri="",
        rate_limit_require_shared_storage=True,
    )
    problems = required.rate_limit_storage_problems()
    assert any("RATE_LIMIT_STORAGE_URI is required" in item for item in problems)

    # A configured URI may contain credentials; problems must never echo it.
    uri = "redis://user:super-secret-password@127.0.0.1:6379/0"
    configured = _settings(
        app_env="production",
        rate_limit_storage_uri=uri,
        rate_limit_require_shared_storage=True,
    )
    assert configured.rate_limit_storage_problems() == []
    joined = "; ".join(configured.security_configuration_problems())
    assert "super-secret-password" not in joined
    assert "127.0.0.1" not in joined


def test_invalid_or_non_shared_storage_is_rejected_safely():
    invalid = _settings(rate_limit_storage_uri="ftp://user:password@example.test/0")
    problems = invalid.rate_limit_storage_problems()
    assert problems
    assert "password" not in "; ".join(problems)

    missing_host = _settings(rate_limit_storage_uri="redis:///0")
    assert any("missing a host" in item for item in missing_host.rate_limit_storage_problems())

    required_memory = _settings(
        app_env="production",
        rate_limit_storage_uri="memory://",
        rate_limit_require_shared_storage=True,
    )
    assert any(
        "Redis/Valkey" in item for item in required_memory.rate_limit_storage_problems()
    )


def test_production_memory_uri_warns_and_required_store_fails_startup(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "rate_limit_storage_uri", "memory://")
    monkeypatch.setattr(settings, "rate_limit_require_shared_storage", False)
    warnings = settings.production_warnings()
    assert any("in-memory storage" in item for item in warnings)

    monkeypatch.setattr(settings, "rate_limit_require_shared_storage", True)
    problems = settings.security_configuration_problems()
    assert any("RATE_LIMIT_REQUIRE_SHARED_STORAGE" in item for item in problems)


def test_limiter_rejects_unsupported_scheme_without_echoing_uri():
    with pytest.raises(ValueError) as excinfo:
        build_limiter(storage_uri="ftp://user:password@example.test/0")
    message = str(excinfo.value)
    assert "password" not in message
    assert "example.test" not in message


def test_fallback_policy_is_explicit_and_never_silent_in_production(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "rate_limit_require_shared_storage", False)
    monkeypatch.setattr(settings, "rate_limit_in_memory_fallback", True)
    assert in_memory_fallback_allowed("redis://127.0.0.1:6379/0") is True

    monkeypatch.setattr(settings, "rate_limit_require_shared_storage", True)
    assert in_memory_fallback_allowed("redis://127.0.0.1:6379/0") is False

    monkeypatch.setattr(settings, "rate_limit_require_shared_storage", False)
    monkeypatch.setattr(settings, "app_env", "production")
    assert in_memory_fallback_allowed("redis://127.0.0.1:6379/0") is False

    monkeypatch.setattr(settings, "rate_limit_in_memory_fallback", False)
    monkeypatch.setattr(settings, "app_env", "development")
    assert in_memory_fallback_allowed("redis://127.0.0.1:6379/0") is False


def test_build_limiter_uses_configured_fallback_setting(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "test")
    monkeypatch.setattr(settings, "rate_limit_require_shared_storage", False)
    monkeypatch.setattr(settings, "rate_limit_in_memory_fallback", False)

    limiter = build_limiter(storage_uri="redis://127.0.0.1:6379/0")
    assert limiter._in_memory_fallback_enabled is False


def test_malformed_storage_uri_is_rejected_without_leaking_credentials():
    uri = "redis://user:super-secret-password@127.0.0.1:notaport/0"
    invalid = _settings(rate_limit_storage_uri=uri)
    problems = invalid.rate_limit_storage_problems()
    assert any("malformed" in item for item in problems)
    assert "super-secret-password" not in "; ".join(problems)

    with pytest.raises(ValueError) as excinfo:
        build_limiter(storage_uri=uri)
    message = str(excinfo.value)
    assert "super-secret-password" not in message
    assert "notaport" not in message

    broken_ipv6 = _settings(rate_limit_storage_uri="redis://[::1/0")
    assert any(
        "malformed" in item for item in broken_ipv6.rate_limit_storage_problems()
    )
