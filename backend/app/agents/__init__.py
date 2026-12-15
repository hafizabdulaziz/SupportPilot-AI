"""SupportPilot AI Agent Platform package.

Importing this package registers the built-in tools and agents exactly once
(registration is idempotent, so module reloads in tests are safe).
"""

from app.agents.agents import register_builtin_agents
from app.agents.registry import AgentRegistry, agent_registry
from app.agents.tools import ToolRegistry, register_builtin_tools, tool_registry

register_builtin_tools(tool_registry)
register_builtin_agents(agent_registry)

__all__ = [
    "AgentRegistry",
    "ToolRegistry",
    "agent_registry",
    "tool_registry",
    "register_builtin_agents",
    "register_builtin_tools",
]
