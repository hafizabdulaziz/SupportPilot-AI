# SupportPilot-AI Release Checklist & Operator Handover

Last updated: 2026-12-17

This is the single consolidated checklist for releasing and operating
SupportPilot-AI. It describes what is verified locally, what requires operator
action, and what requires explicit authorization. It does not replace the
security/deployment references it links to.

## Release status summary

**Verdict: RELEASE READY WITH CONDITIONS**

- Application code, migrations, security controls, frontend build/tests and
  backend tests are verified locally.
- A production-like Docker Compose stack was built and exercised end-to-end
  against disposable PostgreSQL 16, Redis 7 and local Docker volumes, then
  fully removed.
- Conditions are operator-owned external infrastructure and authorization:
  production HTTPS/DNS, managed PostgreSQL/Redis operations, real n8n/Ollama
  and outbound-webhook destinations, off-host backup scheduling, monitoring,
  and explicit authorization to run remote GitHub Actions.
- No real deployment, push, external webhook call, model download or
  production-data migration was performed.

Status labels used below:

- **[Verified locally]** executed in this repository/environment.
- **[Disposable-verified locally]** executed against temporary containers/data
  created only for the test and removed afterwards.
- **[Operator]** must be completed by the deploying operator.
- **[Authorization]** requires explicit approval/authorization before execution.

## 1. Architecture and trust boundaries

- [x] Browser talks only to the public origin (TLS reverse proxy in production).
- [x] Same-origin topology: nginx serves the SPA and proxies `/api/` to FastAPI
  on the internal Compose network; PostgreSQL, Redis and backend are not
  publicly exposed.
- [x] Split topology: static frontend uses build-time `VITE_API_BASE_URL`
  pointing at the API origin; `CORS_ORIGINS` lists every real frontend origin.
- [x] FastAPI is the security and tenant authority. Company context comes from
  the authenticated access-token session/membership; client-supplied
  `company_id` is rejected on mismatch, never trusted.
- [x] Browser never receives n8n/Ollama URLs, n8n auth headers, database URLs,
  JWT secrets, API keys or integration encryption keys.
- [x] Default backend runs one uvicorn worker (in-memory rate limits are
  correct only for one process). Multiple workers/replicas require a shared
  Redis/Valkey store and `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true`.
- [ ] **[Operator]** Provision the chosen ingress/TLS reverse proxy, DNS and
  certificate renewal/rotation.
- [ ] **[Operator]** Decide topology A (Compose same-origin) or B (separate
  frontend/backend) and set `VITE_API_BASE_URL`, `CORS_ORIGINS` and proxy
  headers accordingly.

## 2. Infrastructure and environment variables

`deploy/.env` is required by Compose (`env_file` for db/migrate/backend) and is
git-ignored. Never commit `.env`, real credentials, generated keys, DB files or
logs. Start from `deploy/.env.example` (production) or
`deploy/.env.development.example` (plain-HTTP localhost development only).

| Variable | Release requirement |
|---|---|
| `POSTGRES_DB`, `POSTGRES_USER` | Non-default names allowed; used by PostgreSQL and Compose. |
| `POSTGRES_PASSWORD` | Strong random secret. Compose interpolates it into `DATABASE_URL`; use URL-safe hex/base64url or percent-encode reserved characters. |
| `APP_ENV` | `production` on real deployments (enables fail-closed startup validation and schema readiness). |
| `LOG_LEVEL` | `INFO` recommended; `DEBUG` is not for production. |
| `LOG_FORMAT` | `json` recommended for production log shipping. |
| `API_KEY` | Random internal key for `X-API-Key` on `/api/support/context`; endpoint fails closed when empty. |
| `CORS_ORIGINS` | Exact comma-separated frontend origins; `*` rejected in production. |
| `JWT_SECRET` | Random, at least 32 characters (generate e.g. `openssl rand -hex 48`). |
| `JWT_ISSUER`, `JWT_AUDIENCE`, expiry values | Keep defaults unless there is a deliberate token-policy change. |
| `COOKIE_SECURE` | Must be `true` in production; refresh cookie uses `__Host-` prefix. |
| `COOKIE_SAME_SITE` | `Lax` default; `None` requires `COOKIE_SECURE=true`. |
| `INTEGRATION_ENCRYPTION_KEY` | Generated Fernet key (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`); required in production; invalid keys fail closed. |
| `INTEGRATION_WEBHOOK_ALLOWED_HOSTS` | Comma-separated `host[:port]` allow-list for outbound signed webhooks; empty disables the provider. |
| `N8N_WEBHOOK_URL` | Backend-reachable URL from inside the backend container/network; never exposed to browser. |
| `N8N_WEBHOOK_SECRET`, `N8N_WEBHOOK_HEADER_NAME` | Must match the n8n header-auth credential; empty secret fails closed. |
| `OLLAMA_BASE_URL` | Backend-reachable Ollama URL for optional Ollama embeddings; default hashing provider needs no Ollama. |
| `RATE_LIMIT_STORAGE_URI` | Empty = single-process memory; set `redis://...`/`rediss://...` for shared limits. |
| `RATE_LIMIT_REQUIRE_SHARED_STORAGE` | `true` recommended in production/shared deployments; startup refuses without a shared store. |
| `RATE_LIMIT_IN_MEMORY_FALLBACK` | Development/test-only; ignored when required or production with a shared store. |
| `KNOWLEDGE_STORAGE_DIR` | Durable path for uploaded knowledge files (`/data/knowledge` in Compose, backed by `backend_data`). |
| `TRUST_PROXY_HEADERS`, `TRUSTED_PROXY_IPS` | Only enable when the proxy overwrites `X-Forwarded-For`; list the actual proxy IP/CIDR (Compose default private network is covered by `172.16.0.0/12`). |
| `VITE_API_BASE_URL` | Public frontend build-time API URL; empty means same-origin `/api` via nginx. Never put secrets in `VITE_*`. |

- [x] **[Verified locally]** Production startup validation rejects unsafe
  JWT/cookie/CORS/proxy/shared-storage/encryption configuration.
- [x] **[Verified locally]** `deploy/.env.example` is git-ignored when copied to
  `deploy/.env`; no real secrets are committed.
- [ ] **[Operator]** Generate fresh production secrets (never reuse example or
  rehearsal values); store them in a secret manager with an access/rotation
  plan.
- [ ] **[Operator]** Pin base images/host runtime versions in your registry and
  scanning policy. The shipped frontend Dockerfile builds with Node
  `22.22.3-alpine` (matching CI and the Vite/Vitest/jsdom toolchain); backend
  uses Python 3.12 slim, nginx uses 1.27 alpine.

## 3. First-time setup and deployment

- [x] **[Disposable-verified locally]** `docker compose --env-file deploy/.env
  --profile shared-rate-limit config --quiet` exited `0` with a freshly
  generated production-like env file.
- [x] **[Disposable-verified locally]** Backend, migrate and frontend images
  built successfully (`python:3.12-slim`, `node:22.22.3-alpine`,
  `nginx:1.27-alpine`).
- [x] **[Disposable-verified locally]** `up -d --wait` started the complete
  stack healthy and exited `0`.
- [ ] **[Operator]** Follow `docs/DEPLOYMENT.md`: copy the production env
  example, generate real secrets, set public origins/proxy CIDRs, validate
  Compose config, then build/start the stack.
- [ ] **[Operator]** Terminate TLS in front of the stack and do not publish
  PostgreSQL, Redis, backend or external service ports directly to the
  internet. Restrict access to the local host ports if not behind a proxy.
- [ ] **[Operator]** Create the first owner/company on a fresh database. The
  Compose stack applies schema migrations only; it does not create users, and
  `backend/seed.py` is development/demo data only. Use the operator bootstrap
  procedure in `docs/DEPLOYMENT.md` (fresh database check + Argon2id password +
  active owner membership), then sign in and verify `/api/auth/me`.
- [ ] **[Operator]** Configure an out-of-band process for account recovery and
  user offboarding. There is no open self-service signup or email delivery;
  employee onboarding uses owner/admin-created single-use, expiring invitation
  links shared out of band (see Team Management and `AUTH_SECURITY.md`), and
  there is no platform-admin company-creation UI/API.

## 4. Database and migrations

- [x] **[Disposable-verified locally]** One-shot `migrate` service applied the
  Alembic revision chain to fresh PostgreSQL 16; container exited `0`.
- [x] **[Disposable-verified locally]** Backend `/health/ready` returned `200`
  after migration; `alembic current` reported the head revision
  (`d4e5f6a7b8c9` after conversation-memory, profile-field, invitation and
  customer-platform revisions).
- [x] **[Disposable-verified locally]** Disposable SQLite upgrade/downgrade/
  upgrade across the revision chain passed (`upgrade head` ->
  `downgrade db205ce4fdf1` -> `upgrade head`); new tables, columns and indexes
  were present.
- [x] **[Verified locally]** PostgreSQL full backend suite runs against a
  disposable PostgreSQL 16 database created exclusively by Alembic migrations.
- [x] **[Verified locally]** SQLite default suite remains supported.
- [ ] **[Operator]** Back up the database before deploying any schema change;
  restore-rehearse into a scratch database before production changes.
- [ ] **[Operator]** For an existing database originally created by
  `create_all`, back it up and run `alembic stamp head` once before starting the
  production backend. Never run baseline `alembic upgrade head` against an
  unstamped existing schema. Never run baseline downgrade against real data.
- [ ] **[Operator]** Migrate existing SQLite data to PostgreSQL as a planned
  data migration (dump/transform/restore); it is not automated.

## 5. Redis and shared rate limiting

- [x] **[Disposable-verified locally]** Redis 7 profile started healthy and
  was reachable from the backend; shared-store keys appeared (`DBSIZE` 6 after
  auth/workflow requests).
- [x] **[Disposable-verified locally]** With Redis stopped, an auth request
  returned generic `503` (`Rate limiting service temporarily unavailable.`) with
  no URI/credential leakage; after Redis restart, Redis became healthy and
  login recovered to `200`.
- [x] **[Verified locally]** 12 Redis audit/integration tests passed against a
  disposable `redis:7-alpine` instance, including cross-process counters,
  expiry, malformed-URI rejection, fallback policy and outage behavior.
- [ ] **[Operator]** For production/multi-worker deployments, run Redis/Valkey
  with authentication, TLS (`rediss://` where supported), persistence/HA as
  appropriate, monitoring and credentials stored outside Git. Do not enable
  in-memory fallback in production.
- [ ] **[Operator]** Confirm `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true` and
  `RATE_LIMIT_STORAGE_URI` point at the real shared store before scaling
  workers/replicas.

## 6. Deployment verification and health/monitoring

- [x] **[Disposable-verified locally]** Frontend SPA returned `200` with
  `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` and
  `Referrer-Policy: no-referrer`.
- [x] **[Disposable-verified locally]** Frontend nginx proxied `/api/` requests
  to FastAPI; unauthenticated `/api/auth/me` returned `401`.
- [x] **[Disposable-verified locally]** `/health/live` and `/health/ready`
  returned `200` (readiness includes database connectivity and production
  schema revision); `X-Request-ID` was present.
- [x] **[Disposable-verified locally]** Compose logs contained zero tested
  secret values, rehearsal password or Redis URI; application request logs
  were structured JSON.
- [x] **[Disposable-verified locally]** Authenticated workflow through the
  frontend proxy: login `200` with `__Host-refresh_token` HttpOnly/Secure/
  Path=/SameSite=Lax, `/api/auth/me` `200` owner, knowledge-base create `201`
  and list `200`, refresh rotation `200`, logout `200` clearing cookie and
  invalidating both old/new access tokens (`401` afterwards).
- [x] **[Disposable-verified locally]** Dependency outage: unreachable n8n
  returned generic `502` without URL/exception/internal detail.
- [ ] **[Operator]** Configure liveness probe `/health/live` and readiness
  probe `/health/ready` in the orchestrator/load balancer (not `/health` alone).
- [ ] **[Operator]** Ship stdout JSON logs to a central collector, alert on
  health/readiness failures, `5xx` spikes, auth anomalies and storage/Redis
  outages. No Prometheus/OpenTelemetry backend is shipped.
- [ ] **[Operator]** Test TLS, HSTS/proxy headers, CORS/Origin allow-list,
  `__Host-` cookies and client-IP rate limiting end-to-end on the real domain.

## 7. n8n automation boundary

- [x] **[Verified locally]** Live integration tests exercise the backend
  boundary against an isolated disposable n8n container/test workflow without
  touching user containers or workflows.
- [x] **[Verified locally]** N8N URL/secret validation, header auth, trusted
  context contract, wrong-secret rejection, missing-path error and timeout
  handling are covered; browser never receives n8n credentials.
- [x] **[Disposable-verified locally]** Unreachable n8n dependency fails
  gracefully with a generic gateway error.
- [ ] **[Operator]** Provision n8n separately (it is not a service in
  `docker-compose.yml`). Make `N8N_WEBHOOK_URL` resolve from the backend
  container. If keeping `http://n8n:5678/...`, attach n8n to the Compose
  network with network alias/service name `n8n`, or change the URL to a real
  reachable DNS name.
- [ ] **[Operator]** Import/activate the support workflow (webhook path
  `support` by default), configure the Header Auth credential matching
  `N8N_WEBHOOK_HEADER_NAME`/`N8N_WEBHOOK_SECRET`, and run
  `POST /api/integrations/n8n_support/test` (or the legacy authenticated
  `/api/support/message` smoke path) from the deployed stack.
- [ ] **[Operator]** Back up n8n workflows/data together with the n8n
  encryption key; without the key, credentials in backups are unrecoverable.

## 8. Ollama, real LLM chat, embeddings and optional web search

- [x] **[Verified locally]** Live integration tests check local Ollama
  `/api/tags` connectivity, installed/missing model handling, timeout and
  non-success behavior without downloading models.
- [x] **[Verified locally / opt-in live]** Real server-side chat generation is
  implemented through the Ollama provider with runtime model selection,
  bounded context/timeouts, safe error mapping and `/api/ai/status`. Provider
  outage/timeout/error behavior is covered by offline tests with a controllable
  HTTP transport; the opt-in live test
  (`SUPPORTPILOT_LIVE_OLLAMA=1 python -m pytest tests/test_live_llm_ollama.py -q`)
  runs against a reachable local Ollama runtime without downloading models.
- [x] **[Verified locally]** Default `EMBEDDING_PROVIDER=hashing` is local,
  deterministic and requires no Ollama; knowledge/RAG tests cover retrieval and
  citation boundaries.
- [x] **[Verified locally]** Optional SearXNG web search is disabled by default
  and exercised in tests with a fake HTTP transport: explicit `/web` queries
  only, private-identifier/company-name blocking before any network call,
  untrusted result framing, source titles/URLs and honest
  not-configured/empty/failure statuses.
- [ ] **[Operator]** Ensure Ollama is running and reachable from the backend
  container (`OLLAMA_BASE_URL`) with at least one chat model already installed;
  verify `GET /api/ai/status` returns `available: true` and a smoke chat
  answers. No model is auto-downloaded by the app.
- [ ] **[Operator]** If using `EMBEDDING_PROVIDER=ollama`, make
  `OLLAMA_BASE_URL` reachable from the backend container and pull the
  configured embedding model (`nomic-embed-text` or chosen model). This
  environment had chat models but no embedding model installed; live embedding
  generation was not performed.
- [ ] **[Operator]** Run `POST /api/integrations/ollama_local/test`, upload a
  test document, verify embeddings/retrieval and monitor latency/resource use.
  Do not route untrusted content into tool execution; RAG content is untrusted
  and cannot authorize automation.
- [ ] **[Operator]** Optional web search: deploy a self-hosted SearXNG instance
  not exposed publicly without access control, set `WEB_SEARCH_PROVIDER=searxng`
  and `SEARXNG_BASE_URL`, and verify `/web <public query>` returns citations
  while private identifiers are refused. Leave unset to keep web search off.

## 9. Inbound and outbound webhooks

- [x] **[Verified locally]** Inbound webhook receiver enforces HMAC over
  timestamp + event ID + raw body, replay window, body-size limit, idempotency
  and generic error responses; signing secrets are encrypted at rest.
- [x] **[Verified locally]** Outbound webhook provider enforces operator host
  allow-list, no redirects, no URL credentials/query secrets, bounded timeout
  and encrypted signing secrets.
- [x] **[Verified locally]** Loopback live tests verified signatures, headers,
  idempotency, allow-list, rejection, timeout and no hidden retries.
- [ ] **[Operator]** Configure `INTEGRATION_WEBHOOK_ALLOWED_HOSTS` with the
  exact production destination host(s)/port(s), TLS validation and egress
  firewall rules. Empty allow-list disables outbound webhooks by design.
- [ ] **[Operator]** Provision and rotate the real webhook signing secret in
  the UI/API and store it securely; execute the outbound webhook test against
  the real destination after authorization. Test an actual inbound webhook
  from the real sender with timestamp/HMAC validation.

## 10. Backup, restore and disaster recovery

References: `backend/docs/BACKUP_AND_RECOVERY.md` and
`backend/docs/DATABASE_MIGRATIONS.md`.

- [x] **[Disposable-verified locally]** SQLite online backup/restore: backup
  created with `PRAGMA integrity_check=ok`, restore refused without
  `--confirm-restore`, explicit restore created a pre-restore snapshot and
  restored original data with integrity `ok`.
- [x] **[Disposable-verified locally]** PostgreSQL documentation procedure on a
  disposable PostgreSQL 16 container: `pg_dump --format=custom`,
  `pg_restore --list` showed the table entry, restore into a new scratch
  database succeeded and the restored row matched.
- [x] **[Disposable-verified locally]** Knowledge file archive/restore with
  `tar -czf` / `tar -xzf` listed entries and restored matching SHA-256.
- [ ] **[Operator]** Back up together: PostgreSQL (or SQLite), knowledge files
  (`/data/knowledge`), deployment secrets, n8n data and n8n encryption key.
  Inconsistent points in time can lose documents or make backups unusable.
- [ ] **[Operator]** Store encrypted backups off-host with retention and access
  controls; schedule backups (no scheduler is shipped) and test restore
  regularly. PostgreSQL WAL archiving/PITR is operator-managed and not
  automated.
- [ ] **[Operator]** Rehearse restoration into an isolated environment before
  production changes; never overwrite a live database without a verified
  pre-restore snapshot and an approved change window.

## 11. Troubleshooting guide

| Symptom | Checks and action |
|---|---|
| Stack will not start in production | Inspect startup validation errors. Set `APP_ENV=production`, `COOKIE_SECURE=true`, explicit `CORS_ORIGINS`, strong `JWT_SECRET`, valid `INTEGRATION_ENCRYPTION_KEY`, non-empty `TRUSTED_PROXY_IPS` if trusting proxy headers, and valid `RATE_LIMIT_STORAGE_URI`. |
| `/health/ready` returns `503` | Check database reachability/credentials; confirm `alembic current` equals the shipped head (`d4e5f6a7b8c9`) and the migrate service succeeded. If an existing schema predates the later revisions, back up then `alembic stamp db205ce4fdf1` and `alembic upgrade head`; only run `alembic stamp head` when all head tables/columns already exist. Avoid reserved characters in `POSTGRES_PASSWORD` unless URL-safe/percent-encoded. |
| Migrate container fails/exits non-zero | Read `docker compose ... logs migrate`; check DB health first. Never delete volumes or run destructive SQL to "fix" migration state; restore from backup or coordinate a reviewed migration. |
| Login/registration returns `429` | Confirm `TRUST_PROXY_HEADERS=true` with the proxy CIDR in `TRUSTED_PROXY_IPS` so clients are not sharing one proxy IP bucket; login and signup buckets are separate per endpoint. Respect `Retry-After` / `X-Customer-Auth-Code`. |
| Customer OTP screen resend disabled / expired code | Wait for the cooldown countdown (or `Retry-After`), request a new code, and enter the latest six-digit email code. If signup said verification pending, continue on the verification screen with the same email. |
| Rate-limited endpoints return `503` | Shared Redis/Valkey is unreachable or misconfigured (`RATE_LIMIT_REQUIRE_SHARED_STORAGE=true`). Check `docker compose ... ps redis`, Redis health/credentials/TLS; fail-closed behavior is intentional. |
| Login succeeds but refresh/logout/cookies fail | Confirm HTTPS in production, `COOKIE_SECURE=true`, exact browser `Origin` in `CORS_ORIGINS`, no `Domain` on `__Host-` cookie, and proxy forwards `Host`/`Origin` properly. Do not weaken production cookie policy. |
| `401` after logout/refresh | Expected: logout revokes all user sessions/access tokens; refresh rotates and reuse revokes the session family. Sign in again. |
| `403`/`404` on tenant resources | Confirm active user membership/company and role permissions. Company context is derived from the session; supplying another `company_id` is rejected. |
| Frontend `/api` returns `404` or CORS errors | Same-origin Compose uses nginx proxy (keep `VITE_API_BASE_URL` empty at build time). Split deployments must rebuild with the absolute public `VITE_API_BASE_URL` and list the frontend origin in `CORS_ORIGINS`. |
| Support chat returns `502`/`503`/`504` | For the legacy n8n gateway (`/api/support/message`), check n8n reachability, `N8N_WEBHOOK_URL` DNS/network alias, workflow active path, header secret match and timeout. For agent chat, `503`/`504` may indicate the local LLM provider is unreachable/timed out or no chat model is installed: check `GET /api/ai/status` and Ollama (`OLLAMA_BASE_URL`, installed chat models). Responses are intentionally generic; inspect backend structured logs by request ID without exposing secrets. |
| Ollama / LLM / embedding errors | Confirm `OLLAMA_BASE_URL` resolves from the backend, Ollama is running and at least one chat model is installed for conversational answers; `/api/ai/status` reports the selected model or safe error code. No model is auto-downloaded. If using `EMBEDDING_PROVIDER=ollama`, pull the configured embedding model and check timeouts; switch to `EMBEDDING_PROVIDER=hashing` only if Ollama embeddings are not required. |
| `/web` query says web search is unavailable | Expected when `WEB_SEARCH_PROVIDER` or `SEARXNG_BASE_URL` is blank. To enable, point `SEARXNG_BASE_URL` at an operator-run SearXNG instance, set `WEB_SEARCH_PROVIDER=searxng`, and check backend connectivity/timeouts. Private identifiers and company/user names are blocked by design. |
| Outbound webhook blocked | Add exact `host[:port]` to `INTEGRATION_WEBHOOK_ALLOWED_HOSTS`; redirects, URL credentials/query secrets, non-allow-listed destinations and invalid TLS are rejected. Test with fake destination only in test tooling, never as production. |
| Knowledge upload fails | Check file type/size (10 MiB app cap, nginx 12 MiB), `KNOWLEDGE_STORAGE_DIR` writable by container user, disk space, PDF page/text limits and extraction errors. |
| Backup restore missing documents | Restore DB and `/data/knowledge` from the same backup point; ensure n8n data and encryption key are restored together. |

## 12. Security responsibilities

Application controls are implemented and tested in this repository: Argon2id
password hashing, JWT issuer/audience/expiry/session validation, access-token
revocation registry, refresh-token rotation/replay detection, HttpOnly Secure
session cookies in production, tenant/role checks, trusted-proxy client IP
handling, CORS origin validation, local knowledge retrieval boundaries,
encrypted integration/webhook secrets, structured secret redaction and generic
error responses.

- [ ] **[Operator]** Own TLS/ingress hardening, firewall/egress rules, host and
  container patching, Docker/network access control, least-privilege service
  accounts and secret manager/key rotation.
- [ ] **[Operator]** Restrict who can reach PostgreSQL, Redis, n8n, Ollama and
  backup storage; enable DB/Redis authentication and encryption as available;
  never expose these services to the public internet.
- [ ] **[Operator]** Protect `/data/knowledge`, database backups, `.env` files
  and n8n encryption keys with encryption at rest and access auditing.
- [ ] **[Operator]** Monitor/audit admin/member changes, integration credential
  changes, automation approvals/executions, failed logins, webhook rejections
  and 5xx/rate-limit storage outages. Define incident response, credential
  rotation and user offboarding procedures.
- [ ] **[Operator]** Review `COMPANY_DASHBOARD.md`, `AUTH_SECURITY.md`,
  `N8N_SECURITY.md`, `KNOWLEDGE_BASE.md`, `AGENT_PLATFORM.md` and
  `AUTOMATION_PLATFORM.md` before enabling those features for real tenants.
  Known boundaries: no email delivery/password-reset email or open
  self-service signup, invitations require the target email (new users
  register through the invite; existing users sign in to accept), email change
  is unsupported, and no external identity provider/MFA integration is
  shipped.

## 13. Rollback and recovery

1. Take and verify a pre-deploy database + knowledge-files backup; record the
   deployed commit/image digests and environment/secrets version.
2. For application rollback, redeploy the previous known-good commit/images
   with compatible configuration, then verify `/health/live`, `/health/ready`,
   login and core tenant flow.
3. For schema rollback, prefer restoring the verified pre-deploy backup into a
   scratch database, validating it, then switching over in a change window.
   `alembic downgrade -1` is only for the most recent additive migration and
   never for the baseline on real data.
4. Restore knowledge files with the matching database backup; restore n8n
   data with its encryption key; rotate secrets after suspected compromise and
   re-issue sessions if needed.
5. Redis rate-limit data is intentionally ephemeral; if the shared store is
   lost, restore/provision a healthy store before restoring traffic, because
   production with shared storage fails closed with `503`.

- [ ] **[Operator]** Document on-call/rollback authority, maintenance window
  and communication plan before production rollout.

## 14. Final local verification evidence (reverified 2026-12-17)

- Backend default SQLite suite: **279 passed, 9 skipped** (460.74s).
- Backend disposable PostgreSQL 16 suite: **278 passed, 10 skipped**
  (573.15s; extra skip is the SQLite-only PRAGMA test).
- Redis audit/integration tests: **12 passed** (21.31s) against disposable
  `redis:7-alpine`.
- Live integration tests: **9 passed** (7.42s) using loopback signed webhook
  receiver + disposable n8n + local Ollama `/api/tags`; no model downloads.
- Frontend service tests: **54 passed**; component tests: **29 passed**;
  production build passed with Node `22.22.3`; `npm audit` and
  `npm audit --omit=dev` both reported **0 vulnerabilities**.
- 2026-12-16 isolated Compose rehearsal: config, image build, `up -d --wait`,
  first-run migration, health/proxy/auth/refresh/logout knowledge workflow,
  n8n/API dependency failure handling, Redis outage/recovery and cleanup
  passed as detailed above. 2026-12-17 revalidation: production and
  development Compose config validation both exited `0`.
- 2026-12-17 backup/restore rehearsals: SQLite backup/restore (explicit
  confirmation, pre-restore snapshot, restored data), PostgreSQL dump/restore
  into a scratch database and knowledge archive round-trip all passed as
  detailed above.
- GitHub Actions workflow was reviewed locally (Node `22.22.3`, Python `3.12`,
  read-only permissions, no deployment job); YAML parsed successfully. Remote
  execution is **[Authorization]** and has not been performed.

## 15. Remaining operator / authorization items

- [ ] Provision and harden production HTTPS/DNS/reverse proxy/host firewall.
- [ ] Generate and store real production secrets; rotate before/after handover
  as appropriate.
- [ ] Run production-like PostgreSQL/Redis operations, backup schedule,
  off-host retention and restore rehearsal.
- [ ] Bootstrap initial owner/company and onboard real users/roles; define user
  offboarding and password-reset procedures.
- [ ] Attach/provision real n8n workflow + header credential; verify from the
  deployed backend container.
- [ ] If using Ollama embeddings, install an embedding model and verify real
  embedding/retrieval; otherwise document `EMBEDDING_PROVIDER=hashing`.
- [ ] Approve and configure real outbound webhook destinations and allow-list;
  verify inbound webhook signatures from the real sender.
- [ ] Configure log shipping, monitoring/alerting, capacity and scaling policy
  (shared Redis required for >1 worker/replica).
- [ ] Authenticate/authorize the remote GitHub Actions run and any external
  deployment pipeline **[Authorization]**.
- [ ] Review rollback/recovery runbook with the on-call/operations owner.

## 16. Customer portal (five-company discovery and support)

- [x] **[Verified locally]** Customer identity is separate from company staff:
  `customer_accounts` with `ptype=customer` tokens, never a
  `CompanyMembership`; staff and customer tokens are mutually rejected.
- [x] **[Verified locally]** Registration requires a real SMTP-configured
  verification email. Codes are CSPRNG-generated, Argon2id-hashed, expiring,
  single-use, attempt-limited and resend-limited; no code appears in API
  responses or logs.
- [x] **[Verified locally]** Authenticated directory, company details,
  services/packages/pricing, grounded discovery recommendations, customer
  code verification, purchase history and company-scoped support.
- [x] **[Verified locally]** Five fictional companies and ten fictional demo
  customers seeded idempotently; the existing owner company/account is
  untouched.
- [ ] **[Operator]** Configure SMTP (`SMTP_HOST`, `SMTP_PORT`,
  `SMTP_FROM_EMAIL`, TLS/SSL and credentials as needed) before enabling
  self-service customer signup. Without it, registration returns an honest
  `503` configuration error.
- [x] **[Verified locally]** Registration-end-to-end auth lifecycle regression
  coverage: race-safe duplicate signup (`409 account_exists` /
  `verification_pending`), pending-verification login recovery, OTP expiry and
  attempt-limit errors, resend cooldown/`Retry-After`, email failure rollback
  (`503 email_unavailable`), independent login/signup rate-limit buckets,
  Origin checks, refresh rejection for unverified accounts, bearer/cookie
  logout revocation, persistent session restoration and failed-logout marker.
- [x] **[Verified locally]** Optional Mailpit Compose profile
  (`--profile mail-testing`; web UI `127.0.0.1:8025`, SMTP `1025`) captures OTP
  emails in development without a real SMTP account and is excluded from the
  normal stack.
- [x] **[Verified locally]** Customer entry recovery UX: an unverified login
  or duplicate signup moves to the verification screen, failed resends show
  the cooldown countdown from backend metadata, duplicate submits are blocked,
  and explicit logout prevents a surviving cookie from restoring the session.
- [ ] **[Operator]** Run `python seed_customer_demo.py` in the backend
  environment if the five demonstration companies should be present.
