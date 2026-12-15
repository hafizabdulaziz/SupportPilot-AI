"""Bounded, tenant-scoped workflow execution engine.

Responsibilities:
  * validate registered workflow inputs and company enable/disable state;
  * enforce role permissions and recursion/chain limits;
  * require approval before sensitive/side-effecting work is dispatched;
  * persist safe execution metadata and audit transitions;
  * bound retries, timeouts and failure handling without storing raw payloads
    after completion or rejection.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.automation.audit import sanitize_metadata, record_audit
from app.automation.errors import (
    WorkflowApprovalError,
    WorkflowConfigurationError,
    WorkflowDisabledError,
    WorkflowError,
    WorkflowExecutionError,
    WorkflowNotFoundError,
    WorkflowPermissionError,
    WorkflowRecursionError,
    WorkflowRetryError,
    WorkflowTimeoutError,
    WorkflowValidationError,
)
from app.automation.registry import (
    WorkflowContext,
    WorkflowDefinition,
    WorkflowRegistry,
    validate_input,
)
from app.automation.workflows import workflow_registry
from app.config import settings
from app.database import SessionLocal
from app.integrations.credentials import decrypt_text, encrypt_text
from app.integrations.errors import IntegrationConfigurationError
from app.models import (
    AutomationAuditEvent,
    WorkflowApproval,
    WorkflowConfig,
    WorkflowExecution,
)

logger = logging.getLogger(__name__)

ALLOWED_EXECUTION_ROLES = frozenset({"owner", "admin", "agent"})
APPROVAL_DECISION_ROLES = frozenset({"owner", "admin"})
_MAX_RESULT_SUMMARY_BYTES = 8192
_MAX_CHAIN_DEPTH = 8


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _chain(value: Optional[Tuple[str, ...] | List[str]]) -> Tuple[str, ...]:
    if not value:
        return ()
    result: List[str] = []
    for item in value:
        if isinstance(item, str) and item and len(item) <= 64:
            result.append(item)
        if len(result) >= 32:
            break
    return tuple(result)


class WorkflowEngine:
    def __init__(self, registry: Optional[WorkflowRegistry] = None) -> None:
        self.registry = registry or workflow_registry

    # ------------------------------------------------------------------
    # Configuration helpers
    # ------------------------------------------------------------------

    def effective_enabled(
        self, db: Session, company_id: int, definition: WorkflowDefinition
    ) -> bool:
        row = (
            db.query(WorkflowConfig)
            .filter(
                WorkflowConfig.company_id == company_id,
                WorkflowConfig.workflow_id == definition.workflow_id,
            )
            .first()
        )
        return bool(row.enabled) if row is not None else bool(definition.default_enabled)

    def _max_retries(self, definition: WorkflowDefinition, side_effect: str) -> int:
        raw = definition.max_retries
        try:
            configured = int(raw)
        except (TypeError, ValueError):
            configured = 0
        configured = max(0, configured)
        if side_effect != "read_only":
            # Side-effecting workflows only retry on explicit bounded retry.
            return min(configured, max(0, int(settings.automation_max_retries)))
        return min(configured, max(0, int(settings.automation_max_retries)))

    def _timeout(self, definition: WorkflowDefinition) -> float:
        try:
            value = float(definition.timeout_seconds or settings.automation_default_timeout_seconds)
        except (TypeError, ValueError):
            value = float(settings.automation_default_timeout_seconds or 10.0)
        if value <= 0:
            value = 10.0
        return min(value, 120.0)

    def _max_chain_depth(self) -> int:
        try:
            configured = int(settings.automation_max_chain_depth)
        except (TypeError, ValueError):
            configured = 3
        return max(1, min(configured, _MAX_CHAIN_DEPTH))

    # ------------------------------------------------------------------
    # Preflight / validation
    # ------------------------------------------------------------------

    def preflight(self, db: Session, company_id: int, definition: WorkflowDefinition) -> None:
        if definition.preflight is None:
            return
        try:
            definition.preflight(db, company_id)
        except WorkflowError:
            raise
        except IntegrationConfigurationError as exc:
            raise WorkflowConfigurationError(
                "Workflow dependency is not configured.",
                error_code=exc.error_code,
            ) from exc
        except Exception as exc:
            logger.warning(
                "workflow.preflight.failed workflow_id=%s company_id=%s error_type=%s",
                definition.workflow_id,
                company_id,
                type(exc).__name__,
            )
            raise WorkflowConfigurationError(
                "Workflow dependency is not ready.",
                error_code="workflow_preflight_failed",
            ) from exc

    # ------------------------------------------------------------------
    # Execution persistence helpers
    # ------------------------------------------------------------------

    def _safe_result_summary(self, raw: Any) -> Dict[str, Any]:
        if not isinstance(raw, dict):
            raise WorkflowExecutionError("Workflow returned an invalid result.")
        sanitized = sanitize_metadata(raw)
        encoded = json.dumps(sanitized, separators=(",", ":"), sort_keys=True)
        if len(encoded.encode("utf-8")) > _MAX_RESULT_SUMMARY_BYTES:
            raise WorkflowExecutionError("Workflow returned too much result metadata.")
        return sanitized

    def _run_handler_once(
        self,
        definition: WorkflowDefinition,
        context: WorkflowContext,
        payload_model: Any,
    ) -> Dict[str, Any]:
        timeout = self._timeout(definition)

        def invoke() -> Dict[str, Any]:
            worker_db = SessionLocal()
            try:
                assert definition.handler is not None
                return definition.handler(worker_db, context, payload_model)
            finally:
                worker_db.close()

        executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix=f"workflow-{definition.workflow_id}"
        )
        try:
            future = executor.submit(invoke)
            result = future.result(timeout=timeout)
        except FutureTimeoutError as exc:
            logger.warning(
                "workflow.execution.timeout workflow_id=%s company_id=%s execution_id=%s",
                definition.workflow_id,
                context.company_id,
                context.execution_id,
            )
            raise WorkflowTimeoutError("Workflow execution timed out.") from exc
        except WorkflowError:
            raise
        except Exception as exc:
            logger.warning(
                "workflow.execution.failed workflow_id=%s company_id=%s execution_id=%s error_type=%s",
                definition.workflow_id,
                context.company_id,
                context.execution_id,
                type(exc).__name__,
            )
            raise WorkflowExecutionError("Workflow execution failed.") from exc
        finally:
            executor.shutdown(wait=False, cancel_futures=True)
        if not isinstance(result, dict):
            raise WorkflowExecutionError("Workflow returned an invalid result.")
        return result

    @staticmethod
    def _retryable_exception(exc: Exception) -> bool:
        if isinstance(exc, WorkflowTimeoutError):
            return True
        if isinstance(exc, WorkflowExecutionError):
            return True
        return not isinstance(exc, WorkflowError)

    def _duration_since(self, created_at: Optional[datetime]) -> int:
        if created_at is None:
            return 0
        return max(0, int((_utcnow() - created_at).total_seconds() * 1000))

    def _run_with_attempts(
        self,
        db: Session,
        execution: WorkflowExecution,
        definition: WorkflowDefinition,
        payload_model: Any,
        *,
        chain: Tuple[str, ...],
        depth: int,
    ) -> WorkflowExecution:
        max_retries = int(execution.max_retries or 0)
        while True:
            execution.attempt_count = int(execution.attempt_count or 0) + 1
            execution.status = "running"
            if execution.started_at is None:
                execution.started_at = _utcnow()
            record_audit(
                db,
                company_id=execution.company_id,
                user_id=execution.requested_by_user_id,
                resource_type="workflow",
                resource_id=execution.execution_id,
                action="execution.running",
                status="running",
                metadata={
                    "workflow_id": definition.workflow_id,
                    "attempt": execution.attempt_count,
                },
            )
            try:
                db.commit()
            except Exception:
                db.rollback()
                raise WorkflowExecutionError("Could not update workflow execution state.")

            context = WorkflowContext(
                execution_id=execution.execution_id,
                correlation_id=execution.correlation_id,
                company_id=execution.company_id,
                user_id=execution.requested_by_user_id,
                user_role="system",
                workflow_id=definition.workflow_id,
                attempt=int(execution.attempt_count),
                trigger_source=execution.trigger_source,
                parent_execution_id=execution.parent_execution_id,
                chain=chain,
                chain_depth=depth,
            )
            try:
                raw_result = self._run_handler_once(definition, context, payload_model)
                summary = self._safe_result_summary(raw_result)
            except Exception as exc:
                status, error_code, error_message = self._classify_exception(exc)
                if (
                    definition.side_effect == "read_only"
                    and self._retryable_exception(exc)
                    and int(execution.retry_count or 0) < max_retries
                ):
                    execution.retry_count = int(execution.retry_count or 0) + 1
                    execution.status = "accepted"
                    record_audit(
                        db,
                        company_id=execution.company_id,
                        user_id=execution.requested_by_user_id,
                        resource_type="workflow",
                        resource_id=execution.execution_id,
                        action="execution.retry_scheduled",
                        status="accepted",
                        metadata={
                            "workflow_id": definition.workflow_id,
                            "retry_count": execution.retry_count,
                            "error_code": error_code,
                        },
                    )
                    try:
                        db.commit()
                    except Exception:
                        db.rollback()
                        raise WorkflowExecutionError(
                            "Could not update workflow retry state."
                        )
                    continue

                execution.status = status
                execution.actions_performed = False
                execution.error_code = str(error_code)[:64]
                execution.error_message = str(error_message)[:255]
                execution.completed_at = _utcnow()
                execution.duration_ms = self._duration_since(execution.created_at)
                # Keep encrypted input only for failed/timed-out executions that
                # still have retry budget; otherwise wipe it.
                if (
                    execution.retry_count is not None
                    and int(execution.retry_count) >= max_retries
                ):
                    execution.input_encrypted = None
                record_audit(
                    db,
                    company_id=execution.company_id,
                    user_id=execution.requested_by_user_id,
                    resource_type="workflow",
                    resource_id=execution.execution_id,
                    action="execution.failed",
                    status=status,
                    metadata={
                        "workflow_id": definition.workflow_id,
                        "error_code": execution.error_code,
                        "attempt": execution.attempt_count,
                    },
                )
                try:
                    db.commit()
                except Exception:
                    db.rollback()
                    raise WorkflowExecutionError("Could not persist workflow failure.")
                logger.warning(
                    "workflow.execution.completed_with_failure workflow_id=%s company_id=%s execution_id=%s status=%s error_code=%s",
                    definition.workflow_id,
                    execution.company_id,
                    execution.execution_id,
                    status,
                    execution.error_code,
                )
                return execution

            execution.status = "completed"
            execution.actions_performed = definition.side_effect != "read_only"
            execution.error_code = None
            execution.error_message = None
            execution.result_summary = json.dumps(
                summary, separators=(",", ":"), sort_keys=True
            )
            execution.input_encrypted = None
            execution.completed_at = _utcnow()
            execution.duration_ms = self._duration_since(execution.created_at)
            record_audit(
                db,
                company_id=execution.company_id,
                user_id=execution.requested_by_user_id,
                resource_type="workflow",
                resource_id=execution.execution_id,
                action="execution.completed",
                status="completed",
                metadata={
                    "workflow_id": definition.workflow_id,
                    "actions_performed": execution.actions_performed,
                    "attempt": execution.attempt_count,
                },
            )
            try:
                db.commit()
            except Exception:
                db.rollback()
                raise WorkflowExecutionError("Could not persist workflow completion.")
            db.refresh(execution)
            logger.info(
                "workflow.execution.completed workflow_id=%s company_id=%s execution_id=%s duration_ms=%s",
                definition.workflow_id,
                execution.company_id,
                execution.execution_id,
                execution.duration_ms,
            )
            return execution

    @staticmethod
    def _classify_exception(exc: Exception) -> Tuple[str, str, str]:
        if isinstance(exc, WorkflowTimeoutError):
            return "timed_out", exc.error_code, exc.safe_message
        if isinstance(exc, WorkflowError):
            status = "failed"
            return status, exc.error_code, exc.safe_message
        return "failed", "workflow_execution_failed", "Workflow execution failed."

    # ------------------------------------------------------------------
    # Public execution entry points
    # ------------------------------------------------------------------

    def execute_request(
        self,
        db: Session,
        *,
        company_id: int,
        user_id: Optional[int],
        user_role: str,
        workflow_id: str,
        payload: Dict[str, Any],
        trigger_source: str = "api",
        session_id: Optional[str] = None,
        request_id: Optional[str] = None,
        parent_execution_id: Optional[str] = None,
        chain: Tuple[str, ...] | List[str] = (),
        depth: int = 0,
    ) -> WorkflowExecution:
        definition = self.registry.get(workflow_id)
        if user_role not in definition.allowed_roles:
            raise WorkflowPermissionError("Role is not permitted to execute this workflow.")
        if not self.effective_enabled(db, company_id, definition):
            raise WorkflowDisabledError("Workflow is not enabled for this company.")
        validated = validate_input(definition, payload)

        clean_chain = _chain(chain)
        if depth < 0 or depth > self._max_chain_depth():
            raise WorkflowRecursionError("Workflow chain depth limit exceeded.")
        if workflow_id in clean_chain:
            raise WorkflowRecursionError("Workflow recursion detected.")

        self.preflight(db, company_id, definition)

        execution_id = uuid.uuid4().hex
        correlation_id = request_id or uuid.uuid4().hex
        now = _utcnow()
        side_effect = definition.side_effect
        max_retries = self._max_retries(definition, side_effect)
        payload_json = json.dumps(
            validated.model_dump(mode="json"), separators=(",", ":"), sort_keys=True
        )

        input_encrypted: Optional[str] = None
        if definition.requires_approval or max_retries > 0:
            try:
                input_encrypted = encrypt_text(payload_json)
            except IntegrationConfigurationError as exc:
                if definition.requires_approval:
                    failed = WorkflowExecution(
                        execution_id=execution_id,
                        correlation_id=correlation_id,
                        company_id=company_id,
                        workflow_id=definition.workflow_id,
                        workflow_version=definition.version,
                        status="failed",
                        trigger_source=trigger_source,
                        side_effect=side_effect,
                        requested_by_user_id=user_id,
                        requires_approval=True,
                        actions_performed=False,
                        attempt_count=0,
                        retry_count=0,
                        max_retries=max_retries,
                        parent_execution_id=parent_execution_id,
                        chain_depth=depth,
                        chain_json=json.dumps(list(clean_chain)),
                        input_encrypted=None,
                        error_code=exc.error_code,
                        error_message="Required encryption key is not configured.",
                        duration_ms=0,
                        created_at=now,
                        completed_at=_utcnow(),
                    )
                    try:
                        db.add(failed)
                        record_audit(
                            db,
                            company_id=company_id,
                            user_id=user_id,
                            resource_type="workflow",
                            resource_id=execution_id,
                            action="execution.failed",
                            status="failed",
                            metadata={
                                "workflow_id": definition.workflow_id,
                                "error_code": exc.error_code,
                            },
                        )
                        db.commit()
                    except Exception:
                        db.rollback()
                    raise WorkflowConfigurationError(
                        "Workflow approval storage is not configured.",
                        error_code=exc.error_code,
                    ) from exc
                # Read-only execution can proceed without retry payload storage,
                # but never stores plaintext input as a fallback.
                if exc.error_code != "integration_encryption_not_configured":
                    raise WorkflowConfigurationError(
                        "Workflow payload storage is misconfigured.",
                        error_code=exc.error_code,
                    ) from exc

        execution = WorkflowExecution(
            execution_id=execution_id,
            correlation_id=correlation_id,
            company_id=company_id,
            workflow_id=definition.workflow_id,
            workflow_version=definition.version,
            status="requested",
            trigger_source=trigger_source[:32],
            side_effect=side_effect,
            requested_by_user_id=user_id,
            requires_approval=bool(definition.requires_approval),
            actions_performed=False,
            attempt_count=0,
            retry_count=0,
            max_retries=max_retries,
            parent_execution_id=parent_execution_id,
            chain_depth=depth,
            chain_json=json.dumps(list(clean_chain)),
            input_encrypted=input_encrypted,
            created_at=now,
        )
        try:
            db.add(execution)
            record_audit(
                db,
                company_id=company_id,
                user_id=user_id,
                resource_type="workflow",
                resource_id=execution_id,
                action="execution.requested",
                status="requested",
                metadata={
                    "workflow_id": definition.workflow_id,
                    "requires_approval": bool(definition.requires_approval),
                    "trigger_source": trigger_source[:32],
                },
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.error("workflow.execution.create_failed company_id=%s", company_id)
            raise WorkflowExecutionError("Could not start workflow execution.")

        if definition.requires_approval:
            approval_id = uuid.uuid4().hex
            ttl_hours = max(1, min(int(settings.automation_approval_ttl_hours or 24), 720))
            approval = WorkflowApproval(
                approval_id=approval_id,
                company_id=company_id,
                workflow_id=definition.workflow_id,
                execution_id=execution_id,
                status="pending",
                requested_by_user_id=user_id or 0,
                created_at=_utcnow(),
                expires_at=_utcnow() + timedelta(hours=ttl_hours),
            )
            try:
                db.add(approval)
                execution.status = "requires_approval"
                execution.approval_id = approval_id
                record_audit(
                    db,
                    company_id=company_id,
                    user_id=user_id,
                    resource_type="approval",
                    resource_id=approval_id,
                    action="approval.requested",
                    status="pending",
                    metadata={
                        "workflow_id": definition.workflow_id,
                        "execution_id": execution_id,
                    },
                )
                record_audit(
                    db,
                    company_id=company_id,
                    user_id=user_id,
                    resource_type="workflow",
                    resource_id=execution_id,
                    action="execution.requires_approval",
                    status="requires_approval",
                    metadata={
                        "workflow_id": definition.workflow_id,
                        "approval_id": approval_id,
                    },
                )
                db.commit()
                db.refresh(execution)
            except Exception:
                db.rollback()
                raise WorkflowExecutionError("Could not create approval request.")
            logger.info(
                "workflow.execution.requires_approval workflow_id=%s company_id=%s execution_id=%s approval_id=%s",
                definition.workflow_id,
                company_id,
                execution_id,
                approval_id,
            )
            return execution

        execution.status = "accepted"
        execution.accepted_at = _utcnow()
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="workflow",
            resource_id=execution_id,
            action="execution.accepted",
            status="accepted",
            metadata={"workflow_id": definition.workflow_id},
        )
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise WorkflowExecutionError("Could not accept workflow execution.")

        result = self._run_with_attempts(
            db,
            execution,
            definition,
            validated,
            chain=clean_chain,
            depth=depth,
        )
        return result

    def retry_execution(
        self,
        db: Session,
        *,
        company_id: int,
        user_id: int,
        user_role: str,
        execution_id: str,
    ) -> WorkflowExecution:
        execution = (
            db.query(WorkflowExecution)
            .filter(
                WorkflowExecution.execution_id == execution_id,
                WorkflowExecution.company_id == company_id,
            )
            .first()
        )
        if execution is None:
            raise WorkflowNotFoundError("Execution not found.")
        definition = self.registry.get(execution.workflow_id)
        if user_role not in definition.allowed_roles:
            raise WorkflowPermissionError("Role is not permitted to retry this workflow.")
        if execution.status not in ("failed", "timed_out"):
            raise WorkflowRetryError("Only failed or timed-out executions can be retried.")
        max_retries = int(execution.max_retries or 0)
        if int(execution.retry_count or 0) >= max_retries:
            raise WorkflowRetryError("Workflow retry limit exceeded.")
        if int(execution.attempt_count or 0) >= max_retries + 1:
            raise WorkflowRetryError("Workflow retry limit exceeded.")
        if not execution.input_encrypted:
            raise WorkflowRetryError("Execution input is not available for retry.")
        try:
            decrypted = decrypt_text(execution.input_encrypted)
            payload = json.loads(decrypted)
        except (IntegrationConfigurationError, ValueError, TypeError) as exc:
            raise WorkflowConfigurationError(
                "Stored execution input could not be recovered.",
                error_code=getattr(exc, "error_code", "retry_input_unavailable"),
            ) from exc
        validated = validate_input(definition, payload)
        self.preflight(db, company_id, definition)

        execution.retry_count = int(execution.retry_count or 0) + 1
        execution.status = "accepted"
        execution.accepted_at = _utcnow()
        execution.error_code = None
        execution.error_message = None
        execution.completed_at = None
        record_audit(
            db,
            company_id=company_id,
            user_id=user_id,
            resource_type="workflow",
            resource_id=execution.execution_id,
            action="execution.retry_requested",
            status="accepted",
            metadata={
                "workflow_id": definition.workflow_id,
                "retry_count": execution.retry_count,
            },
        )
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise WorkflowExecutionError("Could not schedule workflow retry.")

        chain = _chain(json.loads(execution.chain_json)) if execution.chain_json else ()
        return self._run_with_attempts(
            db,
            execution,
            definition,
            validated,
            chain=chain,
            depth=int(execution.chain_depth or 0),
        )

    # ------------------------------------------------------------------
    # Approvals
    # ------------------------------------------------------------------

    def decide_approval(
        self,
        db: Session,
        *,
        company_id: int,
        actor_user_id: int,
        actor_role: str,
        approval_id: str,
        approve: bool,
        reason: Optional[str] = None,
    ) -> WorkflowExecution:
        if actor_role not in APPROVAL_DECISION_ROLES:
            raise WorkflowPermissionError("Role is not permitted to decide approvals.")
        approval = (
            db.query(WorkflowApproval)
            .filter(
                WorkflowApproval.approval_id == approval_id,
                WorkflowApproval.company_id == company_id,
            )
            .first()
        )
        if approval is None:
            raise WorkflowNotFoundError("Approval request not found.")
        execution = (
            db.query(WorkflowExecution)
            .filter(
                WorkflowExecution.execution_id == approval.execution_id,
                WorkflowExecution.company_id == company_id,
            )
            .first()
        )
        if execution is None:
            raise WorkflowNotFoundError("Execution not found.")
        if approval.status != "pending":
            raise WorkflowApprovalError("Approval request is no longer pending.")
        if not approve and approval.requested_by_user_id == actor_user_id and actor_role != "owner":
            raise WorkflowPermissionError("Requester cannot decide this approval.")
        now = _utcnow()
        if approval.expires_at is not None and now > approval.expires_at:
            approval.status = "expired"
            approval.decided_at = now
            approval.decision_reason = "Approval request expired."
            execution.status = "failed"
            execution.error_code = "approval_expired"
            execution.error_message = "Approval request expired."
            execution.input_encrypted = None
            execution.completed_at = now
            execution.duration_ms = self._duration_since(execution.created_at)
            record_audit(
                db,
                company_id=company_id,
                user_id=actor_user_id,
                resource_type="approval",
                resource_id=approval_id,
                action="approval.expired",
                status="expired",
                metadata={"execution_id": execution.execution_id},
            )
            try:
                db.commit()
            except Exception:
                db.rollback()
                raise WorkflowApprovalError("Could not update expired approval.")
            raise WorkflowApprovalError("Approval request has expired.")

        clean_reason = (reason or "").strip()[:255] or None
        if not approve:
            approval.status = "rejected"
            approval.decided_by_user_id = actor_user_id
            approval.decided_at = now
            approval.decision_reason = clean_reason
            execution.status = "rejected"
            execution.error_code = "approval_rejected"
            execution.error_message = "Action was rejected by an approver."
            execution.approved_by_user_id = actor_user_id
            execution.input_encrypted = None
            execution.completed_at = now
            execution.duration_ms = self._duration_since(execution.created_at)
            record_audit(
                db,
                company_id=company_id,
                user_id=actor_user_id,
                resource_type="approval",
                resource_id=approval_id,
                action="approval.rejected",
                status="rejected",
                metadata={"execution_id": execution.execution_id},
            )
            record_audit(
                db,
                company_id=company_id,
                user_id=actor_user_id,
                resource_type="workflow",
                resource_id=execution.execution_id,
                action="execution.rejected",
                status="rejected",
                metadata={"workflow_id": execution.workflow_id},
            )
            try:
                db.commit()
                db.refresh(execution)
            except Exception:
                db.rollback()
                raise WorkflowApprovalError("Could not persist approval decision.")
            return execution

        # Approval self-decision is only allowed for the workspace owner.
        if approval.requested_by_user_id == actor_user_id and actor_role != "owner":
            raise WorkflowPermissionError("Requester cannot approve their own request.")
        if not execution.input_encrypted:
            raise WorkflowConfigurationError(
                "Approval payload is not available.",
                error_code="approval_payload_unavailable",
            )
        definition = self.registry.get(execution.workflow_id)
        try:
            payload = json.loads(decrypt_text(execution.input_encrypted))
        except (IntegrationConfigurationError, ValueError, TypeError) as exc:
            execution.status = "failed"
            execution.error_code = "approval_payload_unavailable"
            execution.error_message = "Encrypted workflow payload could not be recovered."
            execution.completed_at = now
            execution.duration_ms = self._duration_since(execution.created_at)
            approval.status = "approved"
            approval.decided_by_user_id = actor_user_id
            approval.decided_at = now
            approval.decision_reason = clean_reason
            record_audit(
                db,
                company_id=company_id,
                user_id=actor_user_id,
                resource_type="workflow",
                resource_id=execution.execution_id,
                action="execution.failed",
                status="failed",
                metadata={"error_code": execution.error_code},
            )
            try:
                db.commit()
            except Exception:
                db.rollback()
            raise WorkflowConfigurationError(
                "Approved workflow payload could not be recovered.",
                error_code="approval_payload_unavailable",
            ) from exc
        validated = validate_input(definition, payload)
        self.preflight(db, company_id, definition)

        approval.status = "approved"
        approval.decided_by_user_id = actor_user_id
        approval.decided_at = now
        approval.decision_reason = clean_reason
        execution.approved_by_user_id = actor_user_id
        execution.status = "accepted"
        execution.accepted_at = now
        execution.error_code = None
        execution.error_message = None
        record_audit(
            db,
            company_id=company_id,
            user_id=actor_user_id,
            resource_type="approval",
            resource_id=approval_id,
            action="approval.approved",
            status="approved",
            metadata={"execution_id": execution.execution_id},
        )
        record_audit(
            db,
            company_id=company_id,
            user_id=actor_user_id,
            resource_type="workflow",
            resource_id=execution.execution_id,
            action="execution.accepted",
            status="accepted",
            metadata={"workflow_id": definition.workflow_id},
        )
        try:
            db.commit()
        except Exception:
            db.rollback()
            raise WorkflowExecutionError("Could not persist approval decision.")

        chain = _chain(json.loads(execution.chain_json)) if execution.chain_json else ()
        return self._run_with_attempts(
            db,
            execution,
            definition,
            validated,
            chain=chain,
            depth=int(execution.chain_depth or 0),
        )

    def execution_audit(
        self,
        db: Session,
        *,
        company_id: int,
        execution_id: str,
        approval_id: Optional[str] = None,
    ) -> List[AutomationAuditEvent]:
        ids = [execution_id]
        if approval_id:
            ids.append(approval_id)
        return (
            db.query(AutomationAuditEvent)
            .filter(
                AutomationAuditEvent.company_id == company_id,
                AutomationAuditEvent.resource_type.in_(("workflow", "approval")),
                AutomationAuditEvent.resource_id.in_(ids),
            )
            .order_by(AutomationAuditEvent.id.asc())
            .limit(200)
            .all()
        )


engine = WorkflowEngine()
