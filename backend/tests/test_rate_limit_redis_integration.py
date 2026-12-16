"""AUD-08: live shared-Redis rate-limit verification.

Run only against a disposable local Redis instance::

    $env:SUPPORTPILOT_TEST_REDIS_URL = "redis://127.0.0.1:56379/0"
    python -m pytest tests/test_rate_limit_redis_integration.py -q

The tests never flush a Redis database. Every test uses a unique rate-limit key
and deletes only the keys it created.
"""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from limits.errors import StorageError
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.limiter import build_limiter

REDIS_URL = os.getenv("SUPPORTPILOT_TEST_REDIS_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not REDIS_URL,
    reason="set SUPPORTPILOT_TEST_REDIS_URL to a disposable local Redis to run",
)


def _key_func(request: Request) -> str:
    return request.headers.get("x-test-rate-limit-key", "unknown")


def _make_app(limiter, limit: str) -> FastAPI:
    app = FastAPI()
    app.state.limiter = limiter

    @app.get("/probe")
    @limiter.limit(limit)
    def probe(request: Request):
        return {"ok": True}

    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    @app.exception_handler(StorageError)
    async def storage_unavailable(request: Request, exc: StorageError):
        return JSONResponse(
            status_code=503,
            content={"detail": "Rate limiting service temporarily unavailable."},
        )

    return app


def _redis_client():
    redis = pytest.importorskip("redis")
    client = redis.Redis.from_url(REDIS_URL, decode_responses=True)
    client.ping()
    return client


def _test_keys(client, unique_key: str):
    return [key for key in client.scan_iter(match=f"*{unique_key}*")]


def _cleanup(client, unique_key: str) -> None:
    keys = _test_keys(client, unique_key)
    if keys:
        client.delete(*keys)


def _dead_redis_url() -> str:
    """Reserve and release a local port so a connection is refused quickly."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return f"redis://127.0.0.1:{port}/0"


def test_shared_counter_is_visible_across_independent_limiter_instances():
    client = _redis_client()
    unique = f"audit-shared-{uuid.uuid4().hex}"
    try:
        limiter_one = build_limiter(storage_uri=REDIS_URL, key_func=_key_func)
        limiter_two = build_limiter(storage_uri=REDIS_URL, key_func=_key_func)
        app_one = TestClient(_make_app(limiter_one, "2/minute"))
        app_two = TestClient(_make_app(limiter_two, "2/minute"))
        headers = {"x-test-rate-limit-key": unique}

        assert app_one.get("/probe", headers=headers).status_code == 200
        assert app_two.get("/probe", headers=headers).status_code == 200
        # The second instance sees the first instance's count in Redis.
        assert app_one.get("/probe", headers=headers).status_code == 429

        keys = _test_keys(client, unique)
        assert keys, "expected Redis rate-limit keys for the test key"
        assert all(client.ttl(key) > 0 for key in keys)
    finally:
        _cleanup(client, unique)
        client.close()


def test_limit_expires_and_redis_keys_are_cleaned_up():
    client = _redis_client()
    unique = f"audit-expiry-{uuid.uuid4().hex}"
    try:
        limiter = build_limiter(storage_uri=REDIS_URL, key_func=_key_func)
        app = TestClient(_make_app(limiter, "1/second"))
        headers = {"x-test-rate-limit-key": unique}

        assert app.get("/probe", headers=headers).status_code == 200
        assert app.get("/probe", headers=headers).status_code == 429
        keys = _test_keys(client, unique)
        assert keys
        assert any(client.ttl(key) >= 0 for key in keys)

        time.sleep(1.4)
        # The fixed window has elapsed; the key expires and the limit resets.
        assert not _test_keys(client, unique)
        assert app.get("/probe", headers=headers).status_code == 200
    finally:
        _cleanup(client, unique)
        client.close()


def test_unavailable_redis_fails_closed_without_leaking_configuration(caplog):
    unique = f"audit-fail-closed-{uuid.uuid4().hex}"
    dead_url = _dead_redis_url()
    secret_url = dead_url.replace("redis://", "redis://user:super-secret@")
    limiter = build_limiter(
        storage_uri=secret_url,
        key_func=_key_func,
        in_memory_fallback_enabled=False,
    )
    app = TestClient(
        _make_app(limiter, "2/minute"),
        raise_server_exceptions=False,
    )
    with caplog.at_level(logging.ERROR):
        response = app.get("/probe", headers={"x-test-rate-limit-key": unique})
    assert response.status_code == 503
    assert response.json() == {
        "detail": "Rate limiting service temporarily unavailable."
    }
    assert "super-secret" not in response.text
    assert "super-secret" not in caplog.text
    assert dead_url not in caplog.text


def _run_independent_worker(key: str) -> int:
    """Run one limiter request in a fresh Python process (its own memory)."""
    backend_root = Path(__file__).resolve().parents[1]
    script = """
import os
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from app.limiter import build_limiter

def key_func(request):
    return request.headers.get("x-test-rate-limit-key", "unknown")

limiter = build_limiter(
    storage_uri=os.environ["TEST_REDIS_URI"], key_func=key_func
)
app = FastAPI()
app.state.limiter = limiter

@app.get("/probe")
@limiter.limit("2/minute")
def probe(request: Request):
    return {"ok": True}

app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
client = TestClient(app)
response = client.get(
    "/probe", headers={"x-test-rate-limit-key": os.environ["TEST_RATE_LIMIT_KEY"]}
)
print(response.status_code)
"""
    env = os.environ.copy()
    env["TEST_REDIS_URI"] = REDIS_URL
    env["TEST_RATE_LIMIT_KEY"] = key
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        str(backend_root) + (os.pathsep + existing if existing else "")
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(backend_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert completed.returncode == 0, completed.stderr[-500:]
    return int(completed.stdout.strip().splitlines()[-1])


def test_shared_counter_is_enforced_across_separate_python_processes():
    client = _redis_client()
    unique = f"audit-process-{uuid.uuid4().hex}"
    try:
        statuses = [_run_independent_worker(unique) for _ in range(3)]
        assert statuses == [200, 200, 429]

        keys = _test_keys(client, unique)
        assert keys
        assert all(client.ttl(key) > 0 for key in keys)
    finally:
        _cleanup(client, unique)
        client.close()


def test_development_fallback_is_explicit_and_bounded():
    unique = f"audit-fallback-{uuid.uuid4().hex}"
    limiter = build_limiter(
        storage_uri=_dead_redis_url(),
        key_func=_key_func,
        in_memory_fallback_enabled=True,
    )
    app = TestClient(
        _make_app(limiter, "2/minute"),
        raise_server_exceptions=False,
    )
    headers = {"x-test-rate-limit-key": unique}

    assert app.get("/probe", headers=headers).status_code == 200
    assert app.get("/probe", headers=headers).status_code == 200
    assert app.get("/probe", headers=headers).status_code == 429
