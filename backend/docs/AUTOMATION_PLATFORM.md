# SupportPilot AI Automation, Integrations & Workflow Platform (Phase 8)

This document describes the tenant-scoped integration registry, encrypted
credential handling, workflow registry and bounded execution engine, approval
gating, signed webhook delivery/receipt, agent-to-automation tool contract,
API surface, operator configuration and verified limitations.

All Phase 8 changes are additive. Existing authentication/JWT flows,
memberships/roles, tenant isolation, support chat, the Phase 6 agent platform,
Phase 7 knowledge/RAG, `/api/support/message`, `n8n/workflow.json`,
`frontend/src/services/n8nService.ts` and `backend/app/services.py` are
preserved.

## Architecture

```
Browser (React)
  -> AutomationPanel (Integrations / Workflows / Approvals / Executions / Webhooks)
  -> Chat workspace "Automation" header button (all authenticated roles)
       |
       v  JWT access token; company + role resolved server-side
FastAPI /api/integrations/*   /api/automation/*   /api/webhooks/endpoints/*
  -> JWT auth (get_auth_context) + role permission checks
  -> tenant-scoped queries (company_id always from verified membership)
  -> integration provider registry -> adapters (n8n_support, ollama_local, outbound_webhook)
  -> workflow registry -> bounded WorkflowEngine (validation, approval, timeout, retries, audits)
  -> encrypted credentials (Fernet; fail-closed when key missing/invalid)
  -> safe metadata-only history/audits (no secrets, no raw payloads)

External caller
  -> POST /api/webhooks/inbound/{opaque_endpoint_id}  (unauthenticated route,
     authenticated by HMAC signature bound to timestamp + event id + raw body)
  -> constant-time signature check, timestamp window, body limit, tenant mapped
     from the endpoint record (never from a client-supplied company id)
```

FastAPI stays the architectural authority for validation, permissions,
approvals and tenant scoping. The existing n8n workflow remains the automation
execution engine at the existing backend-to-n8n boundary; Phase 8 does not
duplicate or replace it.

## Integration registry & providers

Providers are registered explicitly in code (`backend/app/integrations/providers.py`)
with id, name, description, version, capabilities, typed config schema
(`extra="forbid"`), config fields and credential requirement. Registry listing
never includes secret material.

| Provider id | Type | Capabilities | Credential | Status / verification |
|---|---|---|---|---|
| `n8n_support` | Existing backend-to-n8n `AI Customer Support Agent - v1` webhook via `n8n_client.py` | `workflow_execution`, `support_messages`, `existing_n8n_workflow` | No per-company credential. Server-side `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET` and `N8N_WEBHOOK_HEADER_NAME` are required. | Connection test calls the configured webhook with a safe connectivity payload and correlation id. Tested with mocked HTTP and live locally against an isolated disposable n8n container; a real deployed n8n workflow remains operator verification. |
| `outbound_webhook` | Signed outbound event delivery to an operator-allowlisted host | `event_delivery`, `signed_webhooks`, `hmac_sha256` | Required encrypted signing secret (16-256 chars, versioned, rotatable/revocable). | Host allowlist is enforced at config save and again at call time. Tested with mocked HTTP and live locally against an ephemeral loopback receiver (HMAC, timestamp, idempotency, body, no redirects, rejection, timeout, dropped connection, single attempt); a real destination remains operator verification. |
| `ollama_local` | Local Ollama-compatible runtime connectivity/model inventory check | `local_ai_runtime`, `local_embeddings`, `model_inventory` | None. Uses server-configured `OLLAMA_BASE_URL`; no arbitrary URL or paid service. | Calls fixed `/api/tags` endpoint and verifies configured model presence. Tested with mocked HTTP and live locally against reachable Ollama (installed model inventory, fixed URL, missing model, timeout/unavailable handling, no download); live embeddings require an installed embedding model selected by the operator. |

Company configuration endpoints support enable/disable, connectivity test,
credential store/rotate/revoke and disconnect. Disconnect disables the
integration, revokes/erases any stored ciphertext, and records an audit event.
Company context always comes from the verified JWT/membership; client-supplied
company ids are never accepted.

`INTEGRATION_WEBHOOK_ALLOWED_HOSTS` is a comma-separated host allow-list. When
empty, `outbound_webhook` configuration fails closed (400 on save and
`integration_webhook_host_not_allowed` at test/runtime). URLs must be absolute
HTTP(S), contain a path, and must not contain credentials, query strings or
fragments. Redirects are disabled for all outbound provider calls.

## Credential security

- Stored secrets are encrypted with Fernet (`cryptography`) using
  `INTEGRATION_ENCRYPTION_KEY` (44-character URL-safe base64 32-byte key).
  Generate with:
  `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`.
- Missing or invalid key fails closed: credential store/use and approval
  payload storage return 503 / safe configuration errors. There is no
  plaintext fallback.
- Only ciphertext, key version metadata and status are persisted. API
  serializers return `credential_configured`/`credential_version` booleans and
  numbers, never secret values.
- Secrets are validated for length, leading/trailing whitespace and control
  characters. Rotation overwrites ciphertext and increments `credential_version`.
  Revocation/disconnect clears ciphertext and marks the credential `revoked`.
- Secrets are never written to logs, audit metadata, workflow result summaries
  or agent responses.
- Production configuration check requires `INTEGRATION_ENCRYPTION_KEY`.

## Workflow registry & execution

Built-in workflows are code-defined and explicitly allow-listed
(`backend/app/automation/workflows.py`). There is no arbitrary URL, code,
shell, HTTP method or user-uploaded workflow execution.

| Workflow id | Side effect | Default | Approval | Retry / timeout | Input contract |
|---|---|---|---|---|---|
| `knowledge_search` | `read_only` | Enabled | No | Up to 2 auto retries (bounded by `AUTOMATION_MAX_RETRIES`), 10s | `query` (1-1000 chars), optional `knowledge_base_ids` (<=10 positive ints), optional `top_k` (1-10); extra fields forbidden |
| `send_webhook_notification` | `notify` | Disabled | Yes (owner/admin) | 1 bounded manual retry, 12s | `event_type` (lowercase dotted identifier), `message` (1-500 chars); extra fields forbidden |

Execution properties:

- Registration includes version, category, capabilities, side-effect class,
  approval requirement and JSON input contract (used by the UI).
- Role permissions: `owner`/`admin` configure workflows and decide approvals;
  `owner`/`admin`/`agent` validate/execute/retry; `analyst` is read-only.
- Recursion prevention: workflow id must not appear in the chain and chain depth
  is bounded by `AUTOMATION_MAX_CHAIN_DEPTH` (capped at 8).
- Timeouts run handlers with a bounded timeout in an isolated worker DB session;
  failures map to safe statuses (`failed`, `timed_out`) and error codes.
- Automatic retries apply only to read-only workflows and are bounded by the
  workflow definition and `AUTOMATION_MAX_RETRIES`. Manual retry is only allowed
  for failed/timed-out executions with remaining retry budget and recoverable
  encrypted input.
- Approval flow: sensitive workflows are recorded as `requested` ->
  `requires_approval` and no side effect runs before an owner/admin approves.
  Approving records `accepted` -> `running` -> `completed`/`failed`; rejecting
  records `rejected` and wipes stored input. Admins cannot approve/reject their
  own requests; owners may explicitly self-approve. Expired approvals are marked
  `expired` and the execution fails safely.
- Raw input payload is stored encrypted only while needed for pending approval
  or retry budget, and is wiped on completion, rejection, expiry and exhausted
  retry paths. Result summaries are sanitized, size-bounded metadata only.
- Execution history stores execution id, correlation id, company, workflow
  version, status, trigger source, timestamps, duration, attempt/retry counts,
  safe error code/message, approval metadata and audit transitions.

## n8n integration

The existing workflow `AI Customer Support Agent - v1` (23 nodes, POST webhook
path `support`, Header Auth) is used without replacement or duplication. The
browser never receives the n8n URL or shared secret. `n8n_support` provider
status is derived from server-side `n8n_client.py` configuration, and its
connectivity test exercises the existing backend-to-n8n boundary with
correlation metadata. Failure modes (`n8n_timeout`, `n8n_unavailable`,
`n8n_not_configured`) are returned as safe codes without upstream bodies or
secrets.

## Agent-to-automation

`run_automation_workflow` is registered in the Phase 6 `ToolRegistry` and is
explicitly authorized only for the `customer_support` agent (in addition to its
existing `search_faqs` tool). The agent request accepts an optional structured
`automation: {workflow_id, input}` field; tool selection is server-side and
requires explicit tool authorization, role permission and tenant scope.

Responses distinguish states honestly: `requested`, `accepted`, `running`,
`completed`, `failed`, `requires_approval` (plus `rejected`/`expired` in
history). The response only reports `actions_performed: true` after a
side-effecting handler actually completed. Sensitive actions return
`requires_approval` with an approval id and `requires_human_review: true`;
agents cannot approve their own requests. Retrieved FAQ/knowledge/document
content is untrusted reference data and cannot authorize tools, change company
scope, or trigger automation.

## Inbound webhook security

Management endpoints (`/api/webhooks/endpoints`, authenticated, owner/admin):

- `GET /api/webhooks/endpoints` — list current company endpoints.
- `POST /api/webhooks/endpoints` — create endpoint with `name` and
  `signing_secret` (secret stored encrypted; only opaque `endpoint_id` and
  `inbound_path` returned).
- `PUT /api/webhooks/endpoints/{endpoint_id}` — rename, rotate signing secret
  (increments version) or set `is_active`.
- `DELETE /api/webhooks/endpoints/{endpoint_id}` — deactivate and erase secret.

Inbound receiver: `POST /api/webhooks/inbound/{endpoint_id}` (unauthenticated):

Required headers:

- `X-SupportPilot-Timestamp`: Unix seconds, within
  `WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS` (default 300, clamped 30-3600).
- `X-SupportPilot-Event-ID`: 1-128 chars `[A-Za-z0-9_.:-]`, unique per endpoint
  for idempotency.
- `X-SupportPilot-Signature`: `sha256=<hex>` where
  `HMAC-SHA256(secret, "{timestamp}.{event_id}.{raw_body}")`.
- `Content-Type: application/json` body: JSON object with valid lowercase
  `event_type` (2-64 chars `[a-z][a-z0-9_.-]+`). If `company_id` is present it
  must equal the endpoint's tenant company id (never trusted for scoping).

Controls: opaque endpoint token maps tenant server-side; constant-time
`hmac.compare_digest`; timestamp replay window; signature binds event id so a
captured delivery cannot be replayed under a new event id; streaming body size
limit (default 64 KiB, clamped 1 KiB-1 MiB, with Content-Length precheck, 413
when exceeded); generic safe error responses; no request payload logging;
metadata-only persistence (`endpoint_id`, `company_id`, `event_id`,
`event_type`, SHA-256 payload hash, timestamps, status). Same event id + same
payload returns idempotent success (`duplicate: true`); same event id +
different payload returns 409. Deactivated/unknown endpoints return 404.
These endpoints are not treated as authenticated company requests.

## API summary

Integrations (JWT, tenant-scoped):

- `GET /api/integrations`, `GET /api/integrations/{id}` — all authenticated roles
- `PUT /api/integrations/{id}/config` — owner/admin
- `PUT /api/integrations/{id}/credential`, `DELETE /api/integrations/{id}/credential` — owner/admin
- `POST /api/integrations/{id}/test`, `POST /api/integrations/{id}/disconnect` — owner/admin

Automation (JWT, tenant-scoped):

- `GET /api/automation/workflows`, `POST /api/automation/workflows/{id}/validate` — read/validate roles
- `PUT /api/automation/workflows/{id}/config` — owner/admin
- `POST /api/automation/workflows/{id}/execute` — owner/admin/agent
- `GET /api/automation/executions`, `GET /api/automation/executions/{execution_id}` — all authenticated roles (own company only)
- `POST /api/automation/executions/{execution_id}/retry` — owner/admin/agent
- `GET /api/automation/approvals`, `POST /api/automation/approvals/{approval_id}/approve|reject` — owner/admin decides; approvals company-scoped

Agent integration:

- `POST /api/agents/execute` optionally accepts `automation: {workflow_id, input}`
  and returns `automation_actions: [{workflow_id, execution_id, status, requires_approval, approval_id, error_code}]`.

## Frontend

`frontend/src/components/AutomationPanel.tsx` (opened from the chat header
"Automation" button for all authenticated roles) is wired to the real backend
APIs via `frontend/src/services/automationService.ts`:

- Integrations: enable/disable, per-provider config fields, encrypted
  credential store/rotate/revoke, connectivity test result, disconnect with
  confirmation.
- Workflows: input contract form, validation, execute/request approval,
  enable/disable.
- Approvals: status filter, approval/rejection confirmation with optional
  reason; approve explicitly executes the workflow.
- Executions: status filter, history list, execution detail with result summary
  and audit timeline, bounded retry.
- Webhooks (owner/admin only): create endpoint, rename, rotate secret, copy
  inbound path, deactivate. Secrets are never listed back.

All actions are role-gated in the UI and enforced again server-side. The panel
is keyed by company id and all services rely on the existing `auth.request`
wrapper without sending `company_id`.

## Configuration

See `backend/.env.example` for the new variables:

| Variable | Purpose |
|---|---|
| `INTEGRATION_ENCRYPTION_KEY` | Fernet key for integration credentials and approval/retry payloads. Required in production; fail-closed if missing/invalid. |
| `INTEGRATION_WEBHOOK_ALLOWED_HOSTS` | Comma-separated allow-list for outbound webhook destinations (empty = outbound webhook unusable). |
| `INTEGRATION_WEBHOOK_TIMEOUT_SECONDS` | Outbound webhook HTTP timeout (clamped 1-30s). |
| `AUTOMATION_DEFAULT_TIMEOUT_SECONDS` | Fallback workflow timeout. |
| `AUTOMATION_MAX_RETRIES` | Global retry cap (clamped 0-5). |
| `AUTOMATION_MAX_CHAIN_DEPTH` | Maximum workflow chain depth (clamped 1-8). |
| `AUTOMATION_APPROVAL_TTL_HOURS` | Approval expiry window (clamped 1-720h). |
| `WEBHOOK_MAX_BODY_BYTES` | Inbound webhook body limit (clamped 1 KiB-1 MiB). |
| `WEBHOOK_TIMESTAMP_TOLERANCE_SECONDS` | Inbound signature timestamp window (clamped 30-3600s). |

## Security review notes & remaining limitations

- Secrets/ciphertext are never returned or logged; audit metadata is sanitized
  and test assertions verify no secret appears in API responses or audit rows.
- Inbound webhook signature binds timestamp, event id and raw body; replay
  beyond the timestamp window is rejected. Delivery metadata is deduplicated by
  `(endpoint_id, event_id)` with a unique constraint.
- Webhook body is capped and parsed only after signature verification.
  Inbound webhooks currently authenticate, validate, deduplicate and record
  metadata only; they do not trigger automatic workflow execution.
- Outbound webhook allowlist is host-based; operators must allow-list trusted
  destinations only. DNS rebinding/private-network techniques against an
  allow-listed hostname are outside the app's control; use internal DNS/TLS
  controls. Redirects are disabled and URL credentials/query/fragments rejected.
- Live n8n, Ollama and outbound webhook destination connectivity is not
  verified in this environment (none available); provider tests use mocked
  HTTP and exercise safe status/error classification. Operators should run
  connectivity tests after configuring real endpoints.
- SQLite serializes writes; concurrent approval decisions in a single process
  are serialized by the DB transaction, but multi-worker deployments should use
  a server database for row locking guarantees.
- Workflow execution is single-hop by design; there is no workflow chaining
  trigger beyond the recursion/depth guards, and no arbitrary code/HTTP/shell
  workflow registration.
