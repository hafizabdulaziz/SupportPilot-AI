"""Safe, structured errors for the integration registry and adapters."""

from __future__ import annotations

from typing import Optional


class IntegrationError(Exception):
    error_code = "integration_error"
    http_status = 500

    def __init__(
        self,
        message: Optional[str] = None,
        *,
        error_code: Optional[str] = None,
        http_status: Optional[int] = None,
    ) -> None:
        self.safe_message = message or "Integration operation failed."
        super().__init__(self.safe_message)
        if error_code:
            self.error_code = error_code
        if http_status is not None:
            self.http_status = http_status


class IntegrationNotFoundError(IntegrationError):
    error_code = "integration_not_found"
    http_status = 404


class IntegrationValidationError(IntegrationError):
    error_code = "integration_invalid_configuration"
    http_status = 400


class IntegrationConfigurationError(IntegrationError):
    error_code = "integration_configuration_error"
    http_status = 503


class IntegrationCredentialError(IntegrationError):
    error_code = "integration_credential_error"
    http_status = 400


class IntegrationConnectionError(IntegrationError):
    error_code = "integration_connection_failed"
    http_status = 502
