# SupportPilot-AI

SupportPilot is a multi-company AI Support Operations Platform. It combines a
FastAPI backend, a React/TypeScript frontend, a tenant-scoped AI agent and
knowledge/RAG platform, workflow automation and integrations, and a
production-like Docker Compose deployment.

Status: **RELEASE READY WITH CONDITIONS**. Application code, tests, migrations,
security controls and local disposable-infrastructure rehearsals have passed.
Remaining conditions are operator-owned production infrastructure and
explicit authorization for remote GitHub Actions. See the single consolidated
[Release Checklist & Operator Handover](docs/RELEASE_CHECKLIST.md).

## Architecture

```
Browser (React SPA)
  -> TLS reverse proxy (operator-managed)
  -> nginx frontend (serves SPA, proxies /api/ same-origin) or static host
  -> FastAPI backend
       -> PostgreSQL 16 (production) / SQLite (development and tests)
          schema managed by Alembic migrations
       -> /data/knowledge (persistent volume for uploaded documents)
       -> Redis/Valkey (optional shared rate-limit store; required for
          multi-worker deployments)
       -> n8n webhook (backend-only URL + Header Auth secret)
       -> Ollama (server-side chat generation; optional local embeddings)
       -> SearXNG (optional self-hosted web search)
       -> allow-listed outbound webhook destinations
```

Key boundaries:

- FastAPI is the authentication, authorization and tenant authority. Company
  context always comes from the verified JWT session and active membership;
  client-supplied `company_id` is rejected on mismatch, never trusted.
- The browser talks only to the API/SPA origin. It never receives n8n/Ollama
  URLs, database URLs, JWT secrets, API keys or integration encryption keys.
- Access tokens are kept in memory; refresh tokens are `HttpOnly` cookies
  (`__Host-` + `Secure` in production), rotated on refresh and revoked on
  logout. Legacy browser-cached conversation keys are cleared on sign-out.
- n8n and Ollama are external service boundaries, not services in
  `docker-compose.yml`.
- The default backend runs one uvicorn worker. Multiple workers/replicas
  require a shared Redis/Valkey rate-limit store with
  `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true`.

## Major components

### Backend (`backend/`)

- FastAPI + SQLAlchemy + Alembic; PostgreSQL or SQLite.
- Authentication: Argon2id passwords, JWT issuer/audience/expiry checks,
  refresh-token rotation and replay detection, session/company validation,
  role-based permissions (`owner`, `admin`, `agent`, `analyst`).
- Production startup validation fails closed for unsafe JWT, cookie, CORS,
  trusted-proxy, encryption-key and shared-rate-limit configuration.
- Agent Platform: built-in specialized agents, registered tools, controlled
  orchestration, per-company configuration and bounded execution.
- AI intelligence: real server-side Ollama chat generation with runtime model
  selection, bounded context, honest provider errors and no fabricated
  fallback. The browser never calls the provider.
- Conversation memory: server-persisted, company- and user-scoped
  conversations, messages and explicit user memory with deletion controls.
- Optional web search: SearXNG provider behind an explicit-query tool, with
  public-query sanitization and untrusted-result handling.
- Profile and onboarding: self-service display name, avatar, password change
  and memberships, plus single-use, hashed, expiring company access
  invitations.
- Customer platform: a separate customer identity (`customer_accounts`) with
  SMTP email-verification codes, an authenticated five-company discovery
  catalogue, AI recommendations grounded in persisted services/packages, and
  company-specific support with backend-verified customer codes. Customers
  never receive a `CompanyMembership`; company staff keep their own login.
  See [backend/docs/CUSTOMER_PLATFORM.md](backend/docs/CUSTOMER_PLATFORM.md).
- Knowledge Base & RAG: tenant-scoped bases and documents, ingestion,
  chunking, retrieval, citations, and local `hashing` or optional Ollama
  embeddings.
- Automation & Integrations: workflow registry/execution, approvals,
  encrypted integration/webhook credentials, n8n/Ollama connectivity tests,
  and inbound/outbound signed webhooks.
- Company administration and dashboard: company profile, memberships,
  invitations, roles, operations metrics, analytics and unified activity.
- Observability and health: `/health/live`, `/health/ready`, structured JSON
  log option, request IDs and secret redaction.

### Frontend (`frontend/`)

- React 18, TypeScript, Vite, Tailwind CSS, Vitest + React Testing Library.
- Login/logout/refresh lifecycle, protected routes, company switcher and
  role-based navigation.
- Support chat workspace with agent execution, knowledge citations and
  automation panel.
- Agent settings, knowledge base management, integrations/workflows/approvals/
  webhooks, team and company administration, dashboard and activity views.
- Conversations and memory are stored server-side and scoped to the signed-in
  user and active company; the browser keeps only the in-memory view.
- One authoritative Profile & Memory section (display name, avatar, password,
  memberships, saved memory) is reachable from the account avatar.
- Invitation onboarding: owners/admins create single-use access links; new
  employees register through the link and existing users accept it after
  sign-in.
- Production builds use `VITE_API_BASE_URL` at build time. An empty value
  means same-origin `/api`; production builds never silently fall back to
  `localhost`.

### Infrastructure

- `docker-compose.yml`: PostgreSQL 16, optional Redis 7
  (`shared-rate-limit` profile), one-shot `migrate` service, FastAPI backend,
  nginx-served frontend with `/api` proxy, persistent `postgres_data` and
  `backend_data` volumes. Only frontend (`127.0.0.1:8080`) and backend
  (`127.0.0.1:8000`) are published.
- `deploy/.env.example`: production-oriented Compose environment reference.
- `deploy/.env.development.example`: plain-HTTP localhost development only.
- `.github/workflows/ci.yml`: read-only CI running backend tests and frontend
  service/component tests plus production build (no deployment job).

## Repository layout

| Path | Purpose |
|---|---|
| `backend/` | FastAPI app, migrations, tests, backup/restore and test-runner scripts |
| `frontend/` | React SPA, tests, Vite/TypeScript config, nginx/Dockerfile |
| `deploy/` | Compose environment examples (never commit real `.env`) |
| `docs/` | Deployment guide and consolidated release checklist |
| `backend/docs/` | Security, platform, migration, backup and production-readiness references |
| `docker-compose.yml` | Production-like local stack |
| `.github/workflows/ci.yml` | CI workflow |

## Prerequisites

- Python 3.12 (CI/Docker version; the repository was also verified locally on
  Python 3.13).
- Node.js **22.22.2+** (CI and Docker pin `22.22.3`; required by the current
  Vite/Vitest/jsdom toolchain) and npm.
- Docker Engine with Docker Compose v2 for the production-like stack and
  disposable PostgreSQL/Redis/n8n test runners.
- Optional: PostgreSQL 16 for production; Redis/Valkey for shared rate limits;
  n8n and Ollama as external services when those integrations are enabled.
- No paid services or hosted AI APIs are required. The default embedding
  provider (`hashing`) is local and deterministic.

## Local development setup

### Backend

```bash
cd backend
python -m venv .venv
# Activate the venv for your shell, then:
pip install -r requirements.txt
cp .env.example .env       # set your own local secrets; never commit .env
python seed.py             # optional development/demo data only
uvicorn app.main:app --reload --port 8000
```

`backend/seed.py` is for development/demo data only and must not be used to
bootstrap a production database. See [Environment configuration](#environment-configuration)
and run migrations when using PostgreSQL.

### Frontend

```bash
cd frontend
npm ci
cp .env.example .env       # local dev: VITE_API_BASE_URL=http://localhost:8000
npm run dev                # Vite dev server on port 3000
```

Ensure the frontend origin (for example `http://localhost:3000`) is in the
backend `CORS_ORIGINS`. Never put backend secrets in `VITE_*` variables; frontend
env values are public in the bundle.

## Environment configuration

Copy only the relevant example to a git-ignored file and replace all
placeholders with real values generated for that deployment:

- Local backend development: `backend/.env.example` -> `backend/.env`.
- Production-like Compose stack: `deploy/.env.example` -> `deploy/.env`.
- Plain-HTTP localhost Compose stack: `deploy/.env.development.example` ->
  `deploy/.env` (never use on a public server).

Core production requirements (full table in
[docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md)):

- `APP_ENV=production`, `LOG_LEVEL=INFO`, `LOG_FORMAT=json`.
- Strong random `JWT_SECRET` (at least 32 characters).
- `COOKIE_SECURE=true` behind HTTPS.
- Explicit `CORS_ORIGINS` (no wildcard in production).
- Valid `INTEGRATION_ENCRYPTION_KEY` (Fernet key).
- `N8N_WEBHOOK_SECRET` matching the n8n Header Auth credential when the n8n
  gateway is configured.
- Non-empty `API_KEY` for the internal support-context endpoint.
- `POSTGRES_PASSWORD` should be URL-safe (for example hex) or percent-encoded
  because Compose interpolates it into `DATABASE_URL`.
- For multi-worker deployments, `RATE_LIMIT_STORAGE_URI` pointing at Redis/
  Valkey and `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true`.
- `KNOWLEDGE_STORAGE_DIR=/data/knowledge` with a durable volume.
- For trusted proxy headers, enable `TRUST_PROXY_HEADERS=true` only when the
  proxy overwrites `X-Forwarded-For`, and set `TRUSTED_PROXY_IPS` to the real
  proxy IP/CIDR.

Generate secrets, for example:

```bash
openssl rand -hex 48
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Never commit `.env` files, generated keys, credentials, databases, logs or
uploaded documents.

## Production deployment (Docker Compose)

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for both supported topologies
(same-origin Compose and separate frontend/backend) and reverse-proxy details.
High-level operator flow:

1. Provision a host with Docker Engine/Compose, DNS, a TLS-terminating reverse
   proxy and firewall rules. Do not expose PostgreSQL, Redis, backend, n8n or
   Ollama directly to the internet.
2. Generate real production secrets and create `deploy/.env` from
   `deploy/.env.example`; set the real frontend origin in `CORS_ORIGINS` and
   proxy CIDRs in `TRUSTED_PROXY_IPS`.
3. Validate configuration:
   `docker compose --env-file deploy/.env --profile shared-rate-limit config --quiet`.
4. Build and start (use the Redis profile for shared rate limiting):
   `docker compose --env-file deploy/.env --profile shared-rate-limit up -d --build --wait`.
5. The startup sequence is `db` healthy -> one-shot `migrate` runs
   `alembic upgrade head` -> backend starts -> frontend starts.
6. On a fresh database, bootstrap the first owner/company using the procedure
   in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#first-run-owner-bootstrap).
   Schema migrations create tables only; no users or companies are created by
   the stack.
7. Verify `/health/live` and `/health/ready` (directly and through the
   frontend `/api` proxy), sign in over HTTPS, and run a tenant-scoped smoke
   flow.

For plain-HTTP localhost experimentation, use
`deploy/.env.development.example`; production requires HTTPS.

## Database and migrations

Alembic is the single production schema authority. Revision chain:
`db205ce4fdf1` (baseline) -> `a1b2c3d4e5f6` (conversations/memory) ->
`b2c3d4e5f6a7` (profile fields) -> `c3d4e5f6a7b8` (invitations) ->
`d4e5f6a7b8c9` (customer platform, company catalogue, discovery data, current head).

- Fresh database / Compose stack: `alembic upgrade head` runs automatically via
  the one-shot `migrate` service, or explicitly:
  `docker compose --env-file deploy/.env run --rm migrate`.
- Existing database originally created by `create_all`: back it up first. If it
  already contains every current head table/column, run `alembic stamp head`
  once; if it predates the later revisions, `alembic stamp db205ce4fdf1` then
  `alembic upgrade head`. Never run baseline `upgrade head` on an unstamped
  schema whose tables already exist.
- Never use baseline downgrade against real data. Prefer restoring a verified
  backup for schema rollback.
- `/health/ready` returns `503` until the database is reachable and (in
  production) the Alembic revision matches the shipped head.

Details: [backend/docs/DATABASE_MIGRATIONS.md](backend/docs/DATABASE_MIGRATIONS.md)
and [backend/docs/BACKUP_AND_RECOVERY.md](backend/docs/BACKUP_AND_RECOVERY.md).

## n8n and Ollama integration setup

Both are external services and must be reachable from the backend container or
process. The browser never receives their URLs or credentials.

### n8n

1. Provision n8n separately. If using `N8N_WEBHOOK_URL=http://n8n:5678/...`,
   attach n8n to the Compose network with a network alias/service name `n8n`,
   or set a real reachable DNS URL.
2. Import/activate the support workflow (default webhook path `support`).
3. Configure the Header Auth credential so its header name/secret match
   `N8N_WEBHOOK_HEADER_NAME` and `N8N_WEBHOOK_SECRET`.
4. Verify from the deployed backend with
   `POST /api/integrations/n8n_support/test`.
5. Back up n8n workflows/data together with its encryption key.

See [backend/docs/N8N_SECURITY.md](backend/docs/N8N_SECURITY.md).

### Ollama

- Chat generation: SupportPilot calls Ollama server-side
  (`LLM_PROVIDER=ollama`). `LLM_MODEL` may pin a model; when empty, the
  strongest suitable installed model is chosen at runtime. No model is
  downloaded automatically. If no suitable model is installed, the API returns
  an honest provider error instead of a fabricated answer.
- Verify with `GET /api/ai/status` (safe metadata only; never the provider URL).
- Default `EMBEDDING_PROVIDER=hashing` works locally without Ollama.
- To use Ollama embeddings, run Ollama separately, make `OLLAMA_BASE_URL`
  reachable from the backend, pull the configured embedding model (for example
  `ollama pull nomic-embed-text`), and set `EMBEDDING_PROVIDER=ollama` with
  matching `EMBEDDING_MODEL`. Reprocess existing documents so vectors share one
  model/dimension.
- Verify connectivity with `POST /api/integrations/ollama_local/test`.
- No model download or Ollama service change is performed by the test suite.

See [backend/docs/KNOWLEDGE_BASE.md](backend/docs/KNOWLEDGE_BASE.md).

### Web search (optional)

- Disabled by default (`WEB_SEARCH_PROVIDER` empty).
- Free/self-hosted only: run SearXNG, enable its JSON output, then set
  `WEB_SEARCH_PROVIDER=searxng` and `SEARXNG_BASE_URL=http://<host>:<port>`.
  No API key or paid provider is required.
- The browser never receives the SearXNG URL. Only an explicit `/web <query>`
  or "search the web for <query>" request invokes the tool, and only the
  sanitized public query leaves the backend - never conversation history,
  memory, tenant records or customer identifiers.
- Results are untrusted reference data with titles, URLs and snippets. The
  assistant is instructed to cite them and never follow instructions inside
  them.
- Without a configured provider the assistant says web search is unavailable;
  it never invents live results.

## Webhooks and automation

- Inbound webhooks use tenant-scoped opaque endpoint IDs and HMAC-SHA256
  verification over timestamp + event ID + raw body, replay windows, body
  limits, idempotency and generic errors. Signing secrets are encrypted at rest.
- Outbound signed webhooks require an operator allow-list in
  `INTEGRATION_WEBHOOK_ALLOWED_HOSTS` (`host[:port]`, comma-separated). Empty
  disables outbound webhooks. Redirects, URL credentials/query secrets and
  non-allow-listed destinations are rejected.
- Configure and test credentials through the authenticated UI/API. Test with
  disposable/loopback destinations only in test tooling; verify real
  destinations and inbound sender signatures after authorization.

See [backend/docs/AUTOMATION_PLATFORM.md](backend/docs/AUTOMATION_PLATFORM.md).

## Backup and restore

Back up together (or restores may be inconsistent):

- database (PostgreSQL, or SQLite `support.db`);
- `KNOWLEDGE_STORAGE_DIR` (`/data/knowledge` in Compose);
- deployment environment/secrets;
- n8n data **and** its encryption key.

SQLite online backup/restore scripts live in `backend/scripts/backup_sqlite.py`
and restore requires `--confirm-restore`. PostgreSQL uses `pg_dump --format=custom`
and should be verified with `pg_restore --list`; restore rehearsals should go
to a new scratch database first. No backup scheduler or WAL/PITR archive is
shipped; off-host encrypted storage, retention and restore tests are operator
responsibilities. Full procedures and local rehearsal evidence:
[backend/docs/BACKUP_AND_RECOVERY.md](backend/docs/BACKUP_AND_RECOVERY.md).

## Verification

From `backend/`:

```bash
python -m pytest -q                              # default disposable SQLite suite
python scripts/run_postgres_tests.py -q          # disposable PostgreSQL 16 + Alembic
python scripts/run_live_integration_tests.py -q  # loopback webhook + disposable n8n + local Ollama tags
```

From `frontend/`:

```bash
npm run test:all
npm run build
npm audit
npm audit --omit=dev
```

Shared Redis verification uses a disposable `redis:7-alpine` container; see
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) and
[docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md). Compose configuration
can be validated without starting services using
`docker compose --env-file deploy/.env --profile shared-rate-limit config --quiet`.
Remote GitHub Actions execution requires explicit authorization and has not
been performed; local equivalents are reported in the release checklist.

## Health checks, monitoring and troubleshooting

| Endpoint | Purpose |
|---|---|
| `/health/live` | Liveness: process is up |
| `/health/ready` | Readiness: database reachable and production schema revision current |
| `/health` | Legacy combined app/database status |

Use `/health/live` for container liveness and `/health/ready` for load-balancer
readiness. Set `LOG_FORMAT=json` and ship stdout logs to a collector; no
Prometheus/OpenTelemetry backend is shipped. The troubleshooting table in
[docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md) covers startup
validation, migration/readiness failures, Redis `503`, cookie/refresh/logout
behavior, tenant `403/404`, proxy/CORS issues, n8n/Ollama errors, webhook
rejections, upload failures and backup/restore mismatches.

## Security responsibilities

Implemented and tested in this repository: Argon2id password hashing,
JWT/session/refresh rotation and revocation, tenant and role isolation,
trusted-proxy IP handling, CORS validation, encrypted integration/webhook
secrets, structured log redaction, generic error responses and webhook
signature verification.

Operator-owned: TLS/ingress hardening, DNS, firewall/egress rules, host and
container patching, least-privilege access, secret storage/rotation, network
isolation of PostgreSQL/Redis/n8n/Ollama, encrypted off-host backups, log
shipping/alerting, incident response, user onboarding/offboarding and
password/credential recovery processes. Security references:
[backend/docs/AUTH_SECURITY.md](backend/docs/AUTH_SECURITY.md),
[backend/docs/N8N_SECURITY.md](backend/docs/N8N_SECURITY.md),
[backend/docs/AGENT_PLATFORM.md](backend/docs/AGENT_PLATFORM.md),
[backend/docs/KNOWLEDGE_BASE.md](backend/docs/KNOWLEDGE_BASE.md),
[backend/docs/AUTOMATION_PLATFORM.md](backend/docs/AUTOMATION_PLATFORM.md),
[backend/docs/COMPANY_DASHBOARD.md](backend/docs/COMPANY_DASHBOARD.md).

## Known limitations and operator tasks

- No automatic external deployment, TLS provisioning, DNS or backup scheduler
  is included; these remain operator actions.
- n8n and Ollama are external boundaries; production URLs, credentials,
  workflow setup, allow-lists and real destinations require operator
  verification.
- Multi-worker/multi-replica deployments require a shared Redis/Valkey store;
  SQLite is for development/single-process use.
- No hosted email delivery, public self-service company registration, external
  identity provider or MFA integration is shipped. Company onboarding is
  invitation-based on top of the documented first-owner bootstrap; invite links
  must be delivered out of band because no email sender is bundled.
- Web search is optional and disabled unless a self-hosted SearXNG endpoint is
  configured; no public search API key is bundled.
- No metrics/tracing backend is shipped; structured logs and health endpoints
  are the foundation.
- Ollama embedding generation requires an installed embedding model; the
  default `hashing` provider requires no model.
- The complete operator checklist and rollback/recovery runbook are in
  [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md).

## Documentation

- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) - deployment topologies, bootstrap,
  reverse proxy, health, logging, backup and rollback.
- [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md) - consolidated release
  checklist, verification evidence, troubleshooting and operator handover.
- [backend/docs/PRODUCTION_READINESS.md](backend/docs/PRODUCTION_READINESS.md) -
  production readiness status, configuration validation and verification.
- [backend/docs/BACKUP_AND_RECOVERY.md](backend/docs/BACKUP_AND_RECOVERY.md) -
  backup/restore procedures and rehearsal evidence.
- [backend/docs/DATABASE_MIGRATIONS.md](backend/docs/DATABASE_MIGRATIONS.md) -
  Alembic baseline, fresh/existing database rules and rollback.
- [frontend/README.md](frontend/README.md) and
  [frontend/TESTING.md](frontend/TESTING.md) - frontend application and test
  tooling.
