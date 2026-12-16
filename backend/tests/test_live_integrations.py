"""AUD-09: live integration checks for Ollama, n8n and outbound webhooks.

Outbound delivery is verified against an ephemeral loopback HTTP receiver on
every run (real sockets, real HMAC verification, no external network).

Ollama and n8n live checks are opt-in and never download models or contact
external services:

* ``SUPPORTPILOT_TEST_OLLAMA_URL`` (and ``SUPPORTPILOT_TEST_OLLAMA_MODEL``)
* ``SUPPORTPILOT_TEST_N8N_WEBHOOK_URL`` and
  ``SUPPORTPILOT_TEST_N8N_WEBHOOK_SECRET``

``scripts/run_live_integration_tests.py`` provisions a disposable local n8n
container and runs these checks against an existing local Ollama runtime.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

import pytest
from pydantic import ValidationError

from app import n8n_client
from app.config import settings
from app.integrations.providers import (
    IntegrationContext,
    OllamaLocalConfig,
    OllamaLocalProvider,
    OutboundWebhookConfig,
    OutboundWebhookProvider,
    validate_allowlisted_webhook_url,
)

OLLAMA_URL = os.getenv("SUPPORTPILOT_TEST_OLLAMA_URL", "").strip()
OLLAMA_MODEL = os.getenv("SUPPORTPILOT_TEST_OLLAMA_MODEL", "").strip()
N8N_URL = os.getenv("SUPPORTPILOT_TEST_N8N_WEBHOOK_URL", "").strip()
N8N_SECRET = os.getenv("SUPPORTPILOT_TEST_N8N_WEBHOOK_SECRET", "").strip()
N8N_HEADER = (
    os.getenv("SUPPORTPILOT_TEST_N8N_WEBHOOK_HEADER", "").strip()
    or "X-SupportPilot-Webhook-Secret"
)


class _ReceiverServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.received: List[Dict[str, Any]] = []
        self.response_status = 202
        self.redirect_to = ""
        self.sleep_seconds = 0.0
        self.get_sleep_seconds = 0.0
        self.get_status = 200
        self.drop_connections = False


class _ReceiverHandler(BaseHTTPRequestHandler):
    server: _ReceiverServer

    def do_POST(self):  # noqa: N802 - stdlib naming
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length) if length else b""
        self.server.received.append(
            {
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": body,
            }
        )
        if self.server.drop_connections:
            self.close_connection = True
            return
        if self.server.sleep_seconds:
            time.sleep(self.server.sleep_seconds)
        if self.server.redirect_to:
            self.send_response(302)
            self.send_header("Location", self.server.redirect_to)
            self.end_headers()
            return
        payload = b'{"ok":true}'
        try:
            self.send_response(self.server.response_status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return

    def do_GET(self):  # noqa: N802 - stdlib naming
        self.server.received.append(
            {
                "method": "GET",
                "path": self.path,
                "headers": {k.lower(): v for k, v in self.headers.items()},
                "body": b"",
            }
        )
        if self.server.drop_connections:
            self.close_connection = True
            return
        if self.server.get_sleep_seconds:
            time.sleep(self.server.get_sleep_seconds)
        payload = b'{"models":[]}'
        try:
            self.send_response(self.server.get_status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            return

    def log_message(self, format, *args):  # noqa: A002 - silence test server
        return


@pytest.fixture()
def receiver():
    server = _ReceiverServer(("127.0.0.1", 0), _ReceiverHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _receiver_url(server: _ReceiverServer) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}/hook"


def test_outbound_webhook_live_signed_delivery_and_replay_details(monkeypatch, receiver, caplog):
    secret = "live-test-signing-secret-0123456789"
    url = _receiver_url(receiver)
    host = f"127.0.0.1:{receiver.server_address[1]}"
    monkeypatch.setattr(settings, "integration_webhook_allowed_hosts", host)
    monkeypatch.setattr(settings, "integration_webhook_timeout_seconds", 3.0)

    config = OutboundWebhookConfig(endpoint_url=url)
    context = IntegrationContext(
        company_id=7,
        user_id=11,
        request_id="live-request-123",
        config=config,
        secret=secret,
    )
    with caplog.at_level(logging.DEBUG):
        outcome = OutboundWebhookProvider().test_connection(context)

    assert outcome.connected is True
    assert len(receiver.received) == 1
    request = receiver.received[0]
    assert request["path"] == "/hook"
    assert request["headers"]["content-type"] == "application/json"
    assert request["headers"]["x-supportpilot-event"] == "integration.test"
    assert request["headers"]["x-supportpilot-idempotency-key"] == "test-live-request-123"
    assert request["headers"]["x-supportpilot-request-id"] == "live-request-123"
    timestamp = request["headers"]["x-supportpilot-timestamp"]
    assert abs(int(timestamp) - int(time.time())) < 60

    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        timestamp.encode("ascii") + b"." + request["body"],
        hashlib.sha256,
    ).hexdigest()
    assert request["headers"]["x-supportpilot-signature"] == expected

    body = json.loads(request["body"].decode("utf-8"))
    assert body["event_type"] == "integration.test"
    assert body["correlation_id"] == "live-request-123"
    assert secret not in request["body"].decode("utf-8")
    assert all(secret not in value for value in request["headers"].values())
    assert secret not in caplog.text


def test_outbound_webhook_live_no_redirect_and_rejection(monkeypatch, receiver):
    secret = "live-test-signing-secret-0123456789"
    url = _receiver_url(receiver)
    host = f"127.0.0.1:{receiver.server_address[1]}"
    monkeypatch.setattr(settings, "integration_webhook_allowed_hosts", host)
    monkeypatch.setattr(settings, "integration_webhook_timeout_seconds", 3.0)
    provider = OutboundWebhookProvider()
    context = IntegrationContext(
        company_id=1,
        user_id=2,
        request_id="live-redirect-test",
        config=OutboundWebhookConfig(endpoint_url=url),
        secret=secret,
    )

    receiver.redirect_to = f"http://127.0.0.1:{receiver.server_address[1]}/elsewhere"
    redirected = provider.test_connection(context)
    assert redirected.connected is False
    assert redirected.error_code == "webhook_rejected"
    # allow_redirects=False: the redirect target was never requested.
    assert [entry["path"] for entry in receiver.received] == ["/hook"]

    receiver.redirect_to = ""
    receiver.response_status = 500
    rejected = provider.test_connection(context)
    assert rejected.connected is False
    assert rejected.error_code == "webhook_rejected"


def test_outbound_webhook_live_timeout(monkeypatch, receiver):
    secret = "live-test-signing-secret-0123456789"
    url = _receiver_url(receiver)
    host = f"127.0.0.1:{receiver.server_address[1]}"
    monkeypatch.setattr(settings, "integration_webhook_allowed_hosts", host)
    monkeypatch.setattr(settings, "integration_webhook_timeout_seconds", 1.0)
    receiver.sleep_seconds = 1.35

    outcome = OutboundWebhookProvider().test_connection(
        IntegrationContext(
            company_id=1,
            user_id=2,
            request_id="live-timeout-test",
            config=OutboundWebhookConfig(endpoint_url=url),
            secret=secret,
        )
    )
    assert outcome.connected is False
    assert outcome.error_code == "webhook_timeout"


def test_outbound_webhook_live_allowlist_rejects_other_hosts(monkeypatch, receiver):
    host = f"127.0.0.1:{receiver.server_address[1]}"
    monkeypatch.setattr(settings, "integration_webhook_allowed_hosts", host)
    assert (
        validate_allowlisted_webhook_url(_receiver_url(receiver), require_allowed=True)
        == _receiver_url(receiver)
    )
    with pytest.raises(ValueError):
        validate_allowlisted_webhook_url("http://127.0.0.2/hook", require_allowed=True)
    with pytest.raises(ValidationError):
        OutboundWebhookConfig(endpoint_url="http://127.0.0.2/hook")
    # Credentials and query strings stay rejected.
    with pytest.raises(ValidationError):
        OutboundWebhookConfig(endpoint_url=f"http://u:p@{host}/hook")
    with pytest.raises(ValidationError):
        OutboundWebhookConfig(endpoint_url=_receiver_url(receiver) + "?next=x")


@pytest.mark.skipif(not OLLAMA_URL, reason="set SUPPORTPILOT_TEST_OLLAMA_URL for live Ollama check")
def test_ollama_live_provider_connectivity_and_model_inventory(monkeypatch):
    model = OLLAMA_MODEL
    if not model:
        # Discover an already-installed model from the live runtime; never pull.
        import requests

        response = requests.get(f"{OLLAMA_URL.rstrip('/')}/api/tags", timeout=5)
        response.raise_for_status()
        models = response.json().get("models") or []
        if not models:
            pytest.skip("local Ollama has no installed models; not downloading one")
        model = models[0].get("name") or models[0].get("model")

    monkeypatch.setattr(settings, "ollama_base_url", OLLAMA_URL)
    monkeypatch.setattr(settings, "embedding_timeout_seconds", 5.0)
    provider = OllamaLocalProvider()

    connected = provider.test_connection(
        IntegrationContext(
            company_id=1,
            user_id=2,
            request_id="live-ollama",
            config=OllamaLocalConfig(model=model),
        )
    )
    assert connected.connected is True, connected

    missing = provider.test_connection(
        IntegrationContext(
            company_id=1,
            user_id=2,
            request_id="live-ollama-missing",
            config=OllamaLocalConfig(model="supportpilot-model-not-installed"),
        )
    )
    assert missing.connected is False
    assert missing.error_code == "ollama_model_missing"


@pytest.mark.skipif(
    not (N8N_URL and N8N_SECRET),
    reason="set SUPPORTPILOT_TEST_N8N_WEBHOOK_URL/SECRET for live n8n check",
)
def test_n8n_live_webhook_boundary_and_secret_rejection(monkeypatch, caplog):
    monkeypatch.setattr(settings, "n8n_webhook_url", N8N_URL)
    monkeypatch.setattr(settings, "n8n_webhook_header_name", N8N_HEADER)
    monkeypatch.setattr(settings, "n8n_webhook_secret", N8N_SECRET)
    monkeypatch.setattr(settings, "n8n_timeout_seconds", 15)

    # Client-supplied context values must be overwritten by trusted arguments.
    payload = {
        "category": "general_support",
        "customer_message": "Live connectivity check.",
        "company_id": 999999,
        "user_id": 999999,
        "request_id": "spoofed",
    }
    with caplog.at_level(logging.INFO):
        data = n8n_client.invoke_support_workflow(
            payload,
            company_id=42,
            user_id=7,
            request_id="live-n8n-request",
        )
    assert data["ok"] is True
    assert data["header_ok"] is True
    assert data["company_id"] == 42
    assert data["user_id"] == 7
    assert data["request_id"] == "live-n8n-request"
    assert N8N_SECRET not in json.dumps(data)
    assert N8N_SECRET not in caplog.text
    assert "live-n8n-request" in caplog.text

    # The live webhook must reject a wrong shared header secret.
    monkeypatch.setattr(settings, "n8n_webhook_secret", "wrong-live-secret")
    with pytest.raises(n8n_client.N8NUnavailableError) as excinfo:
        n8n_client.invoke_support_workflow(
            payload,
            company_id=42,
            user_id=7,
            request_id="live-n8n-wrong-secret",
        )
    assert "wrong-live-secret" not in str(excinfo.value)


@pytest.mark.skipif(
    not (N8N_URL and N8N_SECRET),
    reason="set SUPPORTPILOT_TEST_N8N_WEBHOOK_URL/SECRET for live n8n check",
)
def test_n8n_live_error_handling_and_timeout_do_not_leak_secret(
    monkeypatch, receiver, caplog
):
    monkeypatch.setattr(settings, "n8n_webhook_header_name", N8N_HEADER)
    monkeypatch.setattr(settings, "n8n_webhook_secret", N8N_SECRET)
    payload = {"customer_message": "Live error handling check."}

    # A missing path on the real disposable n8n workflow must fail safely.
    missing_url = N8N_URL.rsplit("/", 1)[0] + "/supportpilot-live-test-missing"
    monkeypatch.setattr(settings, "n8n_webhook_url", missing_url)
    monkeypatch.setattr(settings, "n8n_timeout_seconds", 15)
    with caplog.at_level(logging.INFO):
        with pytest.raises(n8n_client.N8NUnavailableError) as excinfo:
            n8n_client.invoke_support_workflow(
                payload,
                company_id=42,
                user_id=7,
                request_id="live-n8n-missing-path",
            )
    assert N8N_SECRET not in str(excinfo.value)
    assert N8N_SECRET not in caplog.text

    # Real socket timeout through the same n8n boundary (slow local receiver).
    caplog.clear()
    monkeypatch.setattr(settings, "n8n_webhook_url", _receiver_url(receiver))
    monkeypatch.setattr(settings, "n8n_timeout_seconds", 1)
    receiver.sleep_seconds = 1.35
    with caplog.at_level(logging.INFO):
        with pytest.raises(n8n_client.N8NTimeoutError) as excinfo:
            n8n_client.invoke_support_workflow(
                payload,
                company_id=42,
                user_id=7,
                request_id="live-n8n-timeout",
            )
    assert N8N_SECRET not in str(excinfo.value)
    assert N8N_SECRET not in caplog.text
    assert receiver.received[-1]["headers"][N8N_HEADER.lower()] == N8N_SECRET


@pytest.mark.skipif(
    not OLLAMA_URL, reason="set SUPPORTPILOT_TEST_OLLAMA_URL for live Ollama check"
)
def test_ollama_live_fixed_url_and_failure_handling(monkeypatch, receiver):
    # Extra user-supplied config cannot override the fixed server-side URL.
    with pytest.raises(ValidationError):
        OllamaLocalConfig(
            model="llama3.2:3b", base_url="http://127.0.0.1:9/api/tags"
        )

    provider = OllamaLocalProvider()
    context = IntegrationContext(
        company_id=1,
        user_id=2,
        request_id="live-ollama-failure",
        config=OllamaLocalConfig(model="llama3.2:3b"),
    )

    # A slow real loopback HTTP server exercises the provider timeout mapping.
    receiver_port = receiver.server_address[1]
    monkeypatch.setattr(
        settings, "ollama_base_url", f"http://127.0.0.1:{receiver_port}"
    )
    monkeypatch.setattr(settings, "embedding_timeout_seconds", 1.0)
    receiver.get_sleep_seconds = 1.35
    timed = provider.test_connection(context)
    assert timed.connected is False
    assert timed.error_code == "ollama_timeout"
    assert receiver.received[-1]["method"] == "GET"
    assert receiver.received[-1]["path"] == "/api/tags"

    # A non-success HTTP status from a reachable local runtime maps to
    # ollama_unavailable (no credentials or URL contents are exposed).
    receiver.get_sleep_seconds = 0.0
    receiver.get_status = 503
    unavailable = provider.test_connection(context)
    assert unavailable.connected is False
    assert unavailable.error_code == "ollama_unavailable"
    assert "127.0.0.1" not in unavailable.message


def test_outbound_webhook_live_unavailable_and_no_hidden_retry(
    monkeypatch, receiver, caplog
):
    secret = "live-test-signing-secret-0123456789"
    url = _receiver_url(receiver)
    host = f"127.0.0.1:{receiver.server_address[1]}"
    monkeypatch.setattr(settings, "integration_webhook_allowed_hosts", host)
    monkeypatch.setattr(settings, "integration_webhook_timeout_seconds", 2.0)
    provider = OutboundWebhookProvider()

    # A dropped connection is classified as unavailable without leaking details.
    receiver.drop_connections = True
    with caplog.at_level(logging.WARNING):
        unavailable = provider.test_connection(
            IntegrationContext(
                company_id=1,
                user_id=2,
                request_id="live-unavailable",
                config=OutboundWebhookConfig(endpoint_url=url),
                secret=secret,
            )
        )
    assert unavailable.connected is False
    assert unavailable.error_code == "webhook_unavailable"
    assert secret not in caplog.text
    assert host not in caplog.text
    receiver.drop_connections = False

    # A rejected delivery is attempted exactly once (no implicit transport retry).
    receiver.response_status = 500
    before = len(receiver.received)
    rejected = provider.test_connection(
        IntegrationContext(
            company_id=1,
            user_id=2,
            request_id="live-single-attempt",
            config=OutboundWebhookConfig(endpoint_url=url),
            secret=secret,
        )
    )
    assert rejected.connected is False
    assert rejected.error_code == "webhook_rejected"
    assert len(receiver.received) - before == 1
