"""Central agent registry and lifecycle metadata."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class AgentStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    DEPRECATED = "deprecated"


@dataclass
class AgentDefinition:
    """Immutable-ish metadata for one agent type.

    Only one active version per ``agent_id`` is registered today; ``version``
    is recorded so future versioned rollout can be introduced without changing
    the external API shape.
    """

    agent_id: str
    name: str
    description: str
    version: str
    supported_categories: Tuple[str, ...]
    capabilities: Tuple[str, ...]
    tools: Tuple[str, ...]
    status: AgentStatus = AgentStatus.ACTIVE
    default_enabled: bool = True
    input_contract: Dict[str, Any] = field(default_factory=dict)
    output_contract: Dict[str, Any] = field(default_factory=dict)
    timeout_seconds: Optional[float] = None


class BaseAgent:
    """Interface implemented by every agent implementation."""

    definition: AgentDefinition

    def execute(self, task, tools):  # pragma: no cover - interface declaration
        raise NotImplementedError


class AgentRegistry:
    """Single source of truth for registered agent implementations."""

    def __init__(self) -> None:
        self._agents: Dict[str, BaseAgent] = {}
        self._lock = threading.Lock()

    def register(self, agent: BaseAgent, *, replace: bool = False) -> None:
        definition = agent.definition
        if not definition.agent_id or not definition.agent_id.replace("_", "").isalnum():
            raise ValueError("Agent id must be a non-empty snake_case identifier.")
        if definition.agent_id != definition.agent_id.lower():
            raise ValueError("Agent id must be lowercase.")
        with self._lock:
            if definition.agent_id in self._agents and not replace:
                raise ValueError(f"Agent '{definition.agent_id}' is already registered.")
            self._agents[definition.agent_id] = agent
        logger.info(
            "agent.registry.registered agent_id=%s version=%s status=%s",
            definition.agent_id,
            definition.version,
            definition.status.value,
        )

    def unregister(self, agent_id: str) -> bool:
        with self._lock:
            return self._agents.pop(agent_id, None) is not None

    def set_status(self, agent_id: str, status: AgentStatus) -> None:
        with self._lock:
            agent = self._agents.get(agent_id)
            if agent is None:
                raise KeyError(f"Agent '{agent_id}' is not registered.")
            agent.definition.status = status
        logger.info("agent.registry.status_changed agent_id=%s status=%s", agent_id, status.value)

    def get(self, agent_id: str) -> Optional[BaseAgent]:
        with self._lock:
            return self._agents.get(agent_id)

    def list_agents(self) -> List[BaseAgent]:
        with self._lock:
            return list(self._agents.values())

    def __contains__(self, agent_id: str) -> bool:
        with self._lock:
            return agent_id in self._agents


agent_registry = AgentRegistry()
