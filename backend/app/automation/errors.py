"""Safe, structured errors for the workflow automation engine."""

from __future__ import annotations

from typing import Optional


class WorkflowError(Exception):
    error_code = "workflow_error"
    http_status = 500

    def __init__(
        self,
        message: Optional[str] = None,
        *,
        error_code: Optional[str] = None,
        http_status: Optional[int] = None,
    ) -> None:
        self.safe_message = message or "Workflow operation failed."
        super().__init__(self.safe_message)
        if error_code:
            self.error_code = error_code
        if http_status is not None:
            self.http_status = http_status


class WorkflowNotFoundError(WorkflowError):
    error_code = "workflow_not_found"
    http_status = 404


class WorkflowDisabledError(WorkflowError):
    error_code = "workflow_disabled"
    http_status = 409


class WorkflowPermissionError(WorkflowError):
    error_code = "workflow_permission_denied"
    http_status = 403


class WorkflowValidationError(WorkflowError):
    error_code = "workflow_invalid_input"
    http_status = 400


class WorkflowConfigurationError(WorkflowError):
    error_code = "workflow_configuration_error"
    http_status = 503


class WorkflowExecutionError(WorkflowError):
    error_code = "workflow_execution_failed"
    http_status = 502


class WorkflowTimeoutError(WorkflowError):
    error_code = "workflow_timeout"
    http_status = 504


class WorkflowRecursionError(WorkflowError):
    error_code = "workflow_recursion_detected"
    http_status = 409


class WorkflowRetryError(WorkflowError):
    error_code = "workflow_retry_not_allowed"
    http_status = 409


class WorkflowApprovalError(WorkflowError):
    error_code = "workflow_approval_error"
    http_status = 409
