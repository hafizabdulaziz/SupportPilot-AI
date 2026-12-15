# SupportPilot AI Agent Platform (Phase 6)

> Phase 7 adds tenant-scoped Knowledge Base & RAG grounding to every built-in
> agent. See [KNOWLEDGE_BASE.md](KNOWLEDGE_BASE.md) for retrieval, embeddings,
> source citations, untrusted-document handling and operator setup. Live
> business tools remain authoritative and Phase 6 behavior is unchanged.

This document describes the backend-owned AI Agent Platform: agent registry,
orchestration, controlled tools, per-company configuration, security
boundaries, API contracts, persistence and coexistence with the existing n8n
gateway.

## Design principles

* **Backend-owned orchestration.** FastAPI owns agent selection, tool
  execution, timeouts, permission checks, handoff limits, fallback behavior,
  audit metadata and response formatting. The browser only sends a message and
  optional safe identifiers.
* **Tenant isolation by construction.** The executing company always comes
  from the verified access-token session (`get_auth_context`). No agent or tool
  accepts a client-supplied `company_id`. A mismatching `company_id` echo is
  rejected with `403`.
* **No arbitrary code execution.** The only callable tools are explicitly
  registered in `app/agents/tools.py`; there is no dynamic import, eval, shell
  or open-ended plugin loading from user input.
* **Deterministic and grounded.** Built-in agents classify intent locally and
  format responses from tenant-scoped tool output. Responses never invent
  records or claim side effects: `actions_performed` is always `false`.
* **Bounded execution.** Every agent and tool call has a timeout, handoffs are
  depth-limited and loop-checked, and all failures map to safe generic errors.
* **No sensitive logging.** Structured logs include execution/request/company/
  agent/tool identifiers, duration and status. Customer messages, customer or
  order identifiers, tokens, passwords, API keys and webhook secrets are never
  logged.

## Architecture

```
Browser (React)
  -> FastAPI /api/agents/*                 (JWT access token, company + role)
     -> AgentOrchestrator
        -> AgentRegistry                   (5 built-in specialized agents)
        -> CompanyAgentConfig lookup       (company-scoped enable/settings)
        -> intent classification           (deterministic, local)
        -> agent execution (bounded)
           -> ToolRegistry                 (validation, role, timeout, output)
              -> tenant-scoped service     (app/services.py, SessionLocal)
        -> bounded handoff loop            (max depth, loop detection)
        -> controlled fallback             (customer_support on failure/timeout)
        -> audit persistence               (executions + tool executions)
     <- structured response
```

### Built-in agents

| Agent ID | Responsibility | Tool | Category |
|---|---|---|---|
| `customer_support` | General support / FAQ search and controlled fallback | `search_faqs` | `general_support` |
| `order_support` | Order verification, status and modification eligibility | `lookup_order` | `order_issue` |
| `delivery_support` | Delivery status, tracking and confirmed estimates | `lookup_delivery` | `delivery_issue` |
| `refund_support` | Refund/return eligibility evaluation (never issues refunds) | `check_refund_eligibility` | `refund_request` |
| `product_support` | Active product search, pricing and stock | `search_products` | `product_inquiry` |

Agents expose metadata (id, name, description, version, status, capabilities,
supported categories, tools, input/output contracts, enabled/available state
and safe settings). Additional agents can be registered through
`AgentRegistry` without changing the HTTP contract.

### Agent contract

Every agent receives an `AgentTask` containing verified context plus the
customer message and optional order/customer identifiers, and returns an
`AgentResult` with status (`completed` or `handoff`), response text, category,
`context_type`, `requires_human_review`, `actions_performed`, tools used, tool
invocation metadata and an optional structured `HandoffRequest`.

The orchestrator records each dispatch, enforces the per-agent timeout,
processes structured handoffs with visited-agent loop detection and a
`agent_max_handoffs` bound, and falls back to `customer_support` on eligible
specialist failure/timeout when handoff/fallback is enabled for the company.
Fallback responses are flagged with `fallback_used=true` and
`requires_human_review=true`.

### Tool contract

Each tool is declared with a name, description, version, Pydantic input model,
Pydantic output model, allowed roles, handler and optional timeout. Execution:

1. Resolves the registered tool (unknown tools fail closed).
2. Checks the authenticated role (execution allowed for `owner`, `admin`,
   `agent`; `analyst` is read-only).
3. Validates input with `extra="forbid"`, rejecting smuggled fields.
4. Runs the handler in a worker thread with its own short-lived `SessionLocal`,
   using `company_id` from the trusted `ToolContext`.
5. Enforces the tool timeout via `ThreadPoolExecutor`.
6. Validates structured output and bounds context size.
7. Maps all failures to safe tool errors and records audit metadata.

Built-in tools wrap existing tenant-scoped functions in `app/services.py` so
business rules (ownership verification, refund policy, etc.) are not
duplicated.

## API endpoints

All endpoints require a valid JWT access token. The company and role come from
the verified session/membership.

| Method | Path | Roles | Purpose |
|---|---|---|---|
| `GET` | `/api/agents` | any authenticated member | List agents with this company's `enabled`/`available`/`settings`; optional `?available_only=true`. |
| `GET` | `/api/agents/{agent_id}` | any authenticated member | Get one agent's safe metadata and company configuration. |
| `PUT` | `/api/agents/{agent_id}/config` | `owner`, `admin` | Enable/disable an agent and update allow-listed settings (`handoff_enabled`) for the current company only. |
| `POST` | `/api/agents/execute` | `owner`, `admin`, `agent` | Execute an explicit or auto-routed agent. |
| `GET` | `/api/agents/executions` | any authenticated member | List recent execution metadata for the current company (`limit` 1-100). |
| `GET` | `/api/agents/executions/{execution_id}` | any authenticated member | Get one execution's metadata; cross-company IDs return `404`. |

### Execution request

```json
{
  "message": "Please check my order status",
  "agent_id": "order_support",
  "order_id": "ORD-1042",
  "customer_id": "CUST-1001",
  "category": "order_issue",
  "company_id": 1
}
```

Only `message` is required. `category` (if supplied) must be one of the
existing valid categories. `agent_id` must be a registered snake-case agent id.
`company_id` is optional and only accepted when it matches the session
company; otherwise the request is rejected with `403`.

### Execution response

```json
{
  "success": true,
  "status": "completed",
  "execution_id": "...",
  "request_id": "...",
  "agent_id": "order_support",
  "category": "order_issue",
  "response": "Order ORD-1042 is currently 'processing'...",
  "context_type": "order_details",
  "requires_human_review": false,
  "actions_performed": false,
  "fallback_used": false,
  "handoff_count": 0,
  "tools_used": ["lookup_order"],
  "duration_ms": 12
}
```

### Safe error mapping

| Condition | HTTP | Detail |
|---|---|---|
| Missing/invalid authentication | `401` | Existing auth errors |
| Role not permitted / company mismatch | `403` | Generic permission or context mismatch |
| Unknown agent, unknown execution (or cross-tenant execution) | `404` | `Agent not found.` / `Execution not found.` |
| Explicit or configured agent disabled | `409` | `Agent is not available for this company.` |
| No active enabled agent available | `503` | `No support agent is currently available.` |
| Handoff/agent failure | `502` | Generic coordination/execution failure |
| Timeout | `504` | `Agent request timed out. Please try again later.` |
| Validation failure | `422` | Existing FastAPI validation contract |

Internal exception text, tenant data and provider details are never returned.

## Per-company configuration

`company_agent_configs` stores per-(company, agent) rows with `enabled`,
allow-listed JSON `settings` (`handoff_enabled: bool`, default `true`) and
`updated_by_user_id`. If no row exists, the agent uses its registry default
(all built-ins enabled).

Settings are validated through `AgentSettingsSchema` with extra fields
forbidden. Configuration changes are visible only to the owning company and
are logged with company id, agent id, enabled flag and user id (no secrets or
message content).

## Persistence and migration

Phase 6 adds three new tables only; existing tables are unchanged:

* `company_agent_configs` — company/agent enablement and settings.
* `agent_executions` — execution metadata (`execution_id`, `request_id`,
  `company_id`, `user_id`, `session_id`, requested/actual agent, category,
  status, success, context type, `requires_human_review`, `actions_performed`,
  `fallback_used`, `handoff_count`, tools used, error code, duration and
  timestamps). Customer messages and response bodies are intentionally not
  stored.
* `agent_tool_executions` — one row per tool invocation attempt (execution id,
  company id, agent id, tool name, status, error code, duration).

Tables are created automatically by the existing `Base.metadata.create_all` on
startup. No destructive migration or seed data is required. For managed
deployment databases, generate a normal additive Alembic/DDL migration for
these three tables.

## Relation to n8n

The existing `/api/support/message` gateway and `n8n/workflow.json` remain
unchanged and continue to be covered by `backend/tests/test_n8n_security.py`.
The new frontend calls `/api/agents/execute`; the legacy gateway stays
available for existing integrations. There are no duplicate orchestration
loops inside one request: the legacy path delegates to n8n, while the agent
path executes locally in FastAPI. The n8n workflow's internal context lookup
still uses `/api/support/context` with API-key auth for compatibility.

## Configuration

Add to `backend/.env` (optional; defaults shown):

```
AGENT_TIMEOUT_SECONDS=15
AGENT_TOOL_TIMEOUT_SECONDS=5
AGENT_MAX_HANDOFFS=2
```

Values are bounded internally (timeouts capped, handoff count clamped to
0-10). No AI provider credentials are required for the built-in deterministic
agents.

## Frontend integration

* `frontend/src/services/agentService.ts` wraps `/api/agents`,
  `/api/agents/execute` and `/api/agents/{id}/config` with the authenticated
  request helper. It never sends `company_id`.
* The chat workspace loads available agents per authenticated company, offers
  auto routing or an explicit available agent, shows agent/tool/fallback/review
  badges on assistant messages, and disables execution for read-only roles.
* Owners and admins can open the Agent Configuration panel to enable/disable
  agents and toggle controlled fallback for the current company.
* `n8nService.ts` and its compatibility tests remain intact.

## Verification

```bash
# Backend (from backend/)
python -m pytest -q

# Agent platform tests only
python -m pytest tests/test_agent_platform.py -q

# Frontend (from frontend/)
npm test
npm run build
```

`backend/tests/test_agent_platform.py` covers registry/extension, specialized
agent execution through real orchestration, tool validation/role/timeout/output
failures, handoff loop and depth prevention, controlled fallback and timeout
mapping, multi-company configuration isolation, role enforcement, cross-tenant
data non-disclosure, spoofed `company_id` rejection, audit persistence and
log redaction of tokens/messages/identifiers.
