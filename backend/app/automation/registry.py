"""Explicit, code-registered workflow definitions.

Only workflows registered here can be validated, enabled or executed. There
is no client-supplied code, shell command, arbitrary URL or dynamic import.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple, Type

from pydantic import BaseModel, ValidationError

from app.automation.errors import WorkflowNotFoundError, WorkflowValidationError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkflowContext:
    """Trusted execution context derived from verified auth or engine state."""

    execution_id: str
    correlation_id: str
    company_id: int
    user_id: Optional[int]
    user_role: str
    workflow_id: str
    attempt: int
    trigger_source: str
    session_id: Optional[str] = None
    parent_execution_id: Optional[str] = None
    chain: Tuple[str, ...] = ()
    chain_depth: int = 0


@dataclass(frozen=True)
class WorkflowInputField:
    name: str
    label: str
    input_type: str = "text"
    required: bool = False
    placeholder: Optional[str] = None
    help_text: Optional[str] = None


@dataclass(frozen=True)
class WorkflowDefinition:
    workflow_id: str
    name: str
    description: str
    version: str
    category: str
    capabilities: Tuple[str, ...]
    side_effect: str  # read_only, notify, sensitive
    requires_approval: bool
    default_enabled: bool
    max_retries: int
    timeout_seconds: float
    input_model: Type[BaseModel]
    input_fields: Tuple[WorkflowInputField, ...] = ()
    allowed_roles: FrozenSet[str] = field(default_factory=lambda: frozenset({"owner", "admin", "agent"}))
    handler: Optional[Callable[..., Dict[str, Any]]] = None
    preflight: Optional[Callable[..., None]] = None


class WorkflowRegistry:
    def __init__(self) -> None:
        self._definitions: Dict[str, WorkflowDefinition] = {}

    def register(self, definition: WorkflowDefinition, *, replace: bool = False) -> None:
        if not definition.workflow_id:
            raise ValueError("Workflow id is required.")
        if definition.workflow_id in self._definitions and not replace:
            raise ValueError(f"Workflow '{definition.workflow_id}' is already registered.")
        if definition.handler is None:
            raise ValueError("Workflow handler is required.")
        self._definitions[definition.workflow_id] = definition
        logger.info(
            "workflow.registry.registered workflow_id=%s version=%s side_effect=%s",
            definition.workflow_id,
            definition.version,
            definition.side_effect,
        )

    def get(self, workflow_id: str) -> WorkflowDefinition:
        definition = self._definitions.get(workflow_id)
        if definition is None:
            raise WorkflowNotFoundError("Workflow not found.")
        return definition

    def maybe_get(self, workflow_id: str) -> Optional[WorkflowDefinition]:
        return self._definitions.get(workflow_id)

    def list(self) -> List[WorkflowDefinition]:
        return list(self._definitions.values())


def validate_input(definition: WorkflowDefinition, payload: Dict[str, Any]) -> BaseModel:
    if not isinstance(payload, dict):
        raise WorkflowValidationError("Workflow input must be an object.")
    try:
        return definition.input_model.model_validate(payload)
    except ValidationError as exc:
        raise WorkflowValidationError("Workflow input validation failed.") from exc


def safe_validation_errors(definition: WorkflowDefinition, payload: Dict[str, Any]) -> List[str]:
    if not isinstance(payload, dict):
        return ["Input must be a JSON object."]
    try:
        definition.input_model.model_validate(payload)
        return []
    except ValidationError as exc:
        errors: List[str] = []
        for item in exc.errors()[:10]:
            loc = ".".join(str(part) for part in item.get("loc", ())) or "input"
            message = str(item.get("msg", "Invalid value"))[:160]
            errors.append(f"{loc}: {message}")
        return errors or ["Workflow input validation failed."]
