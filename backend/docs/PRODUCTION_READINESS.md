# Production Readiness (Phase 10)

SupportPilot is prepared for a self-hosted production deployment while keeping
the existing SQLite development workflow intact.

Status labels used below:

- **[Tested]** implemented and covered by automated tests
- **[Live-verified locally]** verified against disposable/local infrastructure in
  this environment (not a production/external deployment)
- **[Not live-verified]** implemented but not verified against live infra here
- **[Operator]** action required by the deploying operator
- **[Future]** out of scope / recommended enhancement

## Architecture

```
Browser
  -> TLS reverse proxy (operator)                     [Operator]
  -> nginx frontend (SPA, /api proxy) or static host
  -> FastAPI backend (uvicorn)
       -> PostgreSQL (production) / SQLite (dev, single process)
       -> knowledge_storage volume (uploaded documents)
       -> n8n webhook (automation execution, backend-only)
       -> Ollama (server-side chat LLM; optional local embeddings)
       -> SearXNG (optional self-hosted web search, `/web` only)
```

FastAPI remains the security and tenant authority. n8n executes automation at
the existing boundary; the browser never receives n8n/Ollama/SearXNG URLs or
secrets, and never calls those providers directly.

## What Phase 10 changed

- Environment validation: `APP_ENV`, `LOG_LEVEL`, `LOG_FORMAT` are validated;
  production refuses to start with unsafe JWT/cookie/CORS/proxy/integration
  encryption configuration (pre-existing checks extended).
- Trusted proxy handling: `X-Forwarded-For` is only honored from
  `TRUSTED_PROXY_IPS` (IP/CIDR). Empty list = forwarded headers ignored.
- Observability: structured JSON logs (`LOG_FORMAT=json`), `X-Request-ID`
  correlation (validated/generated, echoed in responses), secret redaction.
- Health: `/health` preserved, `/health/live` (liveness) and `/health/ready`
  (database readiness, 503 without internal details) added.
- Database: Alembic baseline migration for the full schema; fresh-upgrade and
  non-destructive stamping are tested.
- Backup: online SQLite backup API script with integrity verification, pruning
  and an explicit-confirmation restore script; PostgreSQL procedure documented.
- Deployment: backend/frontend Dockerfiles (non-root, health checks,
  `.dockerignore`), `docker-compose.yml` with PostgreSQL and optional Redis.
- CI: GitHub Actions runs the full backend suite and frontend tests + build.
- Frontend: production builds no longer fall back to `http://localhost:8000`;
  `VITE_API_BASE_URL` is validated and is the only VITE variable referenced.

## Phase 3 remediation verification

- **AUD-08 (shared Redis rate limiting):** `redis>=5,<7` is declared in
  `backend/requirements.txt`; the limiter uses fail-closed shared-storage
  policy, rejects invalid or malformed storage URIs without echoing URIs or
  secrets, and serves `503` when required Redis storage is unavailable.
  Verified locally with a disposable `redis:7-alpine` container (shared
  counters across independent limiter instances and separate Python worker
  processes, `429` enforcement, key TTL/expiry, outage behavior, secret-free
  logs, malformed-URI rejection, and explicit development fallback; all 12
  Redis audit/integration tests passed). **[Live-verified locally]** Not
  verified against an external managed Redis service.
- **AUD-09 (live integrations):** outbound webhook delivery was verified over a
  real loopback HTTP receiver (HMAC signature, timestamp, headers, body,
  idempotency key, allowlist, no redirects, rejection, timeout, dropped
  connection, single attempt without hidden retry); n8n was verified via a
  disposable fresh container and isolated test webhook workflow (connectivity,
  trusted context contract, wrong-secret rejection, missing-path error and
  real socket timeout without secret leakage); local Ollama was verified via
  real `/api/tags` inventory without downloading models (installed and missing
  model handling, fixed server-side URL, timeout and non-success status).
  All 9 live integration tests passed. External production
  n8n/Ollama/webhook destinations remain operator verification.
  **[Live-verified locally]**
- **AUD-10 (PostgreSQL compatibility):** the full backend suite runs against a
  disposable local `postgres:16-alpine` database via
  `python scripts/run_postgres_tests.py -q`. Schema is created only by Alembic
  migrations; resets truncate disposable test tables without dropping the
  migrated schema. Final local full-suite results: SQLite 279 passed, 9 skipped;
  PostgreSQL 16.16 278 passed, 10 skipped (the extra skip is the SQLite-only
  PRAGMA foreign-keys test). SQLite remains the default test path.
  **[Live-verified locally]**
- **AUD-07 (CI review):** `.github/workflows/ci.yml` was reviewed locally:
  Python 3.12 backend suite, Node `22.22.3` service/component tests and build,
  read-only permissions, no deployment job. Local equivalents (backend pytest,
  `npm run test:all` with 54 service and 29 component tests passing,
  `npm run build`, `npm audit` and `npm audit --omit=dev` both 0
  vulnerabilities) were run on this machine; remote GitHub Actions execution
  is pending explicit authorization. **[Operator]**

Release-readiness status: **RELEASE READY WITH CONDITIONS**. Code-level checks,
local disposable-infrastructure verification and a production-like Compose
rehearsal passed. Conditions are operator verification/configuration of
external production PostgreSQL/Redis/TLS/n8n/Ollama/webhook destinations,
first-run owner bootstrap, off-host backups/monitoring, and explicit
authorization before remote GitHub Actions execution. The consolidated
checklist and handover are in
[`docs/RELEASE_CHECKLIST.md`](../../docs/RELEASE_CHECKLIST.md).

## Configuration

All settings are environment-driven (`backend/app/config.py`). See
`backend/.env.example` and `deploy/.env.example` for the full reference.

Key production requirements:

| Variable | Production requirement |
|---|---|
| `APP_ENV` | `production`; validated to be development/test/production |
| `DATABASE_URL` | PostgreSQL recommended (SQLite supported single-process) |
| `JWT_SECRET` | Required, >= 32 chars, random |
| `COOKIE_SECURE` | Must be `true` (HTTPS) |
| `CORS_ORIGINS` | Explicit frontend origins; `*` rejected |
| `API_KEY` | Internal n8n boundary key (endpoint fails closed if empty) |
| `N8N_WEBHOOK_URL` / `N8N_WEBHOOK_SECRET` | Secret required when the gateway is configured |
| `INTEGRATION_ENCRYPTION_KEY` | Required Fernet key for stored credentials |
| `TRUST_PROXY_HEADERS` / `TRUSTED_PROXY_IPS` | Proxy list required when trusting forwarded headers |
| `RATE_LIMIT_STORAGE_URI` | Shared store for multi-worker limits (e.g. `redis://...`); production with a shared URI never silently falls back to memory |
| `RATE_LIMIT_REQUIRE_SHARED_STORAGE` | Set `true` in production to refuse startup unless a Redis/Valkey store is configured |
| `RATE_LIMIT_IN_MEMORY_FALLBACK` | Development/test-only fallback for an unreachable shared store; ignored when shared storage is required or in production with a store |

Generate secrets (never reuse examples):

```bash
openssl rand -hex 48                                         # JWT_SECRET / API keys
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Startup validation

On import, `validate_startup_configuration()`:

- raises in production for each unsafe setting (no secret values in messages);
- warns in development so the app can still start, with auth endpoints failing
  closed (503) instead of leaking errors;
- logs non-fatal production warnings (in-memory rate limits, SQLite, empty
  API key, localhost n8n URL).

## Authentication & security summary

Existing Phase 5 controls are preserved and were reviewed:

- Access tokens: signed JWT, issuer/audience/type/expiry checked, registered in
  a revocation registry, bound to a live session and active company.
- Refresh tokens: HttpOnly cookie, hashed at rest, rotation, reuse detection
  revokes the whole family; logout revokes all user sessions.
- Password hashing: Argon2id; login timing equalized for unknown users.
- Membership/company status re-checked on every authenticated request.
- CORS credentials only with explicit origins; no wildcard in production.
- Cookie `__Host-` prefix + Secure in production; SameSite configurable.
- Webhooks: HMAC over timestamp + event id + raw body, replay window, body
  limits, idempotency, encrypted signing secrets (Phase 8).
- Outbound webhooks: operator host allow-list, no redirects, no URL
  credentials/query, encrypted signing secret (Phase 8).
- Invitation onboarding: hashed, expiring, single-use tokens bound to company,
  email and role; public register/accept/inspect endpoints rate-limited; no
  open self-service company/user creation (`AUTH_SECURITY.md`).
- Profile/avatar: self-only display name, password change (revokes all
  sessions), content-validated PNG/JPEG/WebP avatar <= 1 MiB served only via
  the authenticated avatar endpoint. Email change is intentionally unsupported
  (no verification-email delivery).
- Conversations/memory: `/api/conversations` and `/api/memory` are scoped to
  the JWT-derived `(company_id, user_id)`; cross-user/cross-company ids return
  `404`; deleting a conversation cascades its messages.
- Real LLM boundary: server-side Ollama chat via the provider abstraction, with
  bounded context/timeouts and safe error mapping; `/api/ai/status` exposes
  only safe model/availability metadata. No fake fallback answers on outage.
- Optional web search: SearXNG tool runs only on explicit `/web` queries;
  private/account identifiers and company/user names are blocked before any
  network call; results are labelled untrusted and failures are reported
  honestly.
- Error responses use generic details; internal exception text is not returned.

## Rate limiting

slowapi limits use `RATE_LIMIT_STORAGE_URI` when configured. The in-memory store
is per-process and does **not** protect multi-worker deployments; production
should use Redis (the compose file provides an optional `shared-rate-limit`
profile). Auth endpoints, authenticated endpoints and expensive agent/automation
paths have separate bounded limits. Trusted client IP extraction is spoof-proof
(see above).

- `RATE_LIMIT_STORAGE_URI` supports `redis://`, `rediss://`, `redis+unix://`,
  `valkey://`/`valkeys://` and `memory://`; unsupported schemes, missing hosts
  and malformed ports/IPv6 URLs fail configuration validation or startup with a
  URI-free error. URI credentials are never logged or returned.
- When `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true`, production startup refuses to
  run without a Redis/Valkey URI, and runtime in-memory fallback is disabled.
- With a shared store configured in production, fallback to memory is always
  disabled even if `RATE_LIMIT_IN_MEMORY_FALLBACK=true`. Storage errors return
  a generic `503` (`Rate limiting service temporarily unavailable.`) rather
  than silently degrading to per-process limits.
- `RATE_LIMIT_IN_MEMORY_FALLBACK=true` is a development/test opt-in for
  unreachable shared storage; it is never used when shared storage is required
  or in production with a shared URI.
- Startup logs a production warning when no shared store (or an explicit
  `memory://` store) is configured.

**[Live-verified locally]** against disposable `redis:7-alpine` (7.4.12,
`SUPPORTPILOT_TEST_REDIS_URL=redis://127.0.0.1:<port>/0`): shared counters across
independent limiter instances and separate Python processes, `429` limit
enforcement, key TTL/expiry cleanup, Redis outage fail-closed `503` with
secret-free logs, invalid/malformed configuration rejection and explicit
development fallback (12 Redis audit/integration tests passed). External
managed Redis is not verified here and remains an operator deployment check.

## Observability

- `LOG_FORMAT=json` emits one JSON object per line with timestamp, level,
  logger, request id and message; exception text is redacted too.
- `X-Request-ID` is accepted only if it matches `[A-Za-z0-9._:-]{8,64}`,
  otherwise a UUID is generated; it is echoed in the response and in logs.
  Only URL paths (never query strings) are logged.
- Redaction covers bearer tokens, `password/secret/api_key/token=...`, JWTs and
  `sha256=` signatures.
- `/health/live` = process alive; `/health/ready` = database reachable and (in
  production) the Alembic revision is current. Failures return a generic 503
  (`database_status: unavailable` or `schema_status: not_current`).

## Database

SQLite remains the default for development/tests. PostgreSQL is supported via
`psycopg2-binary`. Alembic is the single production schema authority: with
`APP_ENV=production` the application no longer runs `create_all`, a one-shot
`migrate` Compose service applies `alembic upgrade head` before the backend, and
`/health/ready` returns 503 until the recorded revision equals the shipped head
(see `DATABASE_MIGRATIONS.md`). Existing records are never dropped by the app.

PostgreSQL test mode is opt-in via `SUPPORTPILOT_TEST_POSTGRES_URL` and is
restricted to local disposable databases named `supportpilot_test_*`; the
guard also requires the engine host and port to match the opted-in URL.
Tests run `alembic upgrade head` before collection, disable automatic
`create_all` (`SCHEMA_AUTO_CREATE=false` for that test session), and reset data
with `TRUNCATE ... RESTART IDENTITY CASCADE` so the migrated schema stays
intact. `python scripts/run_postgres_tests.py -q` starts a uniquely named
disposable `postgres:16-alpine` (PostgreSQL 16.16) container and removes only
that container on exit. **[Live-verified locally]** The full backend suite
passes against disposable PostgreSQL 16 with Alembic migrations; the default
SQLite test suite remains supported and unchanged. CI does not currently
provision PostgreSQL (future enhancement).

## Conversations, memory and logout

Conversations, messages and explicit user memory are persisted server-side,
owned by `(company_id, user_id)` and returned only through authenticated
company-scoped endpoints. The browser keeps the active conversation view in
memory only; earlier versions cached conversations in `localStorage`, and
signing out (or session expiry/failed refresh) still removes any legacy
SupportPilot conversation keys for all companies without touching unrelated
application storage. That browser cleanup neither creates nor deletes
server-side conversation records; server conversations are managed from the
Support Workspace and Profile & Memory (delete conversation, delete memory
entry).

## Backup

See `BACKUP_AND_RECOVERY.md`. SQLite backups use the online backup API and are
integrity-checked; restores require explicit confirmation.

## Deployment & CI

See `docs/DEPLOYMENT.md` at the repository root. CI (`.github/workflows/ci.yml`)
runs tests and the production build only; it never deploys. The workflow was
reviewed locally (Python 3.12 backend pytest, Node `22.22.3` frontend service
and component tests plus production build, `permissions: contents: read`, no
deployment job). Remote GitHub Actions execution is pending explicit
authorization and has not been marked as executed here.

The production frontend Dockerfile is pinned to `node:22.22.3-alpine`,
matching CI and the frontend toolchain requirement (`22.22.2+`). The final
local release rehearsal built backend/migrate/frontend images, started a fresh
production-like Compose project with disposable PostgreSQL 16 and Redis 7,
applied Alembic baseline `db205ce4fdf1`, verified health/readiness, SPA
delivery and `/api` proxy, unauthenticated rejection, first-owner login,
tenant-scoped knowledge create/list, refresh rotation, logout revocation,
n8n-unavailable `502`, Redis outage `503` and recovery, then removed only the
temporary project resources. Backup/restore rehearsals covered SQLite,
PostgreSQL `pg_dump`/`pg_restore` and knowledge-file archives. Final 2026-12-16
reruns: SQLite **279 passed, 9 skipped**; disposable PostgreSQL 16 **278
passed, 10 skipped**; Redis **12 passed**; live integrations **9 passed**;
frontend **54 service + 29 component tests passed**, build passed and both npm
audits reported **0 vulnerabilities**. See
[`docs/RELEASE_CHECKLIST.md`](../../docs/RELEASE_CHECKLIST.md) for full
evidence and operator steps.

## n8n / Ollama readiness

Preserve the existing boundaries: n8n is called server-side with a header-auth
secret; Ollama is reached via server-side `OLLAMA_BASE_URL` with bounded
timeouts. Phase 3 local live checks are available through
`python scripts/run_live_integration_tests.py -q`:

- outbound webhook delivery is exercised against an ephemeral loopback HTTP
  receiver (HMAC/timestamp/headers, allowlist, no redirects, rejection, timeout);
- n8n is exercised through the backend boundary against an isolated disposable
  n8n container/imported test workflow (existing containers and workflows are
  not touched);
- Ollama connectivity and installed model inventory are checked via
  `/api/tags` when a local runtime is reachable; no model is downloaded. The
  chat model is selected at runtime from installed models (`LLM_MODEL` ->
  `LLM_MODEL_PREFERENCES` -> strongest installed non-embedding model within
  `LLM_MAX_PARAMETERS_B`); `/api/ai/status` reports safe availability metadata
  and outages return honest `503`/`504` errors with no fabricated answer.

The local Ollama runtime had chat models installed (used for real chat
generation) but no embedding model, so live Ollama embedding generation was
not exercised here (no download was performed). Live chat generation is
covered by an opt-in test: `SUPPORTPILOT_LIVE_OLLAMA=1 python -m pytest
tests/test_live_llm_ollama.py -q`. Optional SearXNG web search is off by
default (`WEB_SEARCH_PROVIDER`, `SEARXNG_BASE_URL`); when unconfigured, `/web`
queries report honestly that web search is unavailable. External production
n8n/Ollama/SearXNG/webhook endpoints remain operator verification. Operator
verification checklist:

- [ ] Fresh production database: run the first-run owner bootstrap in
      `docs/DEPLOYMENT.md` (Compose migrations create schema only; no users).
      Additional companies are created by an operator using the same data
      procedure; the app exposes no platform-admin company-creation flow.
- [ ] Invite employees from Team Management as an owner/admin (single-use,
      expiring link shared out of band); no email delivery is shipped.
- [ ] Ollama running with at least one chat model installed for real LLM
      answers (`GET /api/ai/status` returns `available: true`); no model
      auto-download occurs.
- [ ] Optional: deploy self-hosted SearXNG and set `WEB_SEARCH_PROVIDER=searxng`
      plus `SEARXNG_BASE_URL`; otherwise leave blank and `/web` reports
      "not configured".
- [ ] n8n workflow `AI Customer Support Agent - v1` imported and webhook path
      `support` reachable from the backend host (n8n is external to the Compose
      file; attach network alias `n8n` or set a reachable URL).
- [ ] Header Auth credential matches `N8N_WEBHOOK_HEADER_NAME`/`N8N_WEBHOOK_SECRET`.
- [ ] `POST /api/integrations/n8n_support/test` returns connected.
- [ ] Ollama running with the configured embedding model (`ollama pull ...`)
      if `EMBEDDING_PROVIDER=ollama`.
- [ ] `POST /api/integrations/ollama_local/test` returns connected.
- [ ] Outbound webhook host allow-listed and `POST .../outbound_webhook/test`
      succeeds against the real destination.

## Verification checklist

Full checklist: [`docs/RELEASE_CHECKLIST.md`](../../docs/RELEASE_CHECKLIST.md).

- [ ] `APP_ENV=production` starts only with validated configuration.
- [ ] `deploy/.env` is generated from the example with real secrets and ignored
      by Git; `POSTGRES_PASSWORD` is URL-safe or percent-encoded for Compose's
      `DATABASE_URL` interpolation.
- [ ] `docker compose --env-file deploy/.env --profile shared-rate-limit config
      --quiet` succeeds.
- [ ] `docker compose --env-file deploy/.env --profile shared-rate-limit up -d
      --wait` succeeds; `migrate` exits `0`.
- [ ] Fresh database owner/company bootstrap completed and login verified.
- [ ] `curl -i https://host/health/live` -> 200; `/health/ready` -> 200.
- [ ] `X-Request-ID` present in responses.
- [ ] Logs are JSON and contain no secrets.
- [ ] Login/refresh/logout work over HTTPS with `__Host-` cookie.
- [ ] Rate limits return 429 under load; Redis configured for multi-worker.
- [ ] `alembic current` shows the shipped head revision and backups restore into a scratch DB.
- [ ] CI is green on the repository (remote run requires explicit authorization).

## Known limitations

- Multi-process deployments require Redis for meaningful rate limiting.
- SQLite is single-host and serializes writes; use PostgreSQL for real scale.
- No automated backup scheduler or WAL/PITR archive is shipped.
- No metrics/tracing backend (Prometheus/OpenTelemetry) is included; structured
  logs and health endpoints are the foundation.
- No email delivery: account email change and password reset are operator
  tasks; invitations are single-use links shared out of band. No external
  identity provider, MFA or unrestricted self-service signup is shipped, and
  there is no in-app platform-admin company creation flow.
- PostgreSQL 16, Redis 7 and disposable local n8n/Ollama checks are
  live-verified locally in Phase 3; external production infrastructure,
  managed Redis, real webhook destinations and GitHub Actions remote execution
  remain operator/authorization-dependent.
- n8n/Ollama/outbound webhook live checks depend on local/operator services and
  are gated/skipped in CI unless those services are provisioned.
