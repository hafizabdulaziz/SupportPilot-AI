# SupportPilot-AI Release Checklist & Operator Handover

Last updated: 2026-12-26

> **Public production deployment update (2026-12-27):** the project is
> deployed on Vercel (frontend SPA with same-origin `/api` proxy + FastAPI
> backend serverless function), Neon PostgreSQL at Alembic head
> `b3c4d5e6f7a8`, Google Gemini (`LLM_PROVIDER=gemini`, backend-only key) and
> real SMTP. The frontend Vercel project was renamed from
> `supportpilot-ai-frontend` to `supportpilot-ai` and now serves the shorter
> public URL `https://supportpilotapp.vercel.app` (the former
> `https://supportpilot-ai-frontend.vercel.app` address remains an alias).
> Backend URL: `https://supportpilot-ai-backend.vercel.app`. The preferred
> `supportpilot.vercel.app` and `supportpilot-app.vercel.app` subdomains were
> already occupied by unrelated applications; `supportpilot-ai.vercel.app`
> redirected to Vercel's login/SSO host so that alias was removed and is not
> claimed. See
> [DEPLOYMENT.md](DEPLOYMENT.md#public-production-deployment-vercel--neon--gemini)
> for the current architecture, env vars, verification evidence and remaining
> limitations. Earlier date-stamped notes below describe the local Compose
> audit and are retained as historical evidence; where they state that no
> Vercel deployment exists or cite an older migration head, this update
> supersedes them.

This is the single consolidated checklist for releasing and operating
SupportPilot-AI. It describes what is verified locally, what requires operator
action, and what requires explicit authorization. It does not replace the
security/deployment references it links to.

## Release status summary

**Verdict: DEPLOYED AND VERIFIED PUBLICLY (Vercel + Neon + Gemini + SMTP), WITH DOCUMENTED LIMITATIONS**

- Application code, migrations, security controls, frontend build/tests,
  backend `462 passed, 11 skipped, 1 warning`, frontend service tests `97 passed`,
  component tests `74 passed`, browser E2E `68/68`, responsive audit
  `295/295`, real local Ollama customer AI paths, backups and the local Docker
  runtime are verified locally.
- Public production is verified end-to-end on Vercel + Neon + Gemini + SMTP:
  backend `/health`, `/health/live`, `/health/ready` ready with database
  connected; real registration + SMTP OTP + verification + session reload via
  the same-origin proxy; profile/avatar/theme persistence; Brandora owner and
  pricing answers from persisted data via Gemini with no relationship created;
  purchase-specific verification gating; mobile overflow checks on public
  pages. Final release verification on 2026-12-27 additionally passed
  `51/51` browser/API workflow checks (registration/OTP/login/refresh, Gemini
  company chat, chat history/New Chat, customer order draft/confirmation,
  staff order processing and internal notes, customer privacy, company
  isolation, analyst read-only restrictions) and `14/14` quotation-flow checks
  (manual quotation send, customer visibility/acceptance, cancellation).
  Details and remaining limitations (no shared Redis rate-limit store,
  ephemeral staff knowledge `/tmp` storage, no paid avatar bucket) are in
  DEPLOYMENT.md.
- No GitHub push or automatic Vercel Git deployment was performed; deployments
  were explicit Vercel CLI commands.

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
  (`c1d2e3f4a5b6` after conversation-memory, profile-field, invitation,
  customer-platform, catalogue-orders, access-code, explicit
  customer-code-verification and persisted customer-greeting/theme revisions).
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
| `/health/ready` returns `503` | Check database reachability/credentials; confirm `alembic current` equals the shipped head (`c1d2e3f4a5b6`) and the migrate service succeeded. If an existing schema predates the later revisions, back up then `alembic stamp db205ce4fdf1` and `alembic upgrade head`; only run `alembic stamp head` when all head tables/columns already exist. Avoid reserved characters in `POSTGRES_PASSWORD` unless URL-safe/percent-encoded. |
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

## 14. Final local verification evidence (reverified 2026-12-25)

### 2026-12-25 final audit and AI reliability verification

- Backend full default suite: **423 passed, 11 skipped, 1 warning** in
  **2954.79s (49:14)** on the constrained 8 GB host; the only warning is
  anyio's `PytestRemovedIn10Warning`. New coverage verifies deterministic
  bounded catalogue overviews (English and Roman Urdu), complete-only Ollama
  streaming (`done: true`), `llm_incomplete` on premature stream close without
  persisting partial assistant text, discovery fallback on `LLMError`, and
  stream timeout/error events.
- Frontend: `npm run test:all` passed **97 service tests** and **74 component
  tests** across 14 files; `npm run build` passed. Component coverage includes
  partial/interrupted stream labelling and empty vs incomplete answers.
- Responsive browser audit: 12 staff views at 6 viewports produced 72 checks
  per theme/run in `audit-responsive.json`, `audit-responsive-light.json` and
  `audit-responsive-dark.json`; all reported `badCount=0`, `smallCount=0` and
  no horizontal overflow. Customer portal screenshots covering entry,
  discovery, company detail, support/order drawers, quotes, my-companies and AI
  assistant were captured at 1366px and 390px in light/dark themes before the
  final partial-label/timeout frontend edit; that edit is covered by component
  tests.
- Real local Ollama benchmark (2026-12-25, `llama3.2:3b`, real FastAPI customer
  endpoints on a loopback port, disposable SQLite seeded only with fictional
  demo data, verification email captured in-process so no real email was sent):
  - **Deterministic broad catalogue (`model: "rules"`)**: full Webora Digital
    overview (5,586 chars, 14 services, 21 packages with all displayed prices,
    11 policies/FAQs, demo disclaimer, no other-company leakage, under the
    7,200-char bound) returned in 405.4 ms for the full list query, 86.1 ms for
    a services question, 53.1 ms for Roman Urdu sync and 57.7 ms streamed
    (first delta 55.9 ms; event order `meta`, `delta`, `done`). Motionova
    company-switch overview returned 4,999 chars (14 services, 19 packages, 11
    policies) in 75.0 ms with no Webora/Business Website leakage.
  - **Deterministic policy guards**: payment-method/deposit question as an
    unverified customer returned `payment_verification_required` in 39.7 ms,
    with the verification instruction plus general manual/offline payment
    policy and no online-payment claim; the full deposit/milestone policy is
    included in the verified catalogue overview above.
  - **Real LLM support questions (sync)**: 8 complete HTTP 200 responses in
    4.14–34.13s wall time (backend LLM time 4.08–34.05s; prompt 3,497–4,173
    chars), all passing content checks: revision policy (two rounds), multi-part
    package + revision question, Roman Urdu revision answer, unverified
    purchase request (asks for customer code; no purchase reference),
    verified purchase request (cites `WEB-ORD-1042`), Business Website price
    (`USD 299.00`), Starter Website follow-up (`USD 149.00`), and Motionova
    2D Explainer Video timeline (3–4 weeks; no Webora/Business Website leak).
  - **Real LLM streaming**: delivery-timeline question produced 24 events
    (`meta`, 22 `delta`, `done`), first delta at **12.33s**, total **15.56s**,
    112-char correct answer (3–4 weeks); server LLM time 15.45s.
  - **Customer-code privacy check**: verification flow created the relationship
    and `verify-code` returned HTTP 200 `verified=true`; the unverified support
    prompt contained no purchase reference and no verified-purchase-history
    block (it instructed requesting the customer code), while the verified
    prompt included the purchase history block and reference. The verified
    answer cited `WEB-ORD-1042`.
  - **Discovery (real Ollama)**: English shop request HTTP 200 in 41.55s
    (inference 41.47s) and Roman Urdu request HTTP 200 in 16.50s (inference
    16.44s); both returned grounded recommendations (Webora Digital, Brandora
    Group) and language-appropriate answers. The 3B model's wording for the
    English request recommended the adjacent Website Care Basic maintenance
    package rather than a website-build package: grounded in persisted rows,
    not fabricated, but wording quality remains model-dependent. Two concurrent
    discovery requests both returned HTTP 200 (40.07s and 56.19s; 56.24s wall)
    without a crash.
  - **Client disconnect**: closed the stream 1.8 ms after the first delta; the
    user message was persisted but **no assistant message followed**; health
    remained 200. The cancelled stream did not emit a completion timing log
    (expected; timing is logged after completion).
  - **Fault injection (in-process simulated doubles, labelled simulated)**:
    discovery provider unavailable returned HTTP 200 `model: "rules"` in
    232.4 ms with 2 catalogue recommendations and an explicit "AI wording
    service is temporarily unavailable" message; support provider unavailable
    returned HTTP 503 "The AI provider is temporarily unavailable." in 255.3 ms;
    streaming timeout emitted `meta` + `error` (`code: llm_timeout`) with 0
    answer chars and no fabricated text.
  - **Cold-start and environment limits**: the separate warm-up call took
    3.79s because the model was already resident in Ollama memory. Earlier raw
    `llama3.2:3b` provider baselines on this host measured about 11.17s total /
    0.32s first token warm (~7.31 tok/s) and about 39.6s total / 28.83s first
    token on cold model load. An intermediate benchmark run hit the 80s client
    timeout under cold-model/host contention (backend provider call logged at
    64.6s, 684 prompt tokens, 27 completion tokens). Cold-start latency is
    therefore hardware-dependent and can still hit backend 70s/client 80s
    bounds; once warm, every real-LLM scenario above completed within the
    bounds.
- 2026-12-25 final runtime audit: backend and frontend images rebuilt and only
  those two containers recreated with `docker compose --env-file deploy/.env up
  -d --no-deps --force-recreate backend frontend`; PostgreSQL volume
  `supportpilot_postgres_data`, the DB container, Ollama and n8n were not
  recreated or modified. `/health`, `/health/ready` and the nginx-proxied
  `/health/ready` returned `200`; `/api/customer/companies` remained
  authenticated (`401` unauthenticated) and the SPA served the rebuilt bundle
  with security headers. Database state after rebuild: 6 companies (5 demo),
  18 customer accounts, 13 relationships, 1 `customer_orders` row, 0 legacy
  `orders`, Alembic `a9b8c7d6e5f4`. A PostgreSQL custom-format `pg_dump`
  verification and SQLite `PRAGMA integrity_check` passed; no Vercel deployment
  was performed.

### 2026-12-25 customer portal greeting, profile, theme and password verification

- Backend full default suite: **434 passed, 11 skipped, 1 warning** in
  **1669.85s (27:49)**; the only warning is anyio's
  `PytestRemovedIn10Warning`. The 11 skipped tests are the opt-in live/external
  integration suites whose environment flags were not set: 5 Redis
  integration tests, 1 live Ollama LLM check, 2 live Ollama provider checks,
  2 live n8n checks and 1 Mailpit SMTP test. The new customer greeting,
  profile/theme, password-change, migration-backfill and staff regression
  coverage ran in the default suite and passed.
- Frontend: `npm run test:all` passed **94 service tests** and **63 component
  tests** across 14 files; `npm run build` passed (Vite emitted its existing
  main-chunk >500 kB advisory). Component/session coverage includes the
  backend greeting, profile/theme persistence and failure revert, read-only
  email, password-change validation and the neutralized entry heading.
- Runtime PostgreSQL migration: a pre-migration `pg_dump` backup was taken,
  then the one-shot `migrate` service applied `a9b8c7d6e5f4 -> c1d2e3f4a5b6`.
  All 21 existing customer accounts were backfilled
  `returning_customer = true` and `theme_preference = 'dark'`; counts were
  preserved (21 accounts / 16 verified / 14 relationships / 1 order /
  5 conversation messages / 6 companies / 19 email verifications). Only the
  backend and frontend containers were rebuilt/recreated; PostgreSQL, its
  volume and the external Ollama/n8n runtime were not replaced. `/health`,
  `/health/ready` and the nginx-proxied `/health` returned `200`; the rebuilt
  SPA bundle contains the profile/settings, theme and password UI; protected
  customer endpoints returned `401` unauthenticated.
- Live rolled-back PostgreSQL transaction verification (no test rows left
  behind): new accounts default to `returning_customer = false` and
  `theme_preference = 'dark'`; the login flow persists `returning_customer =
  true` in the same commit as the new session; wrong current password, short
  password and unchanged password are rejected; the new password is Argon2id
  hashed and the old one no longer verifies; other customer sessions are
  revoked while the current session stays valid; profile name and theme
  persist; wrong and cross-owner customer codes are rejected while the
  owner's matching code verifies and persists; another account sees no
  relationships.
- Live real local Ollama (`llama3.2:3b`): the full company support stream
  produced 101 deltas / 463 characters in 19.7s with `done.model =
  "llama3.2:3b"` and `verified = true`; global discovery returned 2 grounded
  recommendations / 597 characters in 63.1s with `model = "llama3.2:3b"`.
  Simulating an in-process provider outage produced an honest
  `llm_unavailable` error event with no delta/done event and persisted only
  the user message after the prior complete turn. Broad catalogue questions
  remain deterministic (`model = "rules"`).
- Customer portal sections (Dashboard, Discover, Services, Orders, Quotes,
  Payments, Deliverables, Support, AI Assistant, Notifications, My Companies,
  Profile) were mapped against the existing backend APIs; fixes in this pass
  cover the greeting, profile/settings, theme persistence, password change,
  support drawer company keying and entry heading. No staff portal frontend
  files were changed. No browser-level visual test of the new profile UI was
  performed in this pass; component tests cover its interactions.
- Vercel readiness: no Vercel deployment, push or external browser test was
  performed. The external-dependency constraints (public HTTPS backend,
  managed PostgreSQL 16 at `c1d2e3f4a5b6`, reachable Ollama, SMTP, CORS and
  cross-site cookies; local Ollama is unreachable from Vercel) are documented
  in `docs/DEPLOYMENT.md`.

### 2026-12-17 historical evidence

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
- [x] **[Verified locally]** Customer AI reliability hardening: broad catalogue
  overview questions (including Roman Urdu) are answered deterministically from
  persisted rows with `model: "rules"` and a 7,200-character bound; Ollama
  streams are complete only on `done: true` (a premature close produces
  `llm_incomplete` without persisting partial assistant text); discovery falls
  back to grounded catalogue matches with `model: "rules"` when the model is
  unavailable; client deadlines (80s request/discovery, 85s total / 75s idle
  stream) leave headroom over the backend 70s bound and partial streamed text
  is explicitly labelled as interrupted.
- [x] **[Verified locally]** Backend and frontend images rebuilt on 2026-12-25
  and only those two containers recreated with `--no-deps`; `/health`,
  `/health/ready` and proxied `/health/ready` returned `200`, both containers
  reported healthy, the PostgreSQL container/volume and n8n container were
  unchanged, and data counts were preserved (6 companies / 5 demo, 18 customer
  accounts, 13 relationships, 1 `customer_orders` record, 0 legacy `orders`;
  Alembic head `a9b8c7d6e5f4`).
- [ ] **[Operator]** To preview the SPA on Vercel, set the Vercel project Root
  Directory to `frontend`, provide a public HTTPS backend via
  `VITE_API_BASE_URL`, managed PostgreSQL 16 at Alembic head, a reachable
  Ollama runtime with an installed chat model, SMTP for OTP, and add the exact
  Vercel preview/production origin(s) to `CORS_ORIGINS` with
  `COOKIE_SECURE=true` and `COOKIE_SAME_SITE=None` for cross-site refresh
  cookies. No Vercel preview or production deployment was performed.
