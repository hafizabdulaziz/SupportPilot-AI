# SupportPilot AI Company Administration & Operations Dashboard (Phase 9)

This document describes the company profile and team administration APIs, the
tenant-scoped operations dashboard, analytics and unified activity view, the
frontend navigation, role permissions, data sources, database changes, tenant
isolation and operational limitations.

All Phase 9 changes are additive. Existing authentication/JWT behavior,
company switching, memberships, agent execution, knowledge/RAG, automation and
integration behavior from Phases 5-8 are unchanged.

## Architecture

```
Browser (React)
  -> WorkspaceNav (Dashboard | Support | Agents | Knowledge | Automation | Team | Company | Activity)
  -> DashboardView / TeamView / CompanySettingsView / ActivityView (full views)
  -> existing chat workspace + agent/knowledge/automation panels preserved
       |
       v  JWT access token; company + role resolved from the verified session
FastAPI /api/company/*   /api/dashboard/*
  -> get_auth_context (token -> session -> active membership -> active company)
  -> role checks (read: any member; manage: owner/admin)
  -> company-scoped SQL queries only (company id never accepted from the client)
  -> bounded aggregates, windowed analytics, merged audited activity
  -> CompanyAuditEvent (safe metadata only) for company/membership changes
```

## Company management

- `GET /api/company` returns the current company profile for the authenticated
  session: id, name, slug, status, created/updated timestamps, current
  membership id/role/status and member count.
- `PUT /api/company` (owner/admin) updates `name` (1-120 chars) and/or `slug`
  (2-60 chars, `^[a-z0-9][a-z0-9-]*$`, unique). `status` is operator-managed and
  is not editable through the API. Unknown fields are rejected (422).
- Company context always comes from the access token membership. No request
  schema contains `company_id`.
- Multi-company users keep the existing `/api/auth/switch-company` mechanism;
  no second switcher was introduced. Views are keyed by company id and reset on
  switch so the previous tenant's data is never shown.

## Team and membership lifecycle

Existing model: `company_memberships` (`role`: owner/admin/agent/analyst,
`status`: active/suspended/pending_invite, unique `(user_id, company_id)`).

| Endpoint | Roles | Behavior |
|---|---|---|
| `GET /api/company/members` | any member | List memberships with email, role, status, timestamps, `is_self`. |
| `POST /api/company/members` | owner/admin (admin cannot invite admins) | Creates a `pending_invite` membership for an **existing** user by email. Duplicate membership -> 409, unknown account -> 404, self-invite -> 400. |
| `PUT /api/company/members/{id}` | owner/admin | Change role and/or status (active/suspended/revoked). Company-scoped lookup (404 across tenants). |
| `DELETE /api/company/members/{id}` | owner/admin | Revoke membership (row kept with `status=revoked` for audit; access ends immediately). |
| `GET /api/company/invitations` | authenticated user | The caller's own pending invitations across companies (user-scoped, never another user's). |
| `POST /api/company/invitations/{id}/accept\|decline` | invitee only | Accept -> active, decline -> revoked. Verified against the caller's user id. |

Rules enforced by the backend:

- Self-modification is blocked: no self role change, self-suspension or
  self-revocation (avoids unsafe self-demotion).
- Admins can only manage agent/analyst memberships and assign agent/analyst.
  Only owners can grant `owner`/`admin` or modify owners/admins.
- Final-owner protection: a company can never lose its last active owner via
  role change, suspension or revocation (409).
- Suspension/revocation takes effect on the next request because
  `get_auth_context` re-validates membership status every time.
- No email is sent (no email delivery service exists) and there is no
  self-service signup: invitations are for users who already have an account
  and can log in with an active membership somewhere. The invited user sees
  the invitation in their own Team view. This is a documented delivery
  limitation, not a simulated email.

## Dashboard

`GET /api/dashboard/summary?days=7|30|90` returns only real persisted data for
the authenticated company:

- Team: total members, active members, pending invitations, active owners.
- Agents: execution totals by status, human-review count, last execution time
  (`agent_executions`).
- Workflows: execution totals by status, awaiting-approval count, pending
  approvals (`workflow_executions`, `workflow_approvals`).
- Knowledge: bases, documents by processing status, chunks, retrieval logs
  (`knowledge_bases`, `knowledge_documents`, `knowledge_chunks`,
  `knowledge_retrieval_logs`).
- Integrations: per-provider enablement, derived status and last connectivity
  result (no external calls, no secrets).
- Webhooks: active endpoints and accepted deliveries (`webhook_endpoints`,
  `webhook_deliveries`).
- Recent activity (latest 10 safe events).
- `unavailable_metrics`: conversation aggregation and resolved/open metrics are
  explicitly reported as **not aggregated**: conversations and messages are
  persisted server-side, but this dashboard does not aggregate them and no
  resolution state exists. The dashboard never shows a fabricated zero for
  them.

## Analytics

`GET /api/dashboard/analytics?days=1..90` returns one point per day with agent
executions/failures, workflow executions/failures, knowledge retrievals and
approvals requested. Aggregation is done in SQL (`COUNT` grouped by date) with
a company filter and a bounded date window; no execution history is loaded to
compute totals. Missing days are filled with zero only where the underlying
source is tracked.

## Unified activity / audit

`GET /api/dashboard/activity?limit=1..100&offset=0..1000&days=1..365&type=...`
merges bounded, company-scoped queries (never loads all history):

| Type | Source |
|---|---|
| `company`, `membership` | `company_audit_events` (owner/admin only) |
| `automation`, `integration`, `webhook`, `approval` | `automation_audit_events` |
| `agent` | `agent_executions` |
| `knowledge` | `knowledge_documents` |

Each item exposes a safe summary, status, actor email and timestamp. Raw
payloads, secrets, credentials, customer messages and request/response bodies
are never included. Agents/analysts see operational events only; requesting a
company/membership filter as a non-owner/admin returns 403. Pagination is a
bounded merge: each source is queried for at most `offset+limit+1` rows
(capped), merged newest-first, then sliced; `has_more` reports additional
matching rows.

Authentication security events are only written to application logs today
(there is no persisted auth audit table), so they are not part of the activity
feed; this is documented rather than invented.

## Role / permission matrix

| Capability | owner | admin | agent | analyst |
|---|---|---|---|---|
| View company profile, team list, dashboard, activity | yes | yes | yes | yes |
| Update company profile | yes | yes | no | no |
| Invite members | yes (incl. admin) | agent/analyst only | no | no |
| Change roles/status, revoke members | yes (any) | agent/analyst only | no | no |
| View company/membership activity | yes | yes | no | no |
| Accept/decline own invitations | yes | yes | yes | yes |
| Decide workflow approvals (Phase 8) | yes | yes | no | no |

All restrictions are enforced server-side; the UI mirrors them via
`frontend/src/services/permissions.ts`.

## Frontend

`WorkspaceNav` adds coherent sections without duplicating routes: Dashboard,
Support (existing chat workspace), Agents, Knowledge, Automation (existing
panels open as before), Team, Company and Activity. New full views:
`DashboardView`, `TeamView`, `CompanySettingsView`, `ActivityView`; shared
`ActivityFeed`, `StatusPill`, async-state reducer and formatting helpers.
Loading, error, retry and empty states are implemented for every data view;
confirmation dialogs guard role/status/revocation/invitation decisions.

## Database changes (additive only)

New table `company_audit_events`:

| Column | Notes |
|---|---|
| `id` | PK |
| `company_id` | FK companies, indexed |
| `actor_user_id` | FK users, indexed, nullable |
| `action` | 64 chars, indexed |
| `resource_type` | company / membership / invitation |
| `resource_id` | indexed, nullable |
| `status` | nullable |
| `metadata_json` | sanitized allow-listed metadata (no secrets) |
| `created_at` | indexed; composite index `(company_id, created_at)` |

Created by the existing `Base.metadata.create_all` startup path. No existing
table, column or record is altered or deleted; no destructive migration is
run. Existing execution tables keep their `company_id` indexes; timestamp
filtering is bounded by the date window. Operators with large datasets may add
their own timestamp indexes outside the application.

## Tenant isolation

Every query in `company_routes.py` and `dashboard_routes.py` filters by the
company id taken from the verified token membership. Membership ids supplied in
paths are resolved with `id AND company_id` (cross-tenant access returns 404).
Invitation rows are resolved with `user_id = caller` (never another user's).
Tests cover cross-tenant reads/modifications, aggregate isolation and activity
isolation for two companies.

## Operational limitations

- No email delivery: invitations are visible only to the matching authenticated user.
- No self-service signup: the invitee must already have an account.
- Conversation counts are not aggregated on the dashboard; conversations and
  messages are persisted server-side and managed from Support Workspace and
  Profile & Memory. No resolved/open state is persisted.
- Auth/security events are not persisted in an audit table yet.
- SQLite is the default; aggregates use portable SQL. Multi-worker deployments
  should use a server database.
- Dashboard/activity queries are bounded; very large histories are paginated
  rather than loaded wholesale.
