"""Integration provider abstraction and built-in adapters.

Providers are explicitly registered in code. There is no dynamic plugin
loading and no client-supplied URL execution outside the configured host
allow-list. Adapters return safe metadata/results and never include secrets,
upstream response bodies or raw exception text.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple, Type
from urllib.parse import urlparse

import requests
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app import n8n_client
from app.config import settings
from app.integrations.errors import (
    IntegrationConfigurationError,
    IntegrationConnectionError,
    IntegrationNotFoundError,
    IntegrationValidationError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IntegrationContext:
    company_id: int
    user_id: int
    request_id: str
    config: BaseModel
    secret: Optional[str] = None


@dataclass(frozen=True)
class IntegrationConfigField:
    name: str
    label: str
    input_type: str = "text"
    required: bool = False
    placeholder: Optional[str] = None
    help_text: Optional[str] = None


@dataclass(frozen=True)
class IntegrationTestOutcome:
    connected: bool
    duration_ms: int
    error_code: Optional[str] = None
    message: str = "Connection test completed."


class EmptyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")


class N8nSupportConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")


class OllamaLocalConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    model: str = Field(..., min_length=1, max_length=120)

    @field_validator("model")
    @classmethod
    def validate_model_name(cls, value: str) -> str:
        if not value or any(ch in value for ch in " \t\r\n/\\?&#"):
            raise ValueError("Model name contains unsupported characters.")
        if value.startswith(("http://", "https://")):
            raise ValueError("Model name must be a local model identifier.")
        return value


class OutboundWebhookConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    endpoint_url: str = Field(..., min_length=8, max_length=2048)

    @field_validator("endpoint_url")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        url = validate_allowlisted_webhook_url(value, require_allowed=True)
        return url


def validate_allowlisted_webhook_url(
    value: str, *, require_allowed: bool = True
) -> str:
    parsed = urlparse(value.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("Endpoint must be an absolute HTTP(S) URL.")
    if parsed.username or parsed.password:
        raise ValueError("Endpoint URL must not embed credentials.")
    if parsed.query or parsed.fragment:
        raise ValueError("Endpoint URL must not include a query string or fragment.")
    if parsed.path in ("", "/"):
        raise ValueError("Endpoint URL must include a destination path.")
    host = (parsed.hostname or "").lower()
    if not host:
        raise ValueError("Endpoint URL host is missing.")
    host_port = host
    if parsed.port is not None:
        host_port = f"{host}:{parsed.port}"
    allowed = settings.allowed_webhook_hosts()
    if require_allowed and not allowed:
        raise ValueError("No outbound webhook hosts are operator-approved.")
    if require_allowed and host not in allowed and host_port not in allowed:
        raise ValueError("Endpoint host is not in the operator allow-list.")
    return value.strip()


def _config_dict(model: BaseModel) -> Dict[str, Any]:
    return model.model_dump()


def _redact_outbound_endpoint(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def _validate_ollama_base_url() -> str:
    base = (settings.ollama_base_url or "").strip().rstrip("/")
    parsed = urlparse(base)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise IntegrationConfigurationError(
            "Local Ollama URL is not configured.",
            error_code="ollama_url_invalid",
        )
    if parsed.username or parsed.password:
        raise IntegrationConfigurationError(
            "Local Ollama URL is invalid.",
            error_code="ollama_url_invalid",
        )
    return base


def _safe_parse_json_object(response: requests.Response) -> Dict[str, Any]:
    try:
        data = response.json()
    except ValueError as exc:
        raise IntegrationConnectionError(
            "Provider returned an invalid response.",
            error_code="invalid_provider_response",
        ) from exc
    if not isinstance(data, dict):
        raise IntegrationConnectionError(
            "Provider returned an unexpected response.",
            error_code="invalid_provider_response",
        )
    return data


class BaseIntegrationProvider:
    integration_id: str = ""
    name: str = ""
    description: str = ""
    version: str = "1.0.0"
    capabilities: Tuple[str, ...] = ()
    config_model: Type[BaseModel] = EmptyConfig
    config_fields: Tuple[IntegrationConfigField, ...] = ()
    requires_credential: bool = False
    credential_label: str = ""
    default_enabled: bool = False

    def validate_config(self, raw: Dict[str, Any]) -> BaseModel:
        try:
            return self.config_model.model_validate(raw or {})
        except ValidationError as exc:
            raise IntegrationValidationError(
                "Integration configuration is invalid.",
                error_code="integration_config_invalid",
            ) from exc

    def config_ready(self, config: BaseModel) -> bool:
        try:
            self.validate_config(_config_dict(config))
            return True
        except IntegrationValidationError:
            return False

    def test_connection(self, context: IntegrationContext) -> IntegrationTestOutcome:
        raise NotImplementedError


class N8nSupportProvider(BaseIntegrationProvider):
    integration_id = "n8n_support"
    name = "n8n Support Workflow"
    description = (
        "Existing backend-to-n8n AI Customer Support Agent workflow. "
        "The URL and shared header secret stay server-side."
    )
    version = "1.0.0"
    capabilities = ("workflow_execution", "support_messages", "existing_n8n_workflow")
    config_model = N8nSupportConfig
    config_fields = ()
    requires_credential = False
    default_enabled = False

    def server_configured(self) -> bool:
        try:
            n8n_client._webhook_url()
            n8n_client._webhook_secret()
            n8n_client._header_name()
            n8n_client._timeout()
            return True
        except n8n_client.N8NConfigurationError:
            return False

    def test_connection(self, context: IntegrationContext) -> IntegrationTestOutcome:
        started = time.monotonic()
        if not self.server_configured():
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="n8n_not_configured",
                message="n8n backend configuration is incomplete.",
            )
        request_id = f"conn-{context.request_id}"
        try:
            data = n8n_client.invoke_support_workflow(
                {
                    "category": "general_support",
                    "customer_message": "Connectivity check from SupportPilot.",
                    "customer_id": None,
                    "order_id": None,
                },
                company_id=context.company_id,
                user_id=context.user_id,
                request_id=request_id,
            )
        except n8n_client.N8NConfigurationError:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="n8n_not_configured",
                message="n8n backend configuration is incomplete.",
            )
        except n8n_client.N8NTimeoutError:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="n8n_timeout",
                message="n8n did not respond within the configured timeout.",
            )
        except (n8n_client.N8NUnavailableError, n8n_client.N8NInvalidResponseError):
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="n8n_unavailable",
                message="n8n could not be reached or returned an invalid response.",
            )
        connected = isinstance(data, dict)
        return IntegrationTestOutcome(
            connected=connected,
            duration_ms=int((time.monotonic() - started) * 1000),
            error_code=None if connected else "n8n_invalid_response",
            message="n8n workflow responded." if connected else "Unexpected n8n response.",
        )


class OllamaLocalProvider(BaseIntegrationProvider):
    integration_id = "ollama_local"
    name = "Local Ollama Runtime"
    description = (
        "Local Ollama-compatible AI runtime check. Uses the server-configured "
        "local base URL only; no external service or paid credentials required."
    )
    version = "1.0.0"
    capabilities = ("local_ai_runtime", "local_embeddings", "model_inventory")
    config_model = OllamaLocalConfig
    config_fields = (
        IntegrationConfigField(
            name="model",
            label="Local model name",
            input_type="text",
            required=True,
            placeholder="nomic-embed-text",
            help_text="Model must already be installed in the local Ollama runtime.",
        ),
    )
    requires_credential = False
    default_enabled = False

    def test_connection(self, context: IntegrationContext) -> IntegrationTestOutcome:
        started = time.monotonic()
        model_name = str(getattr(context.config, "model", "") or "").strip()
        try:
            base = _validate_ollama_base_url()
        except IntegrationConfigurationError:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="ollama_url_invalid",
                message="Local Ollama URL is not configured safely.",
            )
        timeout = min(max(float(settings.embedding_timeout_seconds or 10.0), 1.0), 15.0)
        try:
            response = requests.get(
                f"{base}/api/tags",
                headers={"Accept": "application/json"},
                timeout=timeout,
                allow_redirects=False,
            )
        except requests.exceptions.Timeout:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="ollama_timeout",
                message="Local Ollama runtime timed out.",
            )
        except requests.exceptions.RequestException:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="ollama_unavailable",
                message="Local Ollama runtime is unreachable.",
            )
        if not response.ok:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="ollama_unavailable",
                message="Local Ollama runtime returned a non-success status.",
            )
        try:
            data = response.json()
        except ValueError:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="ollama_invalid_response",
                message="Local Ollama runtime returned invalid JSON.",
            )
        models = data.get("models") if isinstance(data, dict) else None
        names: List[str] = []
        if isinstance(models, list):
            for item in models:
                if isinstance(item, dict):
                    for key in ("name", "model"):
                        value = item.get(key)
                        if isinstance(value, str) and value:
                            names.append(value)
        if model_name and not any(
            name == model_name or name.split(":", 1)[0] == model_name.split(":", 1)[0]
            for name in names
        ):
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="ollama_model_missing",
                message="Configured model was not found in the local Ollama runtime.",
            )
        return IntegrationTestOutcome(
            connected=True,
            duration_ms=int((time.monotonic() - started) * 1000),
            message="Local Ollama runtime is reachable.",
        )


class OutboundWebhookProvider(BaseIntegrationProvider):
    integration_id = "outbound_webhook"
    name = "Signed Outbound Webhook"
    description = (
        "Delivers HMAC-signed event notifications to an operator-allowlisted "
        "HTTPS/HTTP endpoint. The signing secret is stored encrypted and never returned."
    )
    version = "1.0.0"
    capabilities = ("event_delivery", "signed_webhooks", "hmac_sha256")
    config_model = OutboundWebhookConfig
    config_fields = (
        IntegrationConfigField(
            name="endpoint_url",
            label="Destination URL",
            input_type="url",
            required=True,
            placeholder="https://hooks.internal.example/supportpilot",
            help_text="Host must be in the backend operator allow-list.",
        ),
    )
    requires_credential = True
    credential_label = "Webhook signing secret"
    default_enabled = False

    def test_connection(self, context: IntegrationContext) -> IntegrationTestOutcome:
        started = time.monotonic()
        if not context.secret:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="credential_not_configured",
                message="A signing credential is required before testing.",
            )
        config = context.config
        url = str(getattr(config, "endpoint_url", ""))
        try:
            # Re-validate allow-list at call time in case operator config changed.
            url = validate_allowlisted_webhook_url(url, require_allowed=True)
        except ValueError:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code="integration_webhook_host_not_allowed",
                message="Destination host is not operator-approved.",
            )
        try:
            status_code = send_signed_webhook(
                url=url,
                secret=context.secret,
                event_type="integration.test",
                payload={
                    "event_type": "integration.test",
                    "message": "SupportPilot connectivity test event.",
                    "correlation_id": context.request_id,
                },
                idempotency_key=f"test-{context.request_id}",
                correlation_id=context.request_id,
            )
        except IntegrationConnectionError as exc:
            return IntegrationTestOutcome(
                connected=False,
                duration_ms=int((time.monotonic() - started) * 1000),
                error_code=exc.error_code,
                message=exc.safe_message,
            )
        return IntegrationTestOutcome(
            connected=True,
            duration_ms=int((time.monotonic() - started) * 1000),
            message=(
                "Signed webhook accepted by destination."
                if 200 <= status_code < 300
                else "Signed webhook delivery failed."
            ),
        )

    def config_ready(self, config: BaseModel) -> bool:
        if not settings.allowed_webhook_hosts():
            return False
        return super().config_ready(config)


def _signature(secret: str, timestamp: str, body: bytes) -> str:
    message = timestamp.encode("ascii") + b"." + body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def send_signed_webhook(
    *,
    url: str,
    secret: str,
    event_type: str,
    payload: Dict[str, Any],
    idempotency_key: str,
    correlation_id: str,
) -> int:
    """Sends one signed JSON event. Never logs payload or secret values."""

    body_text = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    body = body_text.encode("utf-8")
    timestamp = str(int(time.time()))
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-SupportPilot-Event": event_type,
        "X-SupportPilot-Idempotency-Key": idempotency_key,
        "X-SupportPilot-Request-ID": correlation_id,
        "X-SupportPilot-Timestamp": timestamp,
        "X-SupportPilot-Signature": _signature(secret, timestamp, body),
    }
    timeout = max(1.0, min(float(settings.integration_webhook_timeout_seconds or 8.0), 30.0))
    try:
        response = requests.post(
            url,
            data=body,
            headers=headers,
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.exceptions.Timeout as exc:
        raise IntegrationConnectionError(
            "Webhook delivery timed out.",
            error_code="webhook_timeout",
        ) from exc
    except requests.exceptions.RequestException as exc:
        logger.warning(
            "integration.webhook.request_failed integration=outbound_webhook correlation_id=%s error_type=%s",
            correlation_id,
            type(exc).__name__,
        )
        raise IntegrationConnectionError(
            "Webhook destination is unreachable.",
            error_code="webhook_unavailable",
        ) from exc
    if not (200 <= int(response.status_code) < 300):
        logger.warning(
            "integration.webhook.rejected correlation_id=%s status=%s",
            correlation_id,
            response.status_code,
        )
        raise IntegrationConnectionError(
            "Webhook destination rejected the delivery.",
            error_code="webhook_rejected",
        )
    return int(response.status_code)


class IntegrationProviderRegistry:
    def __init__(self) -> None:
        self._providers: Dict[str, BaseIntegrationProvider] = {}

    def register(self, provider: BaseIntegrationProvider) -> None:
        if not provider.integration_id:
            raise ValueError("Integration id is required.")
        self._providers[provider.integration_id] = provider

    def get(self, integration_id: str) -> BaseIntegrationProvider:
        provider = self._providers.get(integration_id)
        if provider is None:
            raise IntegrationNotFoundError("Integration not found.")
        return provider

    def list(self) -> List[BaseIntegrationProvider]:
        return list(self._providers.values())


provider_registry = IntegrationProviderRegistry()
provider_registry.register(N8nSupportProvider())
provider_registry.register(OllamaLocalProvider())
provider_registry.register(OutboundWebhookProvider())


def get_provider(integration_id: str) -> BaseIntegrationProvider:
    return provider_registry.get(integration_id)


def list_providers() -> List[BaseIntegrationProvider]:
    return provider_registry.list()
