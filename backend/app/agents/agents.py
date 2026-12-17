"""Specialized built-in support agents.

Each agent has one clear responsibility, one allowed tool and a known input /
output contract. The agent decides nothing about tenant identity or arbitrary
code execution: the orchestrator provides verified context and the tool
registry enforces input validation, permissions, timeouts and tenant scoping.
"""

from __future__ import annotations

from typing import Callable

from app.agents.contracts import (
    AgentResult,
    AgentTask,
    AgentTimeoutError,
    AutomationActionResult,
    ToolExecutionError,
    ToolInvocationSummary,
    ToolPermissionError,
    ToolTimeoutError,
)
from app.agents.formatters import FORMATTERS
from app.agents.conversation import conversational_reply
from app.agents.rag import synthesize_with_knowledge
from app.agents.registry import AgentDefinition, AgentRegistry, AgentStatus, BaseAgent
from app.agents.tools import ToolContext, ToolOutput, ToolRegistry

_INPUT_CONTRACT = {
    "fields": {
        "message": {"type": "string", "required": True, "max_length": 2000},
        "customer_id": {"type": "string", "required": False, "max_length": 50},
        "order_id": {"type": "string", "required": False, "max_length": 50},
    },
    "additional_properties": False,
}

_OUTPUT_CONTRACT = {
    "fields": {
        "success": "boolean",
        "status": "completed",
        "agent_id": "string",
        "category": "string",
        "response": "string",
        "context_type": "string|null",
        "requires_human_review": "boolean",
        "actions_performed": "boolean",
        "tools_used": "string[]",
        "fallback_used": "boolean",
        "handoff_count": "integer",
    }
}


class ToolAgent(BaseAgent):
    """Agent implementation that performs one grounded business capability."""

    def __init__(
        self,
        definition: AgentDefinition,
        tool_name: str,
        formatter: Callable[[ToolOutput], str],
    ) -> None:
        self.definition = definition
        self.tool_name = tool_name
        self.formatter = formatter

    def execute(self, task: AgentTask, tools: ToolRegistry) -> AgentResult:
        tool_context = ToolContext(
            execution_id=task.execution_id,
            request_id=task.request_id,
            company_id=task.company_id,
            user_id=task.user_id,
            user_role=task.user_role,
            session_id=task.session_id,
        )
        payload = {
            "message": task.message,
            "customer_id": task.customer_id,
            "order_id": task.order_id,
        }
        try:
            tool_result = tools.execute(self.tool_name, tool_context, payload)
        except ToolTimeoutError as exc:
            raise AgentTimeoutError(
                "Agent tool execution timed out.", error_code="tool_timeout"
            ) from exc
        except ToolExecutionError:
            raise
        output = tool_result.output
        response_text = self.formatter(output)
        (
            response_text,
            sources,
            grounding_status,
            replaced_base,
        ) = synthesize_with_knowledge(
            base_response=response_text,
            task=task,
            tool_output=output,
        )
        requires_review = bool(output.requires_human_review and not replaced_base)
        tool_invocations = [
            ToolInvocationSummary(
                tool_name=tool_result.tool_name,
                status="completed",
                duration_ms=tool_result.duration_ms,
            )
        ]
        tools_used = [tool_result.tool_name]
        automation_actions = []
        actions_performed = False
        overall_success = bool(output.success)

        if task.automation_workflow_id:
            if "run_automation_workflow" not in self.definition.tools:
                raise ToolPermissionError(
                    "Agent is not authorized to run automation workflows.",
                    tool_name="run_automation_workflow",
                )
            auto_result = tools.execute(
                "run_automation_workflow",
                tool_context,
                {
                    "workflow_id": task.automation_workflow_id,
                    "input": dict(task.automation_input or {}),
                },
            )
            auto_output = auto_result.output
            auto_context = dict(auto_output.context or {})
            auto_status = str(auto_context.get("automation_status") or "failed")
            auto_execution_id = str(auto_context.get("execution_id") or "") or None
            auto_success = bool(auto_output.success)
            requires_review = requires_review or bool(auto_output.requires_human_review)
            actions_performed = bool(
                auto_context.get("actions_performed") and auto_status == "completed"
            )
            overall_success = overall_success and auto_success
            automation_actions.append(
                AutomationActionResult(
                    workflow_id=str(
                        auto_context.get("workflow_id") or task.automation_workflow_id
                    ),
                    execution_id=auto_execution_id,
                    status=auto_status,
                    requires_approval=bool(auto_context.get("requires_approval")),
                    approval_id=(
                        str(auto_context.get("approval_id"))
                        if auto_context.get("approval_id")
                        else None
                    ),
                    error_code=(
                        str(auto_context.get("error_code"))
                        if auto_context.get("error_code")
                        else None
                    ),
                )
            )
            tools_used.append(auto_result.tool_name)
            tool_invocations.append(
                ToolInvocationSummary(
                    tool_name=auto_result.tool_name,
                    status="completed" if auto_success else "failed",
                    duration_ms=auto_result.duration_ms,
                    error_code=(
                        str(auto_context.get("error_code"))
                        if auto_context.get("error_code")
                        else None
                    ),
                )
            )
            workflow_label = str(
                auto_context.get("workflow_id") or task.automation_workflow_id
            )
            if auto_status == "completed":
                automation_line = (
                    f"Automation workflow '{workflow_label}' completed"
                    + (f" (execution {auto_execution_id})." if auto_execution_id else ".")
                )
            elif auto_status == "requires_approval":
                automation_line = (
                    f"Automation workflow '{workflow_label}' requires human approval "
                    "before it can run."
                )
            else:
                automation_line = (
                    f"Automation workflow '{workflow_label}' did not complete "
                    f"(status: {auto_status})."
                )
            response_text = f"{response_text} {automation_line}".strip()[:4000]

        return AgentResult(
            agent_id=self.definition.agent_id,
            status="completed",
            success=overall_success,
            category=task.category,
            response=response_text,
            context_type=output.context_type,
            requires_human_review=requires_review,
            actions_performed=actions_performed,
            tools_used=tuple(tools_used),
            tool_invocations=tuple(tool_invocations),
            sources=sources,
            grounding_status=grounding_status,
            automation_actions=tuple(automation_actions),
        )


class CustomerSupportAgent(ToolAgent):
    """General support agent with deterministic conversational handling.

    Greetings, introductions and meta questions never enter the FAQ tool and
    never trigger a human handoff. Real support questions keep the existing
    FAQ + tenant knowledge path unchanged.
    """

    def execute(self, task: AgentTask, tools: ToolRegistry) -> AgentResult:
        reply = conversational_reply(task.message)
        if reply is not None:
            return AgentResult(
                agent_id=self.definition.agent_id,
                status="completed",
                success=True,
                category=task.category,
                response=reply,
                context_type="conversation",
                requires_human_review=False,
                actions_performed=False,
                tools_used=(),
                tool_invocations=(),
                sources=(),
                grounding_status="not_applicable",
            )
        return super().execute(task, tools)


def _definition(
    agent_id: str,
    name: str,
    description: str,
    category: str,
    capabilities: tuple[str, ...],
    tool_name: str,
    extra_tools: tuple[str, ...] = (),
) -> AgentDefinition:
    return AgentDefinition(
        agent_id=agent_id,
        name=name,
        description=description,
        version="1.0.0",
        supported_categories=(category,),
        capabilities=capabilities,
        tools=(tool_name, *extra_tools),
        status=AgentStatus.ACTIVE,
        default_enabled=True,
        input_contract=_INPUT_CONTRACT,
        output_contract=_OUTPUT_CONTRACT,
    )


def build_builtin_agents() -> list[ToolAgent]:
    specs = [
        _definition(
            "customer_support",
            "Customer Support Agent",
            "Handles general support questions using company FAQ knowledge and acts as the controlled fallback when a specialist agent is unavailable.",
            "general_support",
            ("general_support", "faq_search", "fallback_support", "automation_requests"),
            "search_faqs",
            extra_tools=("run_automation_workflow",),
        ),
        _definition(
            "order_support",
            "Order Support Agent",
            "Verifies and explains order status, items and modification eligibility for the authenticated company.",
            "order_issue",
            ("order_lookup", "order_verification", "modification_policy"),
            "lookup_order",
        ),
        _definition(
            "delivery_support",
            "Delivery Support Agent",
            "Explains tenant-scoped delivery status, tracking details and confirmed delivery estimates without inventing missing data.",
            "delivery_issue",
            ("delivery_status", "tracking_lookup", "delivery_estimates"),
            "lookup_delivery",
        ),
        _definition(
            "refund_support",
            "Refund and Returns Agent",
            "Evaluates refund and return eligibility against the company policy and ordered records without issuing refunds directly.",
            "refund_request",
            ("refund_eligibility", "return_policy", "order_verification"),
            "check_refund_eligibility",
        ),
        _definition(
            "product_support",
            "Product Information Agent",
            "Searches active products for the authenticated company and presents confirmed pricing, stock and descriptions.",
            "product_inquiry",
            ("product_search", "stock_availability", "product_details"),
            "search_products",
        ),
    ]
    built: list[ToolAgent] = []
    for spec in specs:
        agent_class = CustomerSupportAgent if spec.agent_id == "customer_support" else ToolAgent
        built.append(
            agent_class(
                definition=spec,
                tool_name=spec.tools[0],
                formatter=FORMATTERS[spec.tools[0]],
            )
        )
    return built


def register_builtin_agents(registry: AgentRegistry) -> None:
    for agent in build_builtin_agents():
        registry.register(agent, replace=True)
