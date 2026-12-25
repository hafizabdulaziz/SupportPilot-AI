# Deployment Guide

Two supported topologies:

**(A) Docker Compose (same origin, recommended for self-hosting)**
`browser -> nginx frontend :8080 -> /api proxy -> FastAPI :8000 -> PostgreSQL`

**(B) Separately deployed frontend and backend**
`browser -> static frontend (VITE_API_BASE_URL=https://api.example.com, e.g. Vercel) -> FastAPI`
with `CORS_ORIGINS` containing the exact frontend origin(s) and, for
cross-site hosts, `COOKIE_SECURE=true` + `COOKIE_SAME_SITE=None`.

In both cases terminate TLS at a reverse proxy in front of the stack.

For the consolidated release checklist, operator handover, troubleshooting,
security responsibilities and rollback runbook, see
[RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

## Docker Compose

`deploy/.env.example` is a **production-oriented** example (APP_ENV=production,
COOKIE_SECURE=true, explicit HTTPS CORS origin, trusted proxy CIDR). For a plain
HTTP localhost stack use `deploy/.env.development.example` instead.

For a plain-HTTP local stack:

```bash
cp deploy/.env.development.example deploy/.env
docker compose --env-file deploy/.env up --build
# frontend: http://127.0.0.1:8080    backend: http://127.0.0.1:8000
```

For a real deployment, terminate TLS at a reverse proxy in front of the stack,
copy the production example, fill in real secrets and the public HTTPS origin,
then build/start (use the Redis profile when enabling shared rate limiting):

```bash
cp deploy/.env.example deploy/.env     # fill every placeholder; never commit it
docker compose --env-file deploy/.env --profile shared-rate-limit up -d --build --wait
```

The production example sets `APP_ENV=production`, `COOKIE_SECURE=true` and an
explicit HTTPS `CORS_ORIGINS`, so startup validation fails closed until those
values are valid. Compose interpolates `POSTGRES_PASSWORD` into `DATABASE_URL`;
generate a URL-safe value (for example hex) or percent-encode reserved
characters, and generate fresh secrets rather than using example placeholders.
n8n and Ollama are external service boundaries, not services in this Compose
file; make their configured URLs reachable from the backend container (see the
operator steps in [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md)).

Startup sequence: `db` becomes healthy -> the one-shot `migrate` service runs
`alembic upgrade head` -> the backend starts -> the frontend starts. A failed
migration prevents the backend from starting. `/health/ready` additionally
returns 503 until the database revision matches the shipped head (production
only), while `/health/live` stays independent.

PostgreSQL and Redis are not published; only the frontend and backend bind to
`127.0.0.1`. Optional shared rate-limit store:

```bash
docker compose --env-file deploy/.env --profile shared-rate-limit up -d redis
# then in deploy/.env:
#   RATE_LIMIT_STORAGE_URI=redis://redis:6379/0
#   RATE_LIMIT_REQUIRE_SHARED_STORAGE=true   # recommended for production
# restart backend
```

For multiple workers or production, use Redis/Valkey and set
`RATE_LIMIT_REQUIRE_SHARED_STORAGE=true` so startup fails closed if the shared
store is missing. When a shared store is configured in production, in-memory
fallback is disabled automatically and Redis outages return a generic `503`;
URI credentials are never logged. `RATE_LIMIT_IN_MEMORY_FALLBACK` is a
development/test-only fallback and does not weaken production policy.

### Backend verification commands

```bash
cd backend
python -m pytest -q                              # default disposable SQLite suite
python scripts/run_postgres_tests.py -q          # disposable PostgreSQL 16 + Alembic
# disposable local Redis for the shared-rate-limit verification:
#   docker run -d --rm --name supportpilot-test-redis -p 127.0.0.1::6379 \
#     redis:7-alpine redis-server --save "" --appendonly no
#   docker port supportpilot-test-redis 6379/tcp   # take the mapped port
SUPPORTPILOT_TEST_REDIS_URL=redis://127.0.0.1:<port>/0 \
  python -m pytest tests/test_rate_limit_redis_integration.py \
    tests/test_rate_limit_redis_audit.py -q
python scripts/run_live_integration_tests.py -q  # local webhooks + disposable n8n + local Ollama
```

`run_postgres_tests.py` uses the local `postgres:16-alpine` image (never pulls
implicitly), creates a uniquely named container/database, applies Alembic
migrations, and removes only its own container on exit. Live tests use
disposable/loopback services and never contact real external destinations.
Remove the disposable Redis container after verification.

Frontend verification from `frontend/`:

```bash
npm test
npm run test:components
npm run build
```

### First-run database

The `migrate` service applies `alembic upgrade head` automatically on `up`. To
run it explicitly:

```bash
docker compose --env-file deploy/.env run --rm migrate
```

If you point the stack at an **existing** database created by
`create_all`, stamp it once instead (after a backup) - the migrate service
would otherwise fail and block startup:

```bash
docker compose --env-file deploy/.env run --rm backend alembic stamp head
```

See `backend/docs/DATABASE_MIGRATIONS.md`.

Moving existing SQLite data into PostgreSQL is an operator data migration
(dump/transform/restore); it is not automated by the app.

### First-run owner bootstrap

The Compose stack creates the migrated schema only; it does not create a user
or company, and `backend/seed.py` is development/demo data only. On a fresh
database create the first company plus an active `owner` membership with an
Argon2id-hashed password in one transaction. The script refuses if any user
already exists, so it cannot be used to add an owner or company to an existing
deployment. Additional companies and account recovery remain operator data
tasks; the application itself exposes no platform-admin company-creation flow.
Employee onboarding for a company uses owner/admin invitations (single-use,
expiring links) from Team Management; there is no open self-service signup or
email delivery.

PowerShell (password is read without echoing and is not stored in shell
history; remove the temp env vars afterwards):

```powershell
$env:COMPANY_NAME = "Example Support"
$env:COMPANY_SLUG = "example-support"
$env:OWNER_EMAIL = "owner@example.com"
$env:OWNER_PASSWORD = Read-Host "Initial owner password"
@'
import os
from app.database import SessionLocal
from app.models import Company, User, CompanyMembership
from app.security import hash_password

db = SessionLocal()
try:
    if db.query(User).count():
        raise SystemExit("Refusing bootstrap: users already exist.")
    company = Company(name=os.environ["COMPANY_NAME"], slug=os.environ["COMPANY_SLUG"].strip().lower(), status="active")
    user = User(email=os.environ["OWNER_EMAIL"].strip().lower(), hashed_password=hash_password(os.environ["OWNER_PASSWORD"]), is_active=True)
    db.add_all([company, user]); db.flush()
    db.add(CompanyMembership(user_id=user.id, company_id=company.id, role="owner", status="active"))
    db.commit()
    print(f"Created company_id={company.id} owner_user_id={user.id}")
except Exception:
    db.rollback(); raise
finally:
    db.close()
'@ | docker compose --env-file deploy/.env run --rm -T --no-deps -e COMPANY_NAME -e COMPANY_SLUG -e OWNER_EMAIL -e OWNER_PASSWORD backend python -
Remove-Item Env:COMPANY_NAME,Env:COMPANY_SLUG,Env:OWNER_EMAIL,Env:OWNER_PASSWORD
```

Bash uses the same Python block; `read -rsp "Initial owner password: " OWNER_PASSWORD; echo`,
`export` the four variables instead of setting `$env:...`, then `unset OWNER_PASSWORD`
after the command. The procedure was verified locally against a disposable
database (owner created once; a second run refused; password stored as Argon2id).

After bootstrap, sign in through the frontend and verify `/api/auth/me` shows
the intended company and `owner` role. Store the initial password in a password
manager and rotate it according to your onboarding policy. Then invite
employees from Team Management (owner/admin create a single-use expiring access
link and share it out of band; invitees register or sign in and accept).

Conversational AI answers require a reachable Ollama runtime
(`OLLAMA_BASE_URL`) with at least one installed chat model; the backend picks
the strongest practical installed model at runtime (`LLM_MODEL` /
`LLM_MODEL_PREFERENCES` / `LLM_MAX_PARAMETERS_B`) and reports availability at
`GET /api/ai/status`. No model is downloaded automatically. Optional SearXNG
web search is off unless `WEB_SEARCH_PROVIDER=searxng` and `SEARXNG_BASE_URL`
are set; `/web <query>` then uses it explicitly. See
`backend/docs/AGENT_PLATFORM.md` and `backend/.env.example`.

### Customer portal

The browser entry offers customer **Create Account / Login** and a link to the
existing company-staff sign-in. Customer accounts are separate from staff
memberships (`backend/docs/CUSTOMER_PLATFORM.md`). After signup or an
unverified login the UI moves to the email verification screen, where the
customer enters the six-digit code (with resend countdown and expired/invalid
feedback); a valid HttpOnly refresh cookie restores the session on reopen, and
explicit logout revokes it. Registration emails a six-digit verification code,
so SMTP must be configured first:

```bash
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=...
SMTP_PASSWORD=...
SMTP_FROM_EMAIL=support@example.com
SMTP_USE_TLS=true
```

Without SMTP, registration fails honestly with `503` and nothing else breaks.
Seed the five fictional demonstration companies (idempotent, never overwrites
the owner company/account) with:

```bash
cd backend
python seed_customer_demo.py
```

All seeded companies, prices and customers are fictional demonstration data.

To provision the ten fictional demo employees (two per demo company) and one
unique employee access code per company:

```bash
docker compose exec -T backend python seed_staff_demo.py --credentials-file /tmp/demo-staff-credentials.json
docker cp supportpilot-backend-1:/tmp/demo-staff-credentials.json deploy/demo-staff-credentials.json
docker compose exec -T backend rm /tmp/demo-staff-credentials.json
```

The seed is idempotent, preserves the existing ten employee identities and
memberships, preserves an already-rotated access code or password, and never
prints credentials. Local demo credential formats are an 8-digit numeric
company access code (unique per company), a 5-letter + 3-digit employee
password (unique per employee), and short mock employee email strings in the
form `firstname.<company-identifier>@gmail.com` (fictional demonstration
identities only; not real Gmail accounts, never verified or deliverable, and
no email is sent). The generated JSON file records company name/access code and
employee full name/email/password/role, is gitignored, and must stay local.
Keep it local and delete it after testing.

For an intentional one-time credential rotation, pass `--rotate` (the script
regenerates the simplified credentials, updates the existing hashes in place
without duplicating accounts, and rewrites the handoff file to match). Never
rotate on every application start:

```bash
docker compose exec -T backend python seed_staff_demo.py --rotate --credentials-file /tmp/demo-staff-credentials.json
docker cp supportpilot-backend-1:/tmp/demo-staff-credentials.json deploy/demo-staff-credentials.json
docker compose exec -T backend rm /tmp/demo-staff-credentials.json
```

Staff sign-in requires employee email, password and the employee's company
access code. The 8-digit demo code format does not change the production
owner-defined code policy (minimum 12 characters); owners rotate codes under
Company Settings and must share the new code securely.

#### Optional local email testing (Mailpit)

To capture verification emails without a real SMTP account:

```bash
docker compose --env-file deploy/.env --profile mail-testing up -d mailpit
# web UI: http://127.0.0.1:8025   SMTP: mailpit:1025 (127.0.0.1:1025 from the host)
```

Set `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_FROM_EMAIL=supportpilot@example.test`,
`SMTP_USE_TLS=false` in `deploy/.env`, restart the backend, register a customer and
read the code in the Mailpit web UI. Stop it with
`docker compose --env-file deploy/.env --profile mail-testing stop mailpit`.
Mailpit is a development tool only and is never part of the production stack.

## Manual deployment

Backend:

```bash
cd backend
pip install -r requirements.txt
export APP_ENV=production DATABASE_URL=postgresql+psycopg2://... JWT_SECRET=... ...
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

Increase `--workers` only when `RATE_LIMIT_STORAGE_URI` points at a shared
Redis/Valkey store; set `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true` in production
so a missing shared store prevents startup rather than silently using
per-process limits. Production with a configured shared store disables
in-memory fallback and fails closed with `503` if the store is unreachable.

Frontend:

```bash
cd frontend
npm ci
VITE_API_BASE_URL=https://api.example.com npm run build
# serve dist/ with nginx or any static host
```

`VITE_API_BASE_URL` is embedded at build time. It must be an absolute
`https://` URL for a separate backend, or omitted/empty when the SPA and API
share an origin through a proxy. Never put backend secrets in `VITE_*` values:
they are public in the bundle.

The production frontend Dockerfile builds with `node:22.22.3-alpine`, matching
CI and the Vite/Vitest/jsdom toolchain requirements. Node `22.22.2+` is required
for a manual/local install of the current frontend dependencies.

### Vercel frontend deployment

`frontend/vercel.json` is committed for a static Vercel deployment of the SPA.
It selects the Vite framework, runs `npm ci` and `npm run build`, publishes
`dist/`, rewrites client-side routes to `/index.html`, caches hashed assets
immutably and adds the same baseline security headers as the nginx image.

1. Create/import the Vercel project with **Root Directory** set to
   `frontend` (do not point it at the repository root; the backend is not a
   Vercel function).
2. Set the public build-time environment variable `VITE_API_BASE_URL` for
   Preview and Production to the absolute HTTPS backend origin, for example
   `https://api.example.com` (no trailing slash). Changing it requires a new
   deployment. Never add backend secrets, API keys, JWTs, SMTP credentials or
   database URLs to `VITE_*` variables; they are public in the browser bundle.
3. The backend must be publicly reachable over HTTPS and is an external
   dependency: Python/FastAPI with `APP_ENV=production`, managed PostgreSQL 16
   migrated with `alembic upgrade head`, a reachable Ollama runtime with an
   installed chat model (`OLLAMA_BASE_URL`), SMTP credentials for customer OTP
   registration, and optional n8n/Redis if those features are enabled.
4. Add the exact Vercel frontend origin(s) to backend `CORS_ORIGINS`, for
   example `https://support.example.com` and each preview origin that will be
   tested. Production rejects `*`. Vercel preview hostnames contain a unique
   deployment suffix; either add the exact preview origin for the test
   deployment or use a stable branch alias/custom domain. Keep the list updated
   when preview URLs change.
5. Because the Vercel frontend and API are on different sites, refresh cookies
   must be allowed cross-site: set `COOKIE_SECURE=true` and
   `COOKIE_SAME_SITE=None` on the backend (the backend validates that
   SameSite=None requires Secure). Same-origin Compose deployments keep the
   safer `Lax` default. The frontend sends credentials and the refresh endpoint
   requires an `Origin` header matching `CORS_ORIGINS`, so the public frontend
   origin must be exact (scheme + host + port).
6. Configure `TRUST_PROXY_HEADERS=true` and the real proxy CIDR in
   `TRUSTED_PROXY_IPS` when the backend sits behind its own TLS proxy/load
   balancer; never trust arbitrary forwarded headers.

Local preflight before deploying (operator-run, after Vercel CLI authentication):

```bash
cd frontend
vercel pull --yes --environment=preview
# ensure VITE_API_BASE_URL is set for the Preview environment
npm run build          # or: vercel build --yes
vercel deploy --prebuilt   # optional manual preview deployment
```

No Vercel deployment is performed automatically by this repository. Preview
testing is only meaningful once the external HTTPS backend, PostgreSQL,
Ollama and SMTP dependencies above are provisioned and configured with the
preview origin.

#### Vercel readiness status and constraints (verified locally 2026-12-25)

- **What is Vercel-ready:** the static React SPA build and
  `frontend/vercel.json` (Vite build, SPA rewrite, cache/security headers).
  `npm run build` succeeds locally, including the backend-backed customer
  greeting, profile/settings, theme and password-change UI.
- **What Vercel does not host:** the FastAPI backend, PostgreSQL 16, Ollama,
  SMTP delivery and optional n8n/Redis. These are external services that must
  be provisioned and reachable over the network from the backend. Vercel is
  not a backend function in this repository.
- **Local Ollama is not reachable from Vercel:** the verified local runtime
  uses Ollama on the developer machine (`http://127.0.0.1:11434`, or
  `http://host.docker.internal:11434` from the Compose backend container) with
  `llama3.2:3b`. A Vercel-hosted SPA cannot call that loopback/host address;
  the public backend must run where it can reach Ollama (or a separately
  provisioned inference endpoint configured through `OLLAMA_BASE_URL`). Do not
  expose Ollama directly to the public internet or put its URL in `VITE_*`.
- **Database:** the external PostgreSQL 16 database must be backed up and
  migrated with `alembic upgrade head` to head `c1d2e3f4a5b6` (which adds
  `customer_accounts.returning_customer` and `theme_preference` and backfills
  existing accounts) before the backend starts. `/health/ready` returns `503`
  until the recorded revision matches head.
- **SMTP:** customer registration and email verification need working SMTP
  credentials on the backend; without them registration returns an honest
  `503`. The Vercel build must never contain SMTP or backend secrets.
- **Cross-site auth:** set `VITE_API_BASE_URL` to the public HTTPS backend
  origin, add the exact Vercel preview/production origins to `CORS_ORIGINS`,
  and set `COOKIE_SECURE=true` + `COOKIE_SAME_SITE=None` so refresh cookies
  work cross-site. Preview hostnames change per deployment unless a stable
  alias or custom domain is used.
- **Verification boundary:** local verification covers the Compose stack with
  local Ollama, a real local PostgreSQL migration and API/service checks. No
  Vercel preview or production deployment, no push and no remote browser
  testing were performed; live Vercel preview testing still requires operator
  authorization and the external services above.

## HTTPS and reverse proxy

- Terminate TLS at Caddy/nginx/Traefik (operator choice).
- Set `APP_ENV=production`, `COOKIE_SECURE=true` (required) and
  `CORS_ORIGINS=https://support.example.com`.
- Only enable `TRUST_PROXY_HEADERS=true` when the proxy overwrites
  `X-Forwarded-For`, and set `TRUSTED_PROXY_IPS` to the proxy's IP/CIDR
  (e.g. `172.16.0.0/12` for a private Docker network). Forwarded headers from
  any other peer are ignored.
- Do not publish PostgreSQL, Redis, n8n or Ollama ports.

Minimal proxy requirements: forward `Host`, `X-Forwarded-For` (overwritten),
`X-Forwarded-Proto`; keep request bodies up to 12 MiB for knowledge uploads.

## CORS

`CORS_ORIGINS` is a comma-separated allow-list (no wildcard with credentials).
Same-origin deployments still need the public origin listed for browser
preflights when the proxy changes origins; include every real frontend origin.
For cross-site frontend/backend hosts (including Vercel) also set
`COOKIE_SECURE=true` and `COOKIE_SAME_SITE=None` so the HttpOnly refresh cookie
is accepted by the browser; the allow-list must still contain the exact
frontend origin because refresh requests require a matching `Origin`.

## Health checks

| Endpoint | Meaning |
|---|---|
| `/health` | Legacy: app + database status |
| `/health/live` | Liveness: process is up |
| `/health/ready` | Readiness: database reachable (503 when not) |

Use `/health/live` for container liveness and `/health/ready` for load-balancer
readiness.

## Logging

Set `LOG_FORMAT=json` and `LOG_LEVEL=INFO` in production. Logs include request
ids and redact tokens/passwords/JWTs. Ship stdout to your log collector.

## Browser data on logout

Conversations and messages are stored server-side, scoped to the signed-in
user and active company. Signing out (or session expiry/failed refresh) still
clears any legacy SupportPilot conversation key from browser `localStorage`;
unrelated application keys are untouched. That browser cleanup neither creates
nor deletes server-side conversation records, which are managed from Support
Workspace and Profile & Memory.

## Backups

See `backend/docs/BACKUP_AND_RECOVERY.md`. Back up PostgreSQL and
`/data/knowledge` together, plus deployment secrets and n8n data/key.

## Rollback

1. Keep the previous image tags (compose rebuilds from source: rebuild from the
   previous commit).
2. Take a database backup **before** deploying a schema change.
3. Code rollback: redeploy the previous commit.
4. Schema rollback: prefer restoring the pre-deploy backup; `alembic downgrade`
   only for the latest additive migration (see migration docs).

## Local release rehearsal evidence (2026-12-16)

A production-like isolated Compose project was built and exercised against
fresh disposable `postgres:16-alpine`, `redis:7-alpine` and local volumes, then
removed without touching user data or the existing local n8n container:

- `docker compose --env-file deploy/.env --profile shared-rate-limit config
  --quiet` passed; backend/frontend images built with Node `22.22.3-alpine`.
- `up -d --wait` completed healthy; `migrate` exited `0` applying baseline
  `db205ce4fdf1`; `/health/live` and `/health/ready` were `200` directly and
  through nginx `/api`, and the SPA returned `200` with security headers.
- Unauthenticated `/api/auth/me` returned `401`; disposable owner login
  returned `200` with `__Host-refresh_token` (`HttpOnly`, `Secure`, `Path=/`,
  `SameSite=Lax`), `/api/auth/me` returned the owner/company, and a
  knowledge-base create/list workflow passed through the frontend proxy.
- Refresh rotated the token; logout cleared the cookie and invalidated old and
  new access tokens (`401`).
- Unreachable n8n returned generic `502`; Redis shared keys were present, a
  Redis outage returned generic `503` for auth, and login recovered after
  Redis restart. Compose logs contained no tested secrets/Redis URI.
- SQLite online backup/restore and PostgreSQL `pg_dump`/`pg_restore` into a
  scratch database were rehearsed on disposable databases; a disposable
  knowledge-file tar archive/restore matched SHA-256.

See [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md) for the complete checklist,
troubleshooting table and remaining operator/authorization items.

## Known limitations

- No automatic deployment, TLS provisioning or backup scheduling is included;
  those remain operator actions.
- The compose stack is production-like for local use; a real deployment needs
  a TLS proxy, off-host backups and a pinned image registry strategy.
- n8n and Ollama are external service boundaries (not Compose services in this
  repository); attach them to the Compose network with the expected hostnames
  or configure real reachable URLs.
- Local final-phase verification covers disposable PostgreSQL 16, Redis 7,
  loopback signed webhooks, a disposable n8n container and local Ollama
  `/api/tags` connectivity. External production services, real webhook
  destinations, live Ollama embedding generation and remote GitHub Actions
  execution must be verified by the operator after authorization.
- Vercel static hosting requires the external public HTTPS backend,
  PostgreSQL, Ollama and SMTP dependencies above. No Vercel preview or
  production deployment was performed during the final audit; `frontend/vercel.json`
  and the required variable/origin settings are prepared for that step.
- Customer support and discovery are bounded and honest under AI failure:
  broad catalogue overviews are answered deterministically from persisted rows
  (bounded at 7,200 characters), model streams require Ollama's terminal `done`
  signal, incomplete streams produce `llm_incomplete` without persisting an
  assistant turn, and discovery falls back to persisted catalogue matches with
  `model: "rules"` when the model is unavailable. Cold CPU model loading can
  still be slow; the backend keeps a 70s model bound and the browser allows
  80s for ordinary/discovery requests and 85s total / 75s idle for streaming.
