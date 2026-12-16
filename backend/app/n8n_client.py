"""Backend-to-n8n execution boundary.

The browser only talks to FastAPI. This module is the single place where the
backend invokes the internal n8n workflow, so URL handling, webhook
authentication, timeouts and upstream error mapping stay consistent.

Security rules enforced here:

* The webhook URL comes from backend configuration only (never a request).
* Only absolute ``http``/``https`` URLs without embedded credentials are used.
* Redirects are disabled so the request cannot be bounced to another host.
* A backend-only shared secret is sent in the webhook auth header.
* Upstream response bodies, headers and secrets are never logged or returned.
"""

from __future__ import annotations

import logging
from typing import Any, Optional
from urllib.parse import urlparse

import requests

from app.config import settings

logger = logging.getLogger(__name__)


class N8NError(Exception):
    """Base class for safe, internal n8n boundary failures."""


class N8NConfigurationError(N8NError):
    """The n8n URL or webhook secret is missing/unsafe."""


class N8NTimeoutError(N8NError):
    """The n8n workflow did not answer within the configured timeout."""


class N8NUnavailableError(N8NError):
    """n8n could not be reached or returned a non-success status."""


class N8NInvalidResponseError(N8NError):
    """n8n returned a body that is not a JSON object."""


def _webhook_url() -> str:
    url = settings.n8n_webhook_url.strip()
    if not url:
        raise N8NConfigurationError("n8n webhook URL is not configured.")

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise N8NConfigurationError("n8n webhook URL is not a valid HTTP(S) URL.")
    if parsed.username or parsed.password:
        raise N8NConfigurationError("n8n webhook URL must not embed credentials.")
    return url


def _webhook_secret() -> str:
    secret = settings.n8n_webhook_secret
    if not secret:
        raise N8NConfigurationError("n8n webhook secret is not configured.")
    return secret


def _header_name() -> str:
    name = settings.n8n_webhook_header_name.strip()
    if not name:
        raise N8NConfigurationError("n8n webhook header name is not configured.")
    return name


def _timeout() -> int:
    timeout = settings.n8n_timeout_seconds
    if timeout <= 0:
        raise N8NConfigurationError("n8n timeout must be positive.")
    return timeout


def invoke_support_workflow(
    payload: dict[str, Any],
    *,
    company_id: int,
    user_id: int,
    request_id: str,
) -> dict[str, Any]:
    """Invokes the n8n support workflow with trusted server-side context.

    ``company_id`` and ``user_id`` must come from the verified authentication
    context, never from the browser payload. Returns the decoded JSON object.
    """
    url = _webhook_url()
    secret = _webhook_secret()
    header_name = _header_name()
    timeout = _timeout()

    body = dict(payload)
    # Overwrite (never merge) any client-supplied context fields.
    body["company_id"] = company_id
    body["user_id"] = user_id
    body["request_id"] = request_id

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        header_name: secret,
        "X-Request-ID": request_id,
    }

    try:
        response = requests.post(
            url,
            json=body,
            headers=headers,
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.exceptions.Timeout as exc:
        logger.warning("n8n.request.timeout request_id=%s", request_id)
        raise N8NTimeoutError("n8n request timed out.") from exc
    except requests.exceptions.RequestException as exc:
        # Log the exception class only; messages can contain URLs.
        logger.warning(
            "n8n.request.failed request_id=%s error=%s",
            request_id,
            type(exc).__name__,
        )
        raise N8NUnavailableError("n8n request failed.") from exc

    if not (200 <= int(response.status_code) < 300):
        logger.warning(
            "n8n.request.rejected request_id=%s status=%s",
            request_id,
            response.status_code,
        )
        raise N8NUnavailableError("n8n returned a non-success status.")

    try:
        data: Optional[Any] = response.json()
    except ValueError as exc:
        logger.warning("n8n.response.invalid_json request_id=%s", request_id)
        raise N8NInvalidResponseError("n8n returned invalid JSON.") from exc

    if not isinstance(data, dict):
        logger.warning("n8n.response.unexpected_shape request_id=%s", request_id)
        raise N8NInvalidResponseError("n8n returned an unexpected response shape.")

    logger.info("n8n.request.succeeded request_id=%s", request_id)
    return data
