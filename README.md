# SupportPilot

**AI Support Operations Platform** - a multi-company support product with a
separate customer portal and a company staff workspace.

SupportPilot combines a FastAPI backend, a React/TypeScript frontend, a
tenant-scoped AI agent and knowledge/RAG platform, workflow automation and
integrations, and a production-like Docker Compose deployment. Customers sign
up, verify their email, discover demonstration companies, compare services and
prices, get AI recommendations and open company-specific support. Company staff
keep their own independent workspace login and role-based administration.

> **Demonstration data:** the five companies in the customer portal, their
> services, package prices, customers, purchases and support scenarios are
> fictional demonstration data. Prices are not verified market quotations.
> The existing owner company is separate from these demo records.

**Project status:** engineering complete for the current scope; backend,
frontend, production build and local Docker runtime are verified, with real
local Ollama benchmarks recorded in the release checklist. A Vercel SPA
configuration is prepared but no Vercel preview or production deployment has
been performed. **Human visual sign-off, real external dependencies and
release approval are still pending** - the product is not declared finalized.

Repository: <https://github.com/hafizabdulaziz/SupportPilot-AI>

## Product overview

SupportPilot has two independent identity systems in one application:

| Audience | Identity | Experience |
|---|---|---|
| Customers | `customer_accounts` | Company discovery, services/pricing, AI assistant, purchase history, company-specific support |
| Company staff | `users` + `company_memberships` | The existing workspace: agents, knowledge, workflows, integrations, approvals, analytics, team administration |

A customer is never given a company staff membership, and a staff token can
never act as a customer (or vice versa).

## Key features

- Real server-side AI through local Ollama: no mock responses, cloud fallback
  or fabricated answers. The browser never contacts the model provider.
- Five-agent support architecture with an AgentRegistry, ToolRegistry,
  orchestration, per-company configuration and bounded execution.
- Server-persisted conversation memory, explicit user memory and a complete
  Profile & Memory section.
- Multi-company membership, invitations, roles (`owner`, `admin`, `agent`,
  `analyst`) and tenant isolation enforced by the backend.
- Knowledge base with ingestion, chunking, retrieval, citations, untrusted
  document handling and local or Ollama embeddings.
- Workflow automation, approvals, encrypted integration credentials, signed
  inbound/outbound webhooks and audit activity.
- Customer portal with SMTP-verified signup, five demo companies, grounded AI
  discovery and company-specific support protected by backend-verified
  customer codes.
- Honest operations UI: every metric comes from real data; failures are shown
  as failures instead of zeros or endless loading.

## Customer-facing portal

After authentication the customer can:

- Browse the five demonstration companies with rich company profiles
  (about, mission, vision, contact details, location and testimonials).
- Explore detailed services and demo packages with features, deliverables,
  requirements, terms, durations and fictional prices, plus policies and FAQs.
- Ask the AI assistant which company fits a requirement; the assistant accepts
  bounded conversation history and shows cancellation/timeout states.
- Start a company support conversation through a streamed NDJSON endpoint with
  progress, cancellation, clear timeout/error states and a grounded answer.
- Prepare order or quotation drafts from a service/package using the company's
  requirement questions. Drafts require explicit confirmation before anything
  is submitted; prices are always resolved server-side from the catalogue.
- Track orders and quotation requests in the customer portal, accept a manual
  quotation, cancel an order before completion and see the status history.
- Open a company's support assistant and (for purchase-specific help) submit
  the company-specific customer code.
- See their own company relationships, customer codes and purchase history.

Order and quotation payment is manual/offline only - no online payment gateway
or fake checkout exists. Quotes and prices are fictional demonstration data.

No anonymous access is permitted: the entry screen offers **Create Account**
and **Login**, plus a link to the separate company staff sign-in.

## Five demo companies

| Company | Established | Business category |
|---|---|---|
| Webora Digital | 2018 | Web development and digital marketing |
| Motionova Studios | 2019 | Creative design and animation |
| Brandora Group | 2020 | Branding, business growth and recruitment |
| Nexora Technologies | 2021 | Software development and automation |
| Elevanta Consulting | 2022 | Business consulting and operations |

Each company has its own rich service catalogue, demo packages with fictional
prices, profile text (about/mission/vision/contact/website/location), policies,
FAQs, testimonials, requirement questions and exactly two fictional demo
customers (ten in total). The seed is idempotent and never overwrites the
existing owner company or account. Demo customer records are inactive data
records, not sign-in accounts.

## Customer authentication and email OTP

- **Registration:** full name, email and password. An inactive account is
  created and a six-digit verification code is emailed.
- **Verification:** the code is required before the account becomes active or
  a session is issued.
- **Login:** email and password only; OTP is not required on every login.
- **Portal state and settings are backend-backed:** `customer_accounts`
  persists the returning-customer greeting flag (`Welcome, {name}` on the
  first verified session, `Welcome back, {name}` after a later successful
  sign-in) and the portal theme preference. `PATCH /api/customer/auth/me`
  updates only the signed-in customer's display name and `dark`/`light` theme
  (email stays read-only). `POST /api/customer/auth/change-password` verifies
  the current password, re-hashes the new one and revokes other customer
  sessions while keeping the current session valid. See
  [backend/docs/CUSTOMER_PLATFORM.md](backend/docs/CUSTOMER_PLATFORM.md).
- Codes are generated with a CSPRNG, stored only as Argon2id hashes, expire
  (default 15 minutes), are single-use, attempt-limited, resend-rate-limited
  and never appear in API responses or logs.
- Access tokens are held in memory; the refresh token is an HttpOnly cookie
  with rotation and reuse detection.
- If SMTP is not configured, registration fails honestly with `503` and no
  partial account is left behind.

## Company discovery and AI recommendations

The backend loads only the public demonstration catalogue, ranks companies
against the request with a deterministic matcher, and gives the bounded
matched catalogue text plus recent conversation history to the local LLM for
phrasing. The model has no database access; recommendations and prices are
traceable to persisted rows, and the assistant is instructed never to invent
companies, services or prices. If the local model is unavailable or times out,
the endpoint still returns the persisted catalogue matches with a transparent
`model: "rules"` answer instead of failing or inventing wording. Responses
report model and latency metadata, and the client has bounded request timeouts
and a cancel action.

## Company-specific support and customer verification

Every customer/company relationship has a company-specific customer code
(for example `WEB-1042`). A code is an identifier, **not** a password:

- The backend verifies the code against the authenticated customer, the
  company and the relationship - never the LLM.
- A code from one company cannot retrieve another company's records.
- Another customer's code and a nonexistent code get the same generic error.
- Purchase context reaches the model only after verification; without it the
  model is told the customer is unverified and receives no purchase data.
- Each company has an independent support conversation.
- General questions use a compact retrieval-grounded prompt with bounded
  history, output tokens and timeout. Order and quotation intents are detected
  deterministically by the backend and never delegated to the LLM.
- Broad catalogue questions ("list all services, packages, prices, policies
  and timelines", including Roman Urdu equivalents) are answered
  deterministically from the persisted rows with `model: "rules"`, so prices,
  policies and timelines are not silently cut off by the small model output
  budget. The response is bounded at 7,200 characters and shows an explicit
  shortening notice if a future catalogue exceeds that bound. Specific
  questions still use retrieval plus the local model.
- `POST /api/customer/companies/{id}/support/stream` returns NDJSON events
  (`meta`, `delta`, `done`/`error`). The provider stream is complete only when
  Ollama sends `done: true`; a premature close is reported as `llm_incomplete`
  and partial text is shown as interrupted, never persisted as a completed
  assistant turn. The portal shows elapsed time and a cancel control; total
  and idle client deadlines (85s/75s) leave headroom after the backend's 70s
  model bound and prevent indefinite waiting.

## Orders and quotations

Customers can prepare an order or quotation request from the customer portal
or by explicitly asking a company's support assistant. The workflow is
backend-enforced:

- A request starts as a `draft` and is shown to the customer with its price or
  "quote-based" status. Nothing is submitted or charged until the customer
  explicitly confirms it (through the portal button or an explicit chat
  confirmation).
- Prices are resolved server-side from the company-scoped `company_services` /
  `company_packages` rows. Client-supplied prices are ignored. Fixed-price
  confirmed orders move to `pending_payment` with manual/offline payment
  status; quote-based requests move to `quotation_requested`.
- Company staff (owner/admin/agent) prepare and send a manual quotation
  (`quotation_sent`) with an amount, reference and notes. The customer accepts
  or declines/cancels it; acceptance moves the order to `pending_payment`.
- Staff move paid/arranged orders to `in_progress` and then `completed`.
  Cancellation is available before completion; every transition is recorded in
  the order event history.
- Order records, items and events are tenant-scoped. A customer can only see
  their own orders; staff routes derive the company from the verified access
  token. Roles: all company roles can read orders, owner/admin/agent can manage
  them.
- No payment gateway exists. Payment statuses stay honest (`not_applicable`,
  `manual_payment_pending`, `manual_or_offline`); no API or UI claims a card
  charge, receipt or online payment.

## Staff workspace and AI agent platform

Company owners and employees use the original workspace: support chat with
the five specialized agents, knowledge base, workflows, integrations, orders
and quotations, approvals, webhooks, dashboard, analytics, activity logs, team
management, Profile & Memory and company settings. Staff authentication,
refresh-token rotation and company-scoped permissions are unchanged.

## Technology stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy, Alembic, Pydantic, slowapi,
  Argon2id, python-jose, psycopg2, requests.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Vitest, React Testing
  Library, node:test for service tests.
- **Data:** PostgreSQL 16 in Docker; SQLite for default tests/development.
- **AI:** local Ollama (chat generation, optional embeddings); optional
  self-hosted SearXNG web search.
- **Infrastructure:** Docker Compose, nginx, optional Redis/Valkey shared rate
  limiting, optional Mailpit email catcher for development.

## System architecture

```
Browser (React SPA)
  -> TLS reverse proxy (operator-managed)
  -> nginx frontend (serves SPA, proxies /api same-origin) or static host
  -> FastAPI backend (single tenant/identity authority)
       -> PostgreSQL 16 (production) / SQLite (dev, tests)
          schema managed by Alembic
       -> /data/knowledge (uploaded document volume)
       -> Redis/Valkey (optional shared rate-limit store)
       -> n8n webhook (backend-only URL + header secret)
       -> Ollama (server-side chat and optional embeddings)
       -> SearXNG (optional self-hosted web search)
```

Trust boundaries:

- FastAPI is the authentication, authorization and tenant authority. Company
  context comes from the verified token session and active membership, never
  from client-supplied ids.
- The browser never receives n8n/Ollama URLs, database URLs, JWT secrets, API
  keys or integration encryption keys.
- Access tokens live in memory; refresh tokens are HttpOnly cookies
  (`__Host-` + `Secure` in production), rotated on refresh and revoked on
  logout.
- n8n and Ollama are external service boundaries, not Compose services.
- The default backend runs one uvicorn worker. Multiple workers require a
  shared rate-limit store and `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true`.

## Project directory structure

| Path | Purpose |
|---|---|
| `backend/` | FastAPI app, customer platform, agents, migrations, tests, scripts |
| `backend/app/customer_routes.py` | Customer auth, directory, discovery, orders and streamed support APIs |
| `backend/app/order_routes.py` | Staff order and quotation management APIs |
| `backend/app/customers/` | Customer accounts, sessions, catalogue, relationships, orders, support |
| `backend/app/discovery/` | Deterministic company matching and LLM phrasing |
| `backend/app/mail/` | SMTP email delivery abstraction |
| `backend/app/demo_seed.py` | Five-company / ten-customer fictional demo seed |
| `backend/migrations/` | Alembic environment and revision chain |
| `frontend/` | React SPA (customer portal + staff workspace), tests, nginx |
| `frontend/src/customer/` | Customer entry, session and portal UI |
| `deploy/` | Compose environment examples (never commit real `.env`) |
| `docs/` | Deployment guide and consolidated release checklist |
| `backend/docs/` | Security, platform, migration, customer and readiness references |
| `docker-compose.yml` | Production-like local stack |

## Prerequisites

- Python 3.12 (CI/Docker; also verified locally on 3.13).
- Node.js **22.22.2+** and npm (Docker/CI pin `22.22.3`).
- Docker Engine with Compose v2 for the stack and disposable test runners.
- Optional: PostgreSQL 16, Redis/Valkey, n8n, Ollama and SearXNG.
- No paid services or hosted AI APIs are required.

## Local installation and setup

### Backend

```bash
cd backend
python -m venv .venv
# Activate the venv for your shell, then:
pip install -r requirements.txt
cp .env.example .env       # local secrets only; never commit .env
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm ci
cp .env.example .env       # VITE_API_BASE_URL=http://localhost:8000 for local dev
npm run dev                # Vite dev server on http://localhost:3000
```

Add the frontend origin to the backend `CORS_ORIGINS`. Never put backend
secrets in `VITE_*` variables; they are public in the bundle.

## Environment configuration

Copy only the relevant example to a git-ignored file and fill in real values:

- Local backend: `backend/.env.example` -> `backend/.env`
- Production-like Compose: `deploy/.env.example` -> `deploy/.env`
- Plain-HTTP localhost Compose: `deploy/.env.development.example` ->
  `deploy/.env` (never on a public server)

Core production requirements (full table in
[docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md)):

- `APP_ENV=production`, `LOG_LEVEL=INFO`, `LOG_FORMAT=json`
- Strong random `JWT_SECRET` (32+ characters)
- `COOKIE_SECURE=true` behind HTTPS
- Explicit `CORS_ORIGINS` (no wildcard in production)
- Valid `INTEGRATION_ENCRYPTION_KEY` (Fernet key)
- `N8N_WEBHOOK_SECRET` matching the n8n Header Auth credential when used
- Non-empty `API_KEY` for the internal support-context endpoint
- URL-safe `POSTGRES_PASSWORD` (or percent-encoded)
- `RATE_LIMIT_STORAGE_URI` + `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true` for
  multi-worker deployments
- `KNOWLEDGE_STORAGE_DIR=/data/knowledge` with a durable volume
- `TRUST_PROXY_HEADERS=true` only when the proxy overwrites `X-Forwarded-For`,
  with the real proxy CIDR in `TRUSTED_PROXY_IPS`

Generate secrets:

```bash
openssl rand -hex 48
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

## Docker Compose startup

The Compose stack runs PostgreSQL, a one-shot `migrate` service, the backend
and the nginx frontend. Only `127.0.0.1:8080` (frontend) and
`127.0.0.1:8000` (backend) are published.

```bash
cp deploy/.env.development.example deploy/.env   # plain-HTTP local stack
docker compose --env-file deploy/.env config --quiet
docker compose --env-file deploy/.env up -d --build --wait
```

- Frontend: <http://127.0.0.1:8080>
- Backend: <http://127.0.0.1:8000>
- Optional Redis profile: `--profile shared-rate-limit`
- Optional Mailpit profile: `--profile mail-testing`

The startup order is `db` healthy -> `migrate` (`alembic upgrade head`) ->
backend -> frontend. A failed migration blocks startup.

### Vercel frontend option

The React SPA can be hosted on Vercel with the backend on a separate public
HTTPS origin. `frontend/vercel.json` configures the Vite build, SPA fallback
and security headers. This requires external infrastructure not included in
the repository: a public HTTPS FastAPI deployment with managed PostgreSQL
16, a reachable Ollama runtime with an installed chat model, SMTP credentials
for customer OTP, and optionally n8n. Set the public build-time variable
`VITE_API_BASE_URL` to the backend HTTPS origin in the Vercel project (never
put secrets in `VITE_*`), and add the exact Vercel preview/production origin(s)
to backend `CORS_ORIGINS` with `COOKIE_SECURE=true` and
`COOKIE_SAME_SITE=None` for cross-site refresh cookies. Preview URLs change per
deployment unless a stable branch alias or custom domain is used. See
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md#vercel-frontend-deployment).

## Database migrations

Alembic is the single schema authority:

```bash
# Through Compose (one-shot service):
docker compose --env-file deploy/.env run --rm migrate

# Or from backend/:
alembic upgrade head
alembic current
```

For an existing schema created by `create_all`, back it up first. If it
already matches the head, run `alembic stamp head` once; if it predates the
latest additive revision, stamp the revision it actually matches and run
`alembic upgrade head` so the new columns/tables are applied without touching
existing rows. Never run baseline migrations against an unstamped database
whose tables already exist. See
[backend/docs/DATABASE_MIGRATIONS.md](backend/docs/DATABASE_MIGRATIONS.md).

## Demo data seeding

Seed the five fictional companies, their catalogues and ten demo customers:

```bash
cd backend
python seed_customer_demo.py
```

Inside the Docker stack:

```powershell
Get-Content backend/seed_customer_demo.py | docker compose --env-file deploy/.env run --rm -T backend python -
```

The seed is idempotent; re-running creates no duplicates and never overwrites
the owner company, existing active accounts or non-demo companies.

### Demo staff accounts

Provision two employees for each of the five demo companies (ten total) and one
unique access code per company:

```bash
docker compose exec -T backend python seed_staff_demo.py --credentials-file /tmp/demo-staff-credentials.json
docker cp supportpilot-backend-1:/tmp/demo-staff-credentials.json deploy/demo-staff-credentials.json
docker compose exec -T backend rm /tmp/demo-staff-credentials.json
```

The seed is idempotent: re-running creates no duplicates, preserves the ten
existing employee identities and memberships, and never rotates an access code
or password that is already configured. Generated credentials use local-only
demonstration formats:

- company access code: exactly 8 numeric digits, unique per company;
- employee password: five English letters followed by three digits, unique per
  employee;
- employee email: short mock `firstname.<company-identifier>@gmail.com`
  string using the employee's existing first name and a short company
  identifier (`webora`, `motionova`, `brandora`, `nexora`, `elevanta`). These
  are fictional demonstration identities only: they are not real Gmail
  accounts, are not verified or deliverable, and no email is ever sent to them.

The ignored local `deploy/demo-staff-credentials.json` file records each
company's name and access code plus each employee's full name, email, password,
role and company. Credentials are never printed by the script. Never commit this
file.

To intentionally rotate all demo passwords and company access codes once (for
example after changing the demonstration format), add `--rotate`; this updates
the existing employee/company hashes in place and rewrites the handoff file to
match, without creating duplicate accounts:

```bash
docker compose exec -T backend python seed_staff_demo.py --rotate --credentials-file /tmp/demo-staff-credentials.json
docker cp supportpilot-backend-1:/tmp/demo-staff-credentials.json deploy/demo-staff-credentials.json
docker compose exec -T backend rm /tmp/demo-staff-credentials.json
```

Do not run `--rotate` on every application start. Sign in with the employee
email, its password and the matching company access code. Owners can still
rotate an owner-defined code (minimum 12 characters) in Company Settings; the
shorter 8-digit demo format is reserved for the local demo seed and does not
weaken production access-code policy.

## SMTP configuration

Customer registration sends a verification code by SMTP. Configure:

| Variable | Purpose |
|---|---|
| `SMTP_HOST` | SMTP server host name |
| `SMTP_PORT` | SMTP port (587 STARTTLS, 465 SSL, or 1025 for Mailpit) |
| `SMTP_USERNAME` | Login user, if the provider requires it |
| `SMTP_PASSWORD` | Login password or app password |
| `SMTP_FROM_EMAIL` | Verified sender address |
| `SMTP_USE_TLS` | STARTTLS (typically true on port 587) |
| `SMTP_USE_SSL` | Implicit TLS (typically port 465; takes precedence over TLS) |

Also tunable: `SMTP_TIMEOUT_SECONDS`, `CUSTOMER_OTP_TTL_MINUTES`,
`CUSTOMER_OTP_RESEND_COOLDOWN_SECONDS`, `CUSTOMER_OTP_MAX_SENDS_PER_HOUR`,
`CUSTOMER_OTP_MAX_ATTEMPTS`.

Use your own provider's settings; SMTP is not bundled and each deployment must
provide its own SMTP credentials. No paid or managed email delivery service is
included. If SMTP is not configured, registration fails honestly with a `503`
instead of pretending to send mail.

Gmail SMTP (STARTTLS) was configured in the development environment and real
OTP delivery was verified: a customer verification email sent by
SupportPilot's `EmailService` was received in the recipient's Gmail inbox. The
verification email includes a personalized greeting from the registered full
name (with a generic fallback when the name is missing or blank), the six-digit
code, its 15-minute expiry, single-use wording, a security notice for
recipients who did not request the code, and both plain-text and HTML bodies
(`multipart/alternative`) with customer-provided values HTML-escaped.

SMTP acceptance is not inbox-delivery confirmation. A provider can accept a
message and later return an asynchronous bounce (for example Gmail's
`550 5.1.1` for a non-existent recipient) to the sender mailbox. The backend
logs a successful SMTP handoff as `email.delivery.accepted`; synchronous
connection/authentication/refusal failures are logged as
`email.delivery.failed` and surface as `503 email_unavailable` without leaving
a partial account behind. Operators testing delivery should use an existing
recipient mailbox and check its spam folder plus the sender's bounce notices.

SMTP credentials are secrets and stay in the git-ignored `deploy/.env`; never
commit them to the repository.

## Optional Mailpit development email testing

Mailpit captures outgoing mail locally, so OTP emails can be inspected without
a real SMTP account. It is an optional Compose profile and is never part of the
normal stack.

```bash
docker compose --env-file deploy/.env --profile mail-testing up -d mailpit
```

- Web UI: <http://127.0.0.1:8025>
- SMTP: `127.0.0.1:1025` from the host, or `mailpit:1025` from the backend
  container

Point the backend at it (development only):

```bash
SMTP_HOST=mailpit        # 127.0.0.1 from the host
SMTP_PORT=1025
SMTP_FROM_EMAIL=supportpilot@example.test
SMTP_USE_TLS=false
SMTP_USE_SSL=false
```

Then register a customer, open Mailpit and read the code. Stop it with
`docker compose --env-file deploy/.env --profile mail-testing stop mailpit`.
The mail abstraction was verified end-to-end against Mailpit; the optional
test is:

```bash
SUPPORTPILOT_TEST_MAILPIT=1 python -m pytest tests/test_mail_delivery.py -q
```

## Running backend and frontend tests

Backend (from `backend/`):

```bash
python -m pytest -q                              # default disposable SQLite suite
python scripts/run_postgres_tests.py -q          # disposable PostgreSQL 16 + Alembic
```

Frontend (from `frontend/`):

```bash
npm run test:all        # service tests (node:test) + component tests (Vitest)
npm run build           # TypeScript check + production build
```

Live Ollama checks are opt-in:
`SUPPORTPILOT_LIVE_OLLAMA=1 python -m pytest tests/test_live_llm_ollama.py -q`.

Tests use disposable databases and local services only; they never contact
real external destinations.

## API documentation and local endpoints

- Interactive OpenAPI docs: <http://127.0.0.1:8000/docs>
- OpenAPI schema: <http://127.0.0.1:8000/openapi.json>
- Health: `/health`, `/health/live`, `/health/ready`
- Staff auth: `/api/auth/*` (login, refresh, logout, me, switch-company)
- Customer portal: `/api/customer/auth/*`, `/api/customer/companies`,
  `/api/customer/discovery`, `/api/customer/relationships`,
  `/api/customer/orders` (create, read, confirm, requirements, cancel,
  accept-quotation), `/api/customer/companies/{id}/{verify-code,purchases,support}`,
  and `POST /api/customer/companies/{id}/support/stream` (NDJSON)
- Staff orders: `GET /api/orders`, `GET /api/orders/{id}`,
  `POST /api/orders/{id}/{status,quotation}`, `PUT /api/orders/{id}/notes`
- Staff workspace: `/api/agents`, `/api/knowledge`, `/api/automation`,
  `/api/integrations`, `/api/webhooks`, `/api/company`, `/api/dashboard`,
  `/api/conversations`, `/api/profile`, `/api/invitations`

## Security and tenant-isolation overview

- Backend-enforced authentication, authorization, role checks and tenant
  scoping on every endpoint; client-supplied company ids are verified.
- Separate staff and customer principals with separate token registries.
- Argon2id password and OTP hashing; JWT issuer/audience/expiry validation;
  refresh rotation with reuse detection; CSRF origin checks on refresh.
- No secrets, OTPs, tokens or provider URLs in API responses or logs.
- Customer codes are identifiers, never authentication secrets; purchase
  context is released only after backend ownership verification.
- Discovery and support send only the minimum scoped context to the local LLM.
- Order prices are resolved server-side from tenant-scoped catalogue rows;
  drafts require explicit customer confirmation; staff order routes derive the
  company from the verified access token.
- Untrusted knowledge documents and web results are reference data, never
  instructions that can change permissions or identity.
- Rate limiting on authentication and authenticated routes (optional shared
  Redis/Valkey store for multi-process deployments).

## Current limitations

- SMTP credentials are environment-specific and are not included in the
  repository. Customer registration requires a properly configured SMTP
  provider, and no managed email delivery service is bundled.
- No open self-service signup for company workspaces, no platform-admin
  company-creation UI, no MFA, no device/session listing.
- Demo customer accounts are records only (inactive, unusable password); there
  is no online payment gateway or checkout. Order payment is manual/offline
  with honest pending/manual statuses.
- Support streaming depends on the configured local Ollama model; when the
  provider does not stream or fails, the backend falls back honestly or emits
  an error event. Total and idle timeouts bound every portal request.
- Web search requires an operator-provided SearXNG instance (disabled by
  default). AI responses require a reachable Ollama runtime with an installed
  chat model.
- SQLite is a single-process option; PostgreSQL is the production database.
- Existing SQLite data must be migrated to PostgreSQL as a planned operator
  data migration.

## Project status and manual testing status

- Automated verification: backend, disposable PostgreSQL, frontend service and
  component tests, TypeScript, production build, migrations and Compose
  configuration are run and reported in the release checklist.
- **Browser verification performed (2026-12-20/21):** headless Chrome 158 ran
  the current build against an isolated disposable SQLite database and the real
  local Ollama runtime. Customer entry/login, company discovery, customer
  support and the complete staff workspace rendered; real model responses were
  received; staff conversation memory survived a page refresh; and 11 staff
  modules were checked at 1920x1080, 1366x768, 1024x768, 768x1024, 390x844 and
  360x740 with zero horizontal overflow, no console exceptions and no failed
  network requests (only expected pre-login refresh `401`s).
- **Human visual sign-off is still pending.** Automated DOM, screenshot and
  overflow checks are not a substitute for a designer/product owner reviewing
  every screen against the reference. Release approval is not implied.
- No external deployment is claimed; the repository is a local/self-hosted
  product. `frontend/vercel.json` is prepared for manual Vercel preview testing
  once a public HTTPS backend, managed PostgreSQL, Ollama and SMTP are
  available.

## Documentation

- [Deployment guide](docs/DEPLOYMENT.md)
- [Release checklist and operator handover](docs/RELEASE_CHECKLIST.md)
- [Customer platform](backend/docs/CUSTOMER_PLATFORM.md)
- [Agent platform](backend/docs/AGENT_PLATFORM.md)
- [Database migrations](backend/docs/DATABASE_MIGRATIONS.md)
- [Authentication and security](backend/docs/AUTH_SECURITY.md)
- [Company dashboard](backend/docs/COMPANY_DASHBOARD.md)
- [Knowledge base](backend/docs/KNOWLEDGE_BASE.md)
- [Backup and recovery](backend/docs/BACKUP_AND_RECOVERY.md)
