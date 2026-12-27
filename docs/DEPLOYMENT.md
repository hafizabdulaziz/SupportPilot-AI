# Deployment Guide

Three supported topologies:

**(A) Docker Compose (same origin, recommended for local/self-hosting)**
`browser -> nginx frontend :8080 -> /api proxy -> FastAPI :8000 -> PostgreSQL`

**(B) Public serverless deployment (verified: Vercel frontend + Vercel backend + Neon + Gemini + SMTP)**
`browser -> Vercel SPA + same-origin /api proxy -> Vercel FastAPI function -> Neon PostgreSQL`
The frontend proxies `/api`, `/health` and `/health/*` to the backend so the
browser sees a single HTTPS origin; the HttpOnly refresh cookie therefore stays
first-party (`COOKIE_SAME_SITE=Lax`). See
[Public production deployment (Vercel + Neon + Gemini)](#public-production-deployment-vercel--neon--gemini).

**(C) Separately deployed frontend and backend**
`browser -> static frontend (VITE_API_BASE_URL=https://api.example.com) -> FastAPI`
with `CORS_ORIGINS` containing the exact frontend origin(s) and, for
cross-site hosts, `COOKIE_SECURE=true` + `COOKIE_SAME_SITE=None`.

In all cases terminate TLS at the public edge. For the consolidated release
checklist, operator handover, troubleshooting, security responsibilities and
rollback runbook, see [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md).

## Public production deployment (Vercel + Neon + Gemini)

This deployment was built and verified on 2026-12-26 using free-tier services
only; no paid infrastructure or billing was activated. The final release
update on 2026-12-27 renamed the frontend Vercel project to
`supportpilot-ai`, assigned the shorter production URL
`https://supportpilotapp.vercel.app`, deployed the latest application and
updated the backend database revision to Alembic head `b3c4d5e6f7a8`.
The preferred `supportpilot.vercel.app` and `supportpilot-app.vercel.app`
subdomains were already occupied by unrelated applications;
`supportpilot-ai.vercel.app` was also unusable because Vercel redirected it to
its own login/SSO host, so that alias was removed and is not claimed. The
former `supportpilot-ai-frontend.vercel.app` address is retained as an alias.

| Component | Public endpoint / configuration |
|---|---|
| Frontend | `https://supportpilotapp.vercel.app` (Vercel project `hafizabdulazizs-projects/supportpilot-ai`, Root Directory `frontend`) |
| Backend | `https://supportpilot-ai-backend.vercel.app` (Vercel project `hafizabdulazizs-projects/supportpilot-ai-backend`, Root Directory `backend`) |
| Database | Neon PostgreSQL (pooled connection string), Alembic head `b3c4d5e6f7a8`, seeded demo catalogue/owners |
| Public AI | Google Gemini through `LLM_PROVIDER=gemini` and backend-only `GEMINI_API_KEY` |
| Email | Configured SMTP provider for real OTP delivery |

### Frontend

- Build command `npm ci && npm run build` (Vite), output `dist/`.
- No `VITE_API_BASE_URL` is set. `frontend/vercel.json` rewrites
  `/api/(.*)` to `https://supportpilot-ai-backend.vercel.app/api/$1`,
  `/health` and `/health/(.*)` to the backend, and all other paths to
  `/index.html` for SPA routing. Cookies are first-party; the Playwright
  profile reload check passes through this proxy.
- Baseline security headers and immutable hashed-asset caching are configured
  in `frontend/vercel.json`.
- Because of the same-origin proxy, `COOKIE_SAME_SITE=Lax` is kept (no
  cross-site cookie relaxation) and backend `CORS_ORIGINS` contains the exact
  production origin `https://supportpilotapp.vercel.app` (plus the retained
  legacy frontend alias while it remains active).
- `vercel deploy --prod --yes --cwd frontend` is the deployment command once
  authenticated with `vercel login`. Preview deployments have different
  origins and need their own `CORS_ORIGINS` entry if tested cross-origin.

### Backend

- Vercel detects FastAPI natively from `backend/app/main.py` exposing `app`
  (`.python-version` pins Python 3.12; `requirements.txt` installs
  dependencies). `backend/vercel.json` sets a 60-second function duration and
  excludes tests/docs/scripts/seed/db files. No rewrite is configured because
  Vercel serves the original request path directly to FastAPI.
- `backend/app/database.py` and `backend/migrations/env.py` normalize generic
  `postgres://`/`postgresql://` URLs to `postgresql+psycopg2://` because
  SQLAlchemy 2.1 otherwise selects psycopg v3 while the project ships
  `psycopg2-binary`. Non-SQLite engines use `pool_pre_ping=True` and
  `pool_recycle=300` for managed/serverless PostgreSQL.
- Production environment variables are backend-only (never `VITE_*`, never
  committed, never printed): `APP_ENV=production`, `SCHEMA_AUTO_CREATE=false`,
  `LOG_FORMAT=json`, `DATABASE_URL` (Neon pooled URL), fresh generated
  `JWT_SECRET`/`API_KEY`/`INTEGRATION_ENCRYPTION_KEY`/`N8N_WEBHOOK_SECRET`,
  `COOKIE_SECURE=true`, `COOKIE_SAME_SITE=Lax`,
  `CORS_ORIGINS=https://supportpilotapp.vercel.app`, auth rate-limit
  settings, `LLM_PROVIDER=gemini`, `GEMINI_API_KEY`,
  `GEMINI_MODEL=gemini-3.5-flash-lite`, `EMBEDDING_PROVIDER=hashing`,
  SMTP settings, `TRUST_PROXY_HEADERS=true` with the Vercel/private proxy CIDR
  list, `RATE_LIMIT_REQUIRE_SHARED_STORAGE=false`,
  `RATE_LIMIT_IN_MEMORY_FALLBACK=true`, and intentionally disabled
  `N8N_WEBHOOK_URL`/`OLLAMA_BASE_URL` placeholders (`*.invalid`).
- Deploy with `vercel deploy --prod --yes --cwd backend`; verify
  `GET https://supportpilot-ai-backend.vercel.app/health/ready` returns
  `{"status":"ready","database_status":"connected"}`.
- The Neon database was migrated with `alembic upgrade head` (not
  `create_all`) and seeded with the five demo companies, their persisted
  owners, and ten demo customers using `seed_demo_data`/`seed_customer_demo.py`
  semantics. Take a pre-migration backup before any future migration.

### Public AI provider (Gemini)

- `LLM_PROVIDER=gemini` selects `GeminiChatProvider`. `GEMINI_API_KEY` is
  read only on the backend, is never logged or returned, and never appears in
  the frontend bundle. `GEMINI_MODEL` defaults to `gemini-3.5-flash-lite` with
  fallback preferences; non-chat models are rejected and errors map to safe
  generic messages.
- Streaming uses Gemini's streaming endpoint and only treats a stream as
  complete when a terminal finish reason is present; partial streams produce a
  safe `llm_incomplete` event and are not persisted as completed assistant
  turns.
- Local Docker Compose keeps using the real local Ollama provider
  (`llama3.2:3b`) by default; local `deploy/.env` normally has no
  `LLM_PROVIDER`/`GEMINI_API_KEY`. The public Vercel backend has no dependency
  on a laptop, Ollama, localhost, `127.0.0.1` or `host.docker.internal`.
- `/api/ai/status` (staff-authenticated) reports the active provider/model or
  a safe error code. Customer support metadata in the stream `done` event
  reports the model that answered.

### Production limitations and operator notes

- **Rate limiting:** no shared Redis/Valkey store is provisioned on the free
  plan; Vercel uses per-instance in-memory fixed-window limits. This is weaker
  than a global store for multi-instance abuse protection; configure
  `RATE_LIMIT_STORAGE_URI` and `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true` on a
  host with a shared store if stronger guarantees are needed.
- **Staff knowledge storage:** Vercel's `/tmp/knowledge_storage` is ephemeral
  per instance. Customer portal public AI uses the database catalogue/owner
  rows and does not depend on staff knowledge files. Production staff
  knowledge uploads would require durable object storage; the Vercel/serverless
  request body limit (~4.5 MiB) is also below the 10 MiB knowledge upload
  limit. Customer avatars are capped at 1 MiB and are stored in PostgreSQL.
- **Avatar storage:** no paid object-storage bucket was provisioned. Avatars
  are stored as binary columns on `customer_accounts`
  (`avatar_data`, `avatar_content_type`, `avatar_updated_at`) in external
  PostgreSQL, so they persist across redeploys/restarts. `AvatarStorage` is a
  swappable interface if object storage is added later.
- **SMTP:** the production backend uses the operator-provided SMTP credentials;
  without them registration honestly returns `503`. Asynchronous bounces are
  not delivery guarantees.
- **No push/deploy webhook:** deployment was performed explicitly with the
  Vercel CLI; no GitHub push or automatic Vercel Git deployment was configured.

### Verified public evidence (2026-12-26)

The following were exercised on 2026-12-26 against the original
`https://supportpilot-ai-frontend.vercel.app` address (now retained as an alias
of `https://supportpilotapp.vercel.app`) with the public Vercel backend and Neon
database through real browser/service checks (`public-verify.mjs`, log stored
outside the repo; final summary `61/61 checks passed; failed=no`):

- `/health/live`, `/health` and `/health/ready` return healthy/ready with
  `database_status: connected`; `/api/customer/*` unauthenticated requests are
  rejected with `401`.
- A brand-new customer registered through the public UI, received a real SMTP
  OTP email (retrieved from the operator's mailbox via IMAP), verified the
  email, and signed in with a persistent session; a full page reload restored
  the session through the same-origin proxy refresh cookie.
- Profile/settings showed read-only email, `Email verified`, `Status: active`,
  `Identity: Customer account` and account creation date; initials fallback,
  avatar upload, external-DB persistence, replacement, removal, theme
  persistence and restoration after reload all passed.
- New account My Companies started empty; browsing Brandora Group and holding
  general support created no relationship. Brandora detail showed persisted
  owner `Daniyal Farooq` (`Founder & Managing Partner`), `Logo Design`,
  `Logo Essentials` and `$179`; no verification code was displayed.
- Public Gemini answers (stream `done` event reported
  `model=gemini-3.5-flash-lite intent=general`): owner question -> `The owner
  and founder of Brandora Group is Daniyal Farooq (Founder & Managing
  Partner).`; pricing -> `The Logo Essentials package costs USD 179.00.` with
  no verification warnings or repeated code prompts. (An earlier run also
  observed a transient provider-unavailable event for one back-to-back call;
  the retried public verification run passed all 61 checks.)
- Purchase-specific support without verification returned
  `payment_verification_required` with `verified=false` and no code exposed; a
  wrong customer code returned the generic `404` and created no relationship.
- Authenticated public customer Dashboard, Discover, My Companies, Profile,
  Support, company detail and support drawer had no horizontal overflow at
  360px and 390px; public login/register/staff-login screens passed at 360,
  390 and 1280px. Local full audit covers 320/360/375/390/414/430/768/1280/1440
  with 295/295 checks and no overflow issues.

### Final release verification (2026-12-27)

Re-verified directly against `https://supportpilotapp.vercel.app` after the
final frontend/backend production deployments:

- `/`, `/login`, `/staff/login` and `/customer` return `200` SPA HTML; `/health`,
  `/health/live` and `/health/ready` return `200` through the same-origin
  proxy (`ready` with `database_status: connected`), and the direct backend
  `/health/ready` also returns `200 ready`.
- A final browser/API verification passed **51/51 checks**: customer
  registration, real SMTP OTP delivery/verification, login and refresh after a
  full reload; Brandora company support answered by Gemini
  (`gemini-3.5-flash-lite`) from persisted catalogue data; chat history, New
  Chat, conversation switching and persisted user/assistant turns; fixed-price
  order draft (`17900` cents from the backend catalogue) and confirmation to
  `pending_payment`/`manual_payment_pending`; staff browser login and order
  visibility; staff internal notes, `in_progress` and `completed` processing
  with readable history and manual/offline payment status; customer order
  visibility with private notes omitted; cross-company read/list/mutate denial
  (`404`); read-only analyst restrictions (`403` on status, notes and
  quotation); and customer cancellation of a quotation request.
- A separate API quotation-flow verification passed **14/14 checks**:
  registration/OTP/verification, quote request creation and confirmation to
  `quotation_requested`, Motionova owner sending a manual quotation
  (`quotation_sent`, amount `125000` cents), customer visibility of the
  quotation without internal notes, acceptance to `pending_payment`/
  `manual_payment_pending`, and cleanup cancellation to `cancelled`.
- CORS preflight for the production origin returns `200`, unauthenticated
  `/api/customer/companies` and `/api/auth/me` return `401`, and the TLS
  certificate serves `*.vercel.app` (Google Trust Services, valid through
  2027-01-29).

Local regression evidence (2026-12-27): backend full default suite
`462 passed, 11 skipped, 1 warning` in `1275.03s (21:15)` (the only warning is
anyio's `PytestRemovedIn10Warning`; the 11 skipped tests are the opt-in
live/external integration suites); frontend `npm run test:all` (`97` service
tests + `74` component tests across `17` files) and `npm run build` passed.
Earlier local browser E2E regression `68/68` checks and responsive audit
`295/295` checks also passed.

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

Conversational AI answers require a reachable chat provider selected by
`LLM_PROVIDER` (default `ollama`). For Ollama (`LLM_PROVIDER=ollama`), set
`OLLAMA_BASE_URL` with at least one installed chat model; the backend picks
the strongest practical installed model at runtime (`LLM_MODEL` /
`LLM_MODEL_PREFERENCES` / `LLM_MAX_PARAMETERS_B`) and reports availability at
`GET /api/ai/status`. No model is downloaded automatically. For a public
deployment without a local runtime, set `LLM_PROVIDER=gemini`,
`GEMINI_API_KEY` (backend-only), and optionally `GEMINI_MODEL` /
`GEMINI_MODEL_PREFERENCES`; see
[Public production deployment (Vercel + Neon + Gemini)](#public-production-deployment-vercel--neon--gemini).
Local Compose remains on real Ollama. Optional SearXNG web search is off unless
`WEB_SEARCH_PROVIDER=searxng` and `SEARXNG_BASE_URL` are set; `/web <query>`
then uses it explicitly. See `backend/docs/AGENT_PLATFORM.md` and
`backend/.env.example`.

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

### Vercel deployment notes

The committed `frontend/vercel.json` and `backend/vercel.json` are the exact
configuration used for the verified public deployment described in
[Public production deployment (Vercel + Neon + Gemini)](#public-production-deployment-vercel--neon--gemini).
Key points:

- **Frontend** Root Directory is `frontend` (project `supportpilot-ai`,
  production URL `https://supportpilotapp.vercel.app`). It builds with Vite and
  proxies `/api`, `/health` and `/health/*` to
  `https://supportpilot-ai-backend.vercel.app` via `rewrites`;
  `VITE_API_BASE_URL` is omitted so the SPA uses the same-origin proxy. Never
  put backend secrets in `VITE_*` values (they are public).
- **Backend** Root Directory is `backend`; Vercel detects the FastAPI app in
  `app/main.py` and runs it as a serverless function (maxDuration 60s). It
  normalizes generic PostgreSQL URLs to `psycopg2` and uses pool pre-ping for
  Neon. Production env vars (database URL, JWT/API/integration keys, SMTP,
  Gemini key) are configured in the Vercel project, never in the repo.
- **Database** must be migrated to Alembic head `b3c4d5e6f7a8`; `/health/ready`
  returns `503` until the revision matches. Recent head migrations include
  multi-conversation persistent chat (`a2b3c4d5e6f7`) and contact metadata /
  quote-aware package pricing (`b3c4d5e6f7a8`), following company owners,
  company-scoped support conversations, customer avatars and the idempotent
  demo-owner backfill.
- **Same-origin vs cross-site:** the verified setup uses the frontend proxy so
  cookies are first-party with `COOKIE_SECURE=true`,
  `COOKIE_SAME_SITE=Lax` and exact `CORS_ORIGINS`. If you instead set
  `VITE_API_BASE_URL` to a different backend host and call it cross-site, set
  `COOKIE_SAME_SITE=None` and add the exact frontend origin to `CORS_ORIGINS`
  (preview hostnames are unique per deployment).
- **Deploy commands** (operator-run after `vercel login`):
  `vercel deploy --prod --yes --cwd backend` and
  `vercel deploy --prod --yes --cwd frontend`. No automatic Git deployment or
  push is configured.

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
The verified Vercel deployment proxies `/api` through the frontend origin, so
cookies stay first-party (`COOKIE_SECURE=true`, `COOKIE_SAME_SITE=Lax`) and the
exact frontend origin is still listed in `CORS_ORIGINS` for origin checks.
For genuinely cross-site frontend/backend hosts (for example `VITE_API_BASE_URL`
pointing to a separate API origin) also set `COOKIE_SAME_SITE=None` so the
HttpOnly refresh cookie is accepted by the browser; the allow-list must still
contain the exact frontend origin because refresh requests require a matching
`Origin`.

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
  those remain operator actions. Deployments are explicit CLI commands.
- The compose stack is production-like for local use; a real self-hosted
  deployment needs a TLS proxy, off-host backups and a pinned image registry
  strategy.
- n8n and Ollama are external service boundaries (not Compose services in this
  repository); attach them to the Compose network with the expected hostnames
  or configure real reachable URLs. The public Vercel backend intentionally
  points `N8N_WEBHOOK_URL`/`OLLAMA_BASE_URL` at `*.invalid` placeholders and
  uses Gemini instead.
- The public Vercel deployment has no shared Redis/Valkey rate-limit store
  (per-instance in-memory limits), no durable object storage for staff
  knowledge files (`/tmp/knowledge_storage` is ephemeral; serverless body
  limit ~4.5 MiB), and no paid avatar bucket (avatar bytes are persisted in
  Neon PostgreSQL). Customer support/discovery do not depend on staff
  knowledge files.
- Local verification covers the Compose stack with local Ollama, disposable
  PostgreSQL 16/Redis 7 and browser E2E; public verification covers the
  Vercel/Neon/Gemini/SMTP path through the same-origin frontend proxy.
  GitHub push, automatic Vercel Git deployment, live n8n workflow execution and
  real webhook destinations remain operator/manual steps.
- Customer support and discovery are bounded and honest under AI failure:
  broad catalogue overviews are answered deterministically from persisted rows
  (bounded at 7,200 characters), model streams require the provider's terminal
  completion signal (Ollama `done` / Gemini finish reason), incomplete streams
  produce `llm_incomplete` without persisting an assistant turn, and discovery
  falls back to persisted catalogue matches with `model: "rules"` when the
  model is unavailable. Local cold CPU model loading can still be slow; the
  backend keeps a 70s model bound and the browser allows 80s for
  ordinary/discovery requests and 85s total / 75s idle for streaming.
