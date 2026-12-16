"""Run AUD-09 live integration tests without touching persistent services.

What it does:

* Runs the always-on loopback outbound-webhook tests (real local HTTP server).
* If a local Ollama runtime is reachable (default ``http://127.0.0.1:11434``),
  enables the live Ollama connectivity tests. It never pulls a model.
* Starts a fresh, uniquely named disposable n8n container (local image only),
  imports an isolated test webhook workflow into that container's own SQLite
  state, runs the live n8n boundary test, and removes only that container on
  exit. No existing container, workflow or volume is read or modified.

Usage (from backend/)::

    python scripts/run_live_integration_tests.py -q

Existing ``SUPPORTPILOT_TEST_*`` environment overrides are respected.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
N8N_IMAGE = os.environ.get("SUPPORTPILOT_TEST_N8N_IMAGE", "n8nio/n8n:latest")
N8N_HEADER = "X-SupportPilot-Webhook-Secret"
N8N_PATH = "supportpilot-live-test"


def _http_status(url: str, *, timeout: float = 2.0) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return int(exc.code)
    except Exception:
        return 0


def _detect_ollama(env: dict[str, str]) -> None:
    if env.get("SUPPORTPILOT_TEST_OLLAMA_URL"):
        return
    candidate = "http://127.0.0.1:11434"
    if _http_status(f"{candidate}/api/tags") == 200:
        env["SUPPORTPILOT_TEST_OLLAMA_URL"] = candidate
    else:
        print(
            "Live Ollama not reachable at local default; Ollama live checks will be skipped.",
            flush=True,
        )


def _workflow_payload(secret: str) -> dict:
    js_code = (
        "const item = $input.first().json;\n"
        "const headers = item.headers || {};\n"
        "const body = item.body || {};\n"
        f"if (headers['{N8N_HEADER.lower()}'] !== {json.dumps(secret)}) {{\n"
        "  throw new Error('unauthorized');\n"
        "}\n"
        "return { json: {\n"
        "  ok: true,\n"
        "  header_ok: true,\n"
        "  company_id: body.company_id,\n"
        "  user_id: body.user_id,\n"
        "  request_id: body.request_id\n"
        "} };\n"
    )
    return {
        "name": "SupportPilot Disposable Live Test",
        "active": True,
        "settings": {"executionOrder": "v1"},
        "nodes": [
            {
                "parameters": {
                    "httpMethod": "POST",
                    "path": N8N_PATH,
                    "responseMode": "responseNode",
                    "options": {},
                },
                "type": "n8n-nodes-base.webhook",
                "typeVersion": 2.2,
                "position": [0, 0],
                "id": str(uuid.uuid4()),
                "name": "Webhook",
                "webhookId": str(uuid.uuid4()),
            },
            {
                "parameters": {"jsCode": js_code},
                "type": "n8n-nodes-base.code",
                "typeVersion": 2,
                "position": [220, 0],
                "id": str(uuid.uuid4()),
                "name": "Verify Header",
            },
            {
                "parameters": {
                    "respondWith": "json",
                    "responseBody": (
                        "={{ {ok: $json.ok, header_ok: $json.header_ok, "
                        "company_id: $json.company_id, user_id: $json.user_id, "
                        "request_id: $json.request_id} }}"
                    ),
                    "options": {},
                },
                "type": "n8n-nodes-base.respondToWebhook",
                "typeVersion": 1.5,
                "position": [440, 0],
                "id": str(uuid.uuid4()),
                "name": "Respond to Webhook",
            },
        ],
        "connections": {
            "Webhook": {
                "main": [[{"node": "Verify Header", "type": "main", "index": 0}]]
            },
            "Verify Header": {
                "main": [[{"node": "Respond to Webhook", "type": "main", "index": 0}]]
            },
        },
    }


def _docker(args: list[str], *, check: bool = True, input_text: str | None = None):
    return subprocess.run(
        ["docker", *args],
        check=check,
        capture_output=True,
        text=True,
        input=input_text,
    )


def _mapped_port(container_name: str) -> int:
    result = _docker(["port", container_name, "5678/tcp"])
    line = (result.stdout or "").strip().splitlines()[0]
    return int(line.rsplit(":", 1)[1])


def _start_disposable_n8n() -> tuple[str, str, str]:
    image_check = _docker(["image", "inspect", N8N_IMAGE], check=False)
    if image_check.returncode != 0:
        raise RuntimeError(
            f"Local Docker image {N8N_IMAGE!r} is unavailable; not pulling automatically."
        )
    container_name = f"supportpilot-test-n8n-{uuid.uuid4().hex[:10]}"
    secret = secrets.token_urlsafe(24)
    encryption_key = secrets.token_hex(24)
    workflow_b64 = base64.b64encode(
        json.dumps(_workflow_payload(secret)).encode("utf-8")
    ).decode("ascii")
    shell_command = (
        'printf %s "$LIVE_WORKFLOW_B64" | base64 -d > /tmp/supportpilot-live-workflow.json '
        "&& n8n import:workflow --input=/tmp/supportpilot-live-workflow.json "
        "&& WF_ID=$(n8n list:workflow --onlyId 2>/dev/null | tail -n 1) "
        "&& n8n publish:workflow --id=$WF_ID "
        "&& n8n start"
    )
    try:
        _docker(
            [
                "run",
                "-d",
                "--name",
                container_name,
                "-e",
                f"N8N_ENCRYPTION_KEY={encryption_key}",
                "-e",
                "N8N_DIAGNOSTICS_ENABLED=false",
                "-e",
                "N8N_VERSION_NOTIFICATIONS_ENABLED=false",
                "-e",
                "N8N_TEMPLATES_ENABLED=false",
                "-e",
                "N8N_SECURE_COOKIE=false",
                "-e",
                f"LIVE_WORKFLOW_B64={workflow_b64}",
                "-p",
                "127.0.0.1::5678",
                "--entrypoint",
                "sh",
                N8N_IMAGE,
                "-c",
                shell_command,
            ]
        )
        port = _mapped_port(container_name)
        health_url = f"http://127.0.0.1:{port}/healthz"
        # First-run n8n import/startup can be slow on loaded machines.
        deadline = time.monotonic() + 240.0
        while time.monotonic() < deadline:
            if _http_status(health_url, timeout=2.0) == 200:
                break
            state = _docker(
                ["inspect", "-f", "{{.State.Running}}", container_name],
                check=False,
            )
            if state.returncode != 0 or state.stdout.strip() != "true":
                logs = _docker(["logs", "--tail", "80", container_name], check=False)
                raise RuntimeError(
                    "Disposable n8n exited before becoming healthy."
                    + (f"\n{logs.stdout}\n{logs.stderr}" if logs else "")
                )
            time.sleep(1.0)
        else:
            logs = _docker(["logs", "--tail", "80", container_name], check=False)
            raise RuntimeError(
                "Disposable n8n did not become healthy."
                + (f"\n{logs.stdout}\n{logs.stderr}" if logs else "")
            )

        webhook_url = f"http://127.0.0.1:{port}/webhook/{N8N_PATH}"
        # Confirm the imported workflow is registered before starting pytest.
        probe_body = json.dumps({"company_id": 0}).encode("utf-8")
        probe_deadline = time.monotonic() + 30.0
        while time.monotonic() < probe_deadline:
            request = urllib.request.Request(
                webhook_url,
                data=probe_body,
                headers={
                    "Content-Type": "application/json",
                    N8N_HEADER: secret,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
                    if response.status == 200:
                        break
            except Exception:
                time.sleep(1.0)
        else:
            raise RuntimeError("Disposable n8n test workflow did not register its webhook.")
        return container_name, webhook_url, secret
    except Exception:
        _docker(["rm", "-f", container_name], check=False)
        raise


def main(argv: list[str]) -> int:
    env = os.environ.copy()
    _detect_ollama(env)

    container_name = ""
    try:
        container_name, webhook_url, secret = _start_disposable_n8n()
        env["SUPPORTPILOT_TEST_N8N_WEBHOOK_URL"] = webhook_url
        env["SUPPORTPILOT_TEST_N8N_WEBHOOK_SECRET"] = secret
        env["SUPPORTPILOT_TEST_N8N_WEBHOOK_HEADER"] = N8N_HEADER
        print(
            "Disposable n8n test container ready; running live integration tests.",
            flush=True,
        )
        completed = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests/test_live_integrations.py",
                *(argv or ["-q"]),
            ],
            cwd=str(BACKEND_ROOT),
            env=env,
        )
        return int(completed.returncode)
    finally:
        if container_name:
            _docker(["rm", "-f", container_name], check=False)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
