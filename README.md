# SupportPilot

**AI Support Operations Platform** — a multi-company customer portal and role-based staff workspace for AI-assisted support, service discovery, order intake, quotations and fulfilment.

[Live application](https://supportpilotapp.vercel.app) · [Repository](https://github.com/hafizabdulaziz/SupportPilot-AI)

SupportPilot lets customers create an account, verify their email, discover companies and services, have grounded conversations with an AI assistant, and submit orders or quotation requests. Company staff work in a separate authenticated workspace with company isolation, role-based permissions, order management, AI agents, knowledge retrieval, workflow automation and operational dashboards.

> **Demo data notice:** the five companies, their services, prices, customers, owners and support scenarios are fictional demonstration data. Prices are illustrative and not market quotations. Customer orders use manual/offline payment arrangements only — there is no online payment gateway.

## Key capabilities

- **Multi-company customer support** with separate customer and staff identities and company-scoped data isolation.
- **AI-powered customer assistance** through real server-side LLM integration. Production uses Google Gemini; local and Docker environments can use Ollama.
- **Persistent multi-conversation chat history** per customer and company, including conversation switching, renaming/deletion and **New Chat**.
- **Company catalogue and service discovery** across five demonstration companies with services, packages, policies, FAQs and testimonials.
- **Honest contact presentation**: city-level company locations and verified channels are shown; unavailable website, email and phone channels are never replaced with invented placeholders.
- **Service-specific order intake** with questions filtered to the selected service, short examples, clear required/optional markers and an optional target deadline / launch date.
- **Fixed-price packages and custom quotations**: drafts are priced from the backend catalogue; quote-based packages remain “awaiting quotation” until staff send a manual quote.
- **Customer order tracking** with draft confirmation, requirement updates, cancellation, quotation acceptance and readable status history.
- **Staff order management** for pending manual payment, in-progress and completed orders, with optional timeline notes and private staff-only internal notes.
- **Role-based staff access** for `owner`, `admin`, `agent` and `analyst` roles, with read-only restrictions where appropriate.
- **Customer authentication and email verification** using SMTP OTP codes, rotating refresh cookies and session management.
- **Staff workspace and operational tools** covering support conversations, orders, AI agents, knowledge base/RAG, workflows, integrations, analytics, activity logs, team invitations, company settings and profile/memory.
- **Manual/offline payment integrity**: status changes never mark an order as paid, and payment statuses remain explicit.

## Application overview

SupportPilot uses two independent identity systems in one product:

| Audience | Identity | Primary experience |
|---|---|---|
| Customers | `customer_accounts` | Registration and email verification, company discovery, catalogue and contact details, AI support, persistent chat history, order and quotation tracking |
| Company staff | `users` + `company_memberships` | Company-scoped workspace with orders, support, agents, knowledge, workflows, analytics and administration |

A customer account is never a company staff membership, and a staff token cannot act as a customer (or vice versa).

### Customer portal

After signing in, a customer can:

1. Browse the five demonstration companies and open detailed company profiles with about/mission/vision content, persisted founder/owner details, city-level location, policies, FAQs and testimonials.
2. Compare services, packages, deliverables, duration and pricing (fixed-price or custom quotation).
3. Ask the AI assistant for recommendations or company-specific support. Answers are grounded in persisted catalogue data and bounded context.
4. Keep multiple conversations per company in server-side history, switch between them or start a **New Chat**.
5. Prepare an order or quotation draft using service-relevant intake questions. A draft is not an order until the customer explicitly confirms it.
6. Track orders and quotation requests, view exact submitted requirements and optional customer notes, accept or decline a manual quotation, and cancel before completion.
7. See readable order history and honest payment states (`not_applicable`, `manual_payment_pending`, `manual_or_offline`).

Payment is arranged manually/offline with the company. No card payment, fake checkout or online receipt is claimed.

### Staff workspace

Staff sign in with their employee email, password and company-specific access code, then work inside the active company context. The workspace includes:

- **Dashboard and Analytics** — real company-scoped metrics, trends and activity; unavailable metrics are shown as unavailable rather than fabricated zeros.
- **Support Workspace** — run and review support conversations with the AI platform.
- **Orders & Quotations** — review customer requirements, update order status, send manual quotations, add optional timeline notes and save private internal notes. Analysts have read-only access to orders and cannot mutate notes or status.
- **Agent Studio** — inspect and configure the agents, tools and execution history available to the company.
- **Workflow Builder** — validate/run workflows, review executions and manage approvals.
- **Integrations** — configure provider connections and webhooks; credentials are encrypted server-side and never returned to the browser.
- **Analytics** — company-scoped volume and performance views.
- **Knowledge Base** — document upload, indexing, retrieval testing and citations (RAG).
- **Team Management, Company, Activity & Logs, Settings and Profile & Memory** — invitations, roles, company profile, audit trail, preferences and saved memory.

### Order lifecycle

| Stage | Who acts | Result |
|---|---|---|
| Draft | Customer | Created from catalogue pricing (or quote-based marker); nothing is submitted yet |
| Confirm | Customer | Fixed-price order moves to `pending_payment` with `manual_payment_pending`; quote-based request moves to `quotation_requested` |
| Quotation | Staff (`owner`, `admin`, `agent`) | Manual quotation amount, reference and notes sent to the customer |
| Accept quotation | Customer | Order moves to `pending_payment` |
| In progress | Staff | Manual/offline payment arrangements recorded as `manual_or_offline` |
| Completed | Staff | Completion timestamp recorded; history preserved |
| Cancelled | Customer or staff (before completion) | Cancellation recorded in event history |

Every transition creates a readable event in the order history. Status changes do not mark payment as received. Internal staff notes are omitted from every customer API response and customer UI view.

## Architecture

### Production topology (Vercel + Neon + Gemini)

```text
Browser (React SPA)
  -> https://supportpilotapp.vercel.app
       -> Vercel SPA build (frontend/)
       -> same-origin rewrites for /api/*, /health and /health/*
            -> Vercel FastAPI function (backend/, project supportpilot-ai-backend)
                 -> Neon PostgreSQL (pooled connection, Alembic migrations)
                 -> Google Gemini API (server-side only)
                 -> SMTP provider (customer verification codes)
```

- `frontend/vercel.json` proxies `/api`, `/health` and `/health/*` to the backend, so browser requests are same-origin and the HttpOnly refresh cookie stays first-party.
- All other frontend paths fall back to `/index.html`, so refresh and direct navigation to portal routes work.
- Baseline security headers and immutable hashed-asset caching are configured in `frontend/vercel.json`.

### Local / Docker topology

```text
Browser
  -> nginx frontend (:8080, serves SPA and proxies /api + /health)
       -> FastAPI backend (:8000, single worker by default)
            -> PostgreSQL 16 (Docker) or SQLite (local development/tests)
            -> Ollama (local AI, optional for Gemini deployments)
            -> optional Redis/Valkey shared rate-limit store
            -> optional external n8n workflow service
            -> optional self-hosted SearXNG web search
```

Trust boundaries:

- FastAPI is the authentication, authorization and tenant authority. Company context comes from the verified token session and active membership, never from client-supplied IDs.
- The browser never receives database URLs, JWT secrets, API keys, integration encryption keys or backend-only provider URLs.
- Access tokens live in memory; refresh tokens are HttpOnly cookies (`__Host-` + `Secure` in production), rotated on refresh and revoked on logout.
- n8n, Ollama, Gemini and SMTP are server-side boundaries only.

### Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, slowapi, Argon2id, python-jose, psycopg2, cryptography, pypdf |
| Frontend | React 18, TypeScript, Vite 7, Tailwind CSS 3, lucide-react |
| Database | Neon PostgreSQL in production; PostgreSQL 16 in Docker; SQLite for default local tests/development |
| AI | Google Gemini in production (`LLM_PROVIDER=gemini`); local Ollama for development/self-hosting; deterministic rules fallback where configured |
| RAG / embeddings | Hashing embeddings by default; optional Ollama embeddings; tenant-scoped knowledge base and retrieval |
| Testing | pytest, node:test, Vitest 5, React Testing Library, jsdom, Playwright-core browser scripts |
| Deployment | Vercel SPA + Vercel FastAPI function with same-origin proxy, Neon PostgreSQL; Docker Compose + nginx for local/self-hosted stacks |

## Repository structure

```text
SupportPilot-AI/
├── backend/
│   ├── app/
│   │   ├── customer_routes.py      # Customer auth, companies, conversations, orders, support stream
│   │   ├── order_routes.py         # Staff order, status, quotation and internal-notes APIs
│   │   ├── auth_routes.py          # Staff authentication and session handling
│   │   ├── customers/              # Customer accounts, catalogue, orders, conversations, support
│   │   ├── discovery/              # Deterministic company matching + LLM phrasing
│   │   ├── llm/                    # Gemini/Ollama provider abstraction and streaming
│   │   ├── knowledge/              # Knowledge base, chunking and retrieval
│   │   ├── automation/             # Workflows and approvals
│   │   ├── integrations/           # Encrypted integration credentials and connectivity
│   │   ├── mail/                   # SMTP email delivery abstraction
│   │   ├── demo_catalogue.py       # Five-company demo catalogue and intake questions
│   │   ├── demo_seed.py            # Idempotent demo data seed
│   │   ├── main.py                 # FastAPI application and health endpoints
│   │   ├── models.py               # SQLAlchemy models
│   │   └── schemas.py              # Pydantic request/response schemas
│   ├── migrations/                 # Alembic environment and revision chain
│   ├── scripts/                    # PostgreSQL/Redis/live integration test helpers
│   ├── tests/                      # Backend pytest suite
│   ├── vercel.json                 # Vercel FastAPI function configuration
│   ├── .python-version             # Python 3.12 for Vercel
│   ├── seed_customer_demo.py       # Customer catalogue/demo seed entry point
│   └── seed_staff_demo.py          # Optional local demo staff/access-code seed
├── frontend/
│   ├── src/
│   │   ├── customer/               # Customer entry, workspace, chat, company detail, orders
│   │   ├── components/             # Staff workspace views and shared UI primitives
│   │   ├── services/               # Typed API clients and permission helpers
│   │   ├── auth/                   # Staff auth context, session controller, API client
│   │   ├── pages/                  # Staff login entry
│   │   ├── navigation.ts           # Staff workspace navigation definitions
│   │   └── index.css               # Emerald + Deep Teal light/dark theme tokens
│   ├── tests/                      # node:test, Vitest component and optional browser suites
│   ├── vercel.json                 # Vercel Vite build, same-origin proxy and SPA fallback
│   ├── Dockerfile                  # Production nginx image
│   └── package.json
├── deploy/                         # Environment examples (never commit real .env files)
├── docs/                           # Deployment guide and release checklist
├── backend/docs/                   # Security, platform, migration and readiness references
├── docker-compose.yml              # PostgreSQL + migrate + backend + nginx frontend stack
└── .github/workflows/ci.yml        # Backend and frontend CI checks
```

## Local setup

### Prerequisites

- Python 3.12 (CI/Docker; also verified locally on 3.13).
- Node.js **22.22.2+** and npm (CI and Docker pin `22.22.3`).
- Docker Engine with Compose v2 for the Compose stack and disposable test containers.
- Optional: local Ollama with an installed chat model, PostgreSQL 16, Redis/Valkey, n8n and SearXNG.

### Backend (local development)

```bash
cd backend
python -m venv .venv
# Activate the virtual environment for your shell, then:
pip install -r requirements.txt
cp .env.example .env       # local values only; never commit .env
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

The default SQLite database and schema are configured through `DATABASE_URL` in `backend/.env`. Use PostgreSQL for production-like testing:

```bash
# with DATABASE_URL=postgresql+psycopg2://user:password@host:5432/database
alembic upgrade head
```

### Frontend (local development)

```bash
cd frontend
npm ci
cp .env.example .env       # sets VITE_API_BASE_URL=http://localhost:8000
npm run dev                # Vite dev server on http://localhost:3000
```

Add the frontend origin to the backend `CORS_ORIGINS` (for example `http://localhost:3000`). Never place backend secrets in `VITE_*` variables: they are embedded in the public browser bundle.

### Environment variables

Start from the appropriate example file and replace placeholders with your own values:

| File | Purpose |
|---|---|
| `backend/.env.example` | Local backend configuration |
| `frontend/.env.example` | Local frontend configuration (`VITE_API_BASE_URL`) |
| `deploy/.env.example` | Production-like Docker Compose configuration |
| `deploy/.env.development.example` | Plain-HTTP localhost Compose configuration (development only) |

Key backend variables (see the example files and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the full list):

```dotenv
APP_ENV=development                      # development | test | production
DATABASE_URL=sqlite:///./support.db      # or postgresql+psycopg2://<user>:<password>@<host>:5432/<database>
JWT_SECRET=<random-secret-at-least-32-characters>
JWT_ISSUER=supportpilot-api
JWT_AUDIENCE=supportpilot-web
API_KEY=<internal-api-key>
INTEGRATION_ENCRYPTION_KEY=<generated-fernet-key>
N8N_WEBHOOK_SECRET=<random-webhook-secret>
CORS_ORIGINS=http://localhost:3000
COOKIE_SECURE=false                      # true behind HTTPS in production
COOKIE_SAME_SITE=Lax
LLM_PROVIDER=ollama                      # ollama locally, gemini in production
OLLAMA_BASE_URL=http://localhost:11434
GEMINI_API_KEY=<backend-only-google-ai-key>
GEMINI_MODEL=gemini-3.5-flash-lite
EMBEDDING_PROVIDER=hashing
SMTP_HOST=<smtp-host>                    # registration is disabled with 503 if unset
SMTP_PORT=587
SMTP_USERNAME=<smtp-username>
SMTP_PASSWORD=<smtp-password>
SMTP_FROM_EMAIL=<verified-sender@example.com>
SMTP_USE_TLS=true
```

Frontend variable:

```dotenv
# Use the backend origin for separate frontend/backend local development.
# Omit or leave empty when the frontend and API share an origin via a proxy.
VITE_API_BASE_URL=http://localhost:8000
```

Generate secrets locally:

```bash
openssl rand -hex 48
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### Database migrations

Alembic is the single schema authority. The current migration head is **`b3c4d5e6f7a8`** (`contact metadata statuses and quote-aware package pricing`).

```bash
cd backend
alembic upgrade head
alembic current
```

Through Docker Compose, the one-shot `migrate` service runs `alembic upgrade head` before the backend starts:

```bash
docker compose --env-file deploy/.env run --rm migrate
```

If an existing database was created with `create_all` or predates newer revisions, back it up first and follow [backend/docs/DATABASE_MIGRATIONS.md](backend/docs/DATABASE_MIGRATIONS.md) before stamping or upgrading. Never reset a production database.

### Demo data

Seed the five fictional demonstration companies, catalogues and demo customers (idempotent):

```bash
cd backend
python seed_customer_demo.py
```

For local demonstration staff accounts and company access codes, `seed_staff_demo.py` provisions fictional demo employees and writes credentials to a git-ignored handoff file; it never prints passwords and does not rotate existing credentials unless `--rotate` is explicitly passed. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the Docker command. Demo staff email addresses and customer records are fictional; demo customer records are inactive data records, not sign-in accounts.

### Docker Compose

The Compose stack runs PostgreSQL 16, a one-shot `migrate` service, FastAPI and an unprivileged nginx frontend. Only `127.0.0.1:8080` (frontend) and `127.0.0.1:8000` (backend) are published.

```bash
cp deploy/.env.development.example deploy/.env   # plain-HTTP localhost stack
docker compose --env-file deploy/.env config --quiet
docker compose --env-file deploy/.env up -d --build --wait
```

- Frontend: <http://127.0.0.1:8080>
- Backend: <http://127.0.0.1:8000>
- Optional shared rate-limit store: add `--profile shared-rate-limit`
- Optional local email catcher: add `--profile mail-testing` (Mailpit UI at <http://127.0.0.1:8025>)

For production-like TLS/Compose guidance, use `deploy/.env.example`, set real secrets and HTTPS origins, and see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## AI provider configuration

SupportPilot keeps all AI calls server-side. The browser never contacts Gemini or Ollama directly, and no provider key is included in the frontend bundle.

### Google Gemini (production)

```dotenv
LLM_PROVIDER=gemini
GEMINI_API_KEY=<backend-only-google-ai-key>
GEMINI_MODEL=gemini-3.5-flash-lite
```

- `GEMINI_API_KEY` is read only by FastAPI (configured in the Vercel backend project environment variables).
- Streaming responses are treated as complete only when a terminal finish reason is present; partial streams produce a safe `llm_incomplete` event and are not persisted as completed assistant turns.
- Provider errors map to safe generic messages without exposing credentials.

### Local Ollama (development/self-hosting)

```dotenv
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
LLM_MODEL=                       # empty selects the strongest practical installed model
```

Start Ollama and pull a chat model, for example `ollama pull llama3.2:3b`. No model is downloaded automatically. Local Docker uses `http://host.docker.internal:11434` from inside the backend container.

### Embeddings, RAG and optional web search

- `EMBEDDING_PROVIDER=hashing` is the default and requires no external service.
- To use local Ollama embeddings, set `EMBEDDING_PROVIDER=ollama`, `EMBEDDING_MODEL=nomic-embed-text` and reprocess existing documents so vectors share one model/dimension.
- Web search is disabled by default. To enable optional SearXNG search, set `WEB_SEARCH_PROVIDER=searxng` and `SEARXNG_BASE_URL=<your-searxng-url>`.

## Email and SMTP configuration

Customer registration sends a six-digit verification code by SMTP. Configure `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS` and/or `SMTP_USE_SSL`. If SMTP is not configured, registration fails honestly with `503` and leaves no partial account behind.

For local OTP testing without a real mailbox, enable the optional Mailpit profile, then set `SMTP_HOST=mailpit`, `SMTP_PORT=1025`, `SMTP_FROM_EMAIL=supportpilot@example.test` and `SMTP_USE_TLS=false` in the local development environment.

## Testing

### Backend

From `backend/`:

```bash
python -m pytest -q                              # disposable SQLite suite
python scripts/run_postgres_tests.py -q          # disposable PostgreSQL 16 + Alembic
```

Optional live checks are opt-in:

```bash
SUPPORTPILOT_LIVE_OLLAMA=1 python -m pytest tests/test_live_llm_ollama.py -q
SUPPORTPILOT_TEST_MAILPIT=1 python -m pytest tests/test_mail_delivery.py -q
SUPPORTPILOT_TEST_REDIS_URL=redis://127.0.0.1:<port>/0 python -m pytest tests/test_rate_limit_redis_integration.py tests/test_rate_limit_redis_audit.py -q
```

### Frontend

From `frontend/`:

```bash
npm test                 # service-level node:test suite
npm run test:components  # Vitest + jsdom + React Testing Library
npm run test:all         # both suites
npm run build            # TypeScript check + production Vite build
```

Optional browser scripts (require a running local stack, Playwright-compatible Chromium profile and, for the full E2E flow, Mailpit/local staff credentials):

```bash
npm run test:browser:responsive
npm run test:browser:e2e
npm run test:browser:chat
```

### Latest verification (2026-12-27)

- Backend full suite: **462 passed, 11 skipped, 1 warning** (21:15)
- Frontend service tests: **97 passed**
- Frontend component tests: **74 passed across 17 files**
- Production build: **passed** (`tsc && vite build`)
- Focused regressions cover company contacts, service-scoped intake, required/optional intake validation, draft creation and confirmation, backend pricing, customer/staff visibility, status history, manual/offline payment integrity, internal-notes privacy and validation, chat history/New Chat, authentication and company isolation.

CI (`.github/workflows/ci.yml`) runs the backend pytest suite and the frontend service tests, component tests and production build on pushes and pull requests. Deployment is intentionally not part of CI.

## API overview

- **Health:** `/health`, `/health/live`, `/health/ready`
- **OpenAPI (local backend):** `/docs`, `/openapi.json`
- **Staff auth:** `/api/auth/*` (login, refresh, logout, me, switch-company and related session endpoints)
- **Customer auth:** `/api/customer/auth/*` (register/verify, login, refresh, logout, profile, avatar, sessions, password)
- **Customer catalogue and discovery:** `/api/customer/companies`, `/api/customer/companies/{id}`, `/api/customer/discovery`
- **Customer conversations:** `/api/customer/conversations` and company-scoped support streaming via `POST /api/customer/companies/{id}/support/stream` (NDJSON)
- **Customer orders:** `/api/customer/orders` (create/list/detail), `/api/customer/orders/{id}/confirm`, `/requirements`, `/cancel`, `/accept-quotation`
- **Staff orders:** `/api/orders`, `/api/orders/{id}`, `/api/orders/{id}/status`, `/api/orders/{id}/quotation`, `/api/orders/{id}/notes`
- **Staff workspace:** `/api/agents`, `/api/knowledge`, `/api/automation`, `/api/integrations`, `/api/webhooks`, `/api/company`, `/api/dashboard`, `/api/profile`, `/api/invitations`

## Production deployment (Vercel + Neon)

The current production deployment uses free-tier services only:

| Component | Current configuration |
|---|---|
| Frontend | <https://supportpilotapp.vercel.app> — Vercel project `supportpilot-ai` (formerly `supportpilot-ai-frontend`), Root Directory `frontend` |
| Backend | <https://supportpilot-ai-backend.vercel.app> — Vercel project `supportpilot-ai-backend`, Root Directory `backend` |
| Database | Neon PostgreSQL (pooled connection), Alembic head `b3c4d5e6f7a8` |
| AI | Google Gemini via `LLM_PROVIDER=gemini` and backend-only `GEMINI_API_KEY` |
| Email | Operator-provided SMTP for customer verification codes |

### Deployment steps

1. **Configure environment variables** in the Vercel projects (never commit them):
   - Backend production variables include `APP_ENV=production`, `SCHEMA_AUTO_CREATE=false`, `LOG_FORMAT=json`, `DATABASE_URL=<neon-pooled-url>`, `JWT_SECRET=<random-secret>`, `API_KEY=<internal-key>`, `INTEGRATION_ENCRYPTION_KEY=<fernet-key>`, `N8N_WEBHOOK_SECRET=<random-secret>`, `COOKIE_SECURE=true`, `COOKIE_SAME_SITE=Lax`, `CORS_ORIGINS=https://supportpilotapp.vercel.app` (include any alternate frontend origin you keep active), `LLM_PROVIDER=gemini`, `GEMINI_API_KEY=<google-ai-key>`, `GEMINI_MODEL=gemini-3.5-flash-lite`, `EMBEDDING_PROVIDER=hashing`, SMTP settings, proxy/rate-limit settings and disabled placeholder URLs for unused `OLLAMA_BASE_URL`/`N8N_WEBHOOK_URL`.
   - Frontend requires no `VITE_API_BASE_URL` in the same-origin Vercel deployment; `frontend/vercel.json` handles the proxy.
2. **Migrate the database** before deploying backend changes that require new schema:

   ```bash
   cd backend
   DATABASE_URL="<neon-pooled-url>" alembic upgrade head
   ```

   Take a backup before any future migration. `/health/ready` returns `503` in production until the database revision matches the shipped head.
3. **Deploy the backend and frontend** with the Vercel CLI:

   ```bash
   npx vercel deploy --prod --yes --cwd backend
   npx vercel deploy --prod --yes --cwd frontend
   ```

   Deployments are explicit CLI operations; no automatic GitHub push or Vercel Git deployment is configured.
4. **Verify production**:

   ```bash
   curl -fsS https://supportpilotapp.vercel.app/health
   curl -fsS https://supportpilotapp.vercel.app/health/ready
   ```

   `/health/ready` should return `{"status":"ready","database_status":"connected"}`.

### Same-origin routing and cookies

- `frontend/vercel.json` rewrites `/api/(.*)`, `/health` and `/health/(.*)` to the backend project, then falls back all other paths to `/index.html`.
- Because the backend is reached through the frontend origin, the HttpOnly refresh cookie is first-party (`COOKIE_SECURE=true`, `COOKIE_SAME_SITE=Lax`).
- `CORS_ORIGINS` contains the exact frontend origin(s) for browser origin checks; wildcards are rejected in production.
- The backend Vercel function uses a 60-second maximum duration (`backend/vercel.json`) and excludes tests, docs, scripts, seed files and local databases from the deployment bundle.

For the full operator runbook, alternate Docker/self-hosted setups, backup guidance and troubleshooting, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) and [docs/RELEASE_CHECKLIST.md](docs/RELEASE_CHECKLIST.md).

## Security considerations

- Backend-enforced authentication, authorization, role checks and tenant scoping on every protected endpoint. Company context is derived from the verified session, not client-supplied IDs.
- Separate customer and staff token/session registries with rotating HttpOnly refresh-token cookies, reuse detection and CSRF origin checks.
- Argon2id hashing for passwords and email OTP codes; JWT issuer, audience and expiry validation.
- OTP codes are single-use, attempt-limited, resend-rate-limited and never returned in API responses or logs.
- Company customer codes are identifiers verified against the authenticated account/company relationship, never authentication secrets; purchase context is released only after backend verification.
- Order prices are always resolved from tenant-scoped catalogue rows; drafts require explicit customer confirmation.
- Internal staff notes are staff-only; they are omitted from customer API payloads and are not editable by read-only analyst roles.
- Integration credentials are encrypted at rest with `INTEGRATION_ENCRYPTION_KEY`; outbound webhooks require an explicit host allow-list.
- Untrusted knowledge documents and web results are reference data, never instructions that can change permissions or identity.
- Auth and authenticated routes are rate-limited; production deployments should configure a shared Redis/Valkey store when running multiple processes or stronger global limits.
- Never commit `.env` files, API keys, database URLs, generated credentials, database dumps or logs. The repository ignores local `.env`, `.vercel`, databases, logs and demo credential handoff files.

## Known limitations and deployment notes

- **Manual/offline payments only:** there is no payment gateway, card checkout, invoice generation or automatic payment confirmation. Order payment states are intentionally generic and honest.
- **Demo catalogue:** companies, services, package prices and demo customer/staff records are fictional. Company website, support email and phone are marked not provided because no verified real channels exist; only city-level locations are shown.
- **AI availability:** production depends on the configured Gemini API key and quota; local/Docker setups depend on a reachable Ollama runtime with an installed chat model. Provider failures return safe error/fallback responses rather than fabricated content.
- **Rate limiting on Vercel:** the free deployment uses per-instance in-memory fixed-window limits rather than a shared Redis store. Configure `RATE_LIMIT_STORAGE_URI` and `RATE_LIMIT_REQUIRE_SHARED_STORAGE=true` on infrastructure with shared storage for stronger global protection.
- **Ephemeral serverless storage:** Vercel's `/tmp/knowledge_storage` is per-instance and ephemeral, so production staff knowledge uploads would require durable object storage. Customer avatars (capped at 1 MiB) are stored in PostgreSQL columns and persist across deployments.
- **SMTP dependency:** customer registration requires a working SMTP provider. SMTP acceptance is not inbox-delivery confirmation; asynchronous bounces remain possible.
- **No open company signup:** company workspaces are provisioned by operators; team members are onboarded through role-based invitations. There is no platform-admin company-creation UI, MFA or device/session self-service beyond the implemented session controls.
- **No automatic Git deployment:** production releases are explicit Vercel CLI deployments. A GitHub push does not trigger deployment automatically.
- **Optional services:** workflow execution via n8n, web search via SearXNG and shared rate limiting via Redis/Valkey are optional and require operator configuration.
- **License:** no license file is included in this repository.

## Screenshots

Real application screenshots have not been added to the repository yet. Before public presentation, capture and add the following (as actual images, not mockups):

| View | Suggested placeholder path | Status |
|---|---|---|
| Customer entry / login | `docs/screenshots/customer-entry.png` | Placeholder — not yet captured |
| Company discovery & catalogue | `docs/screenshots/company-discovery.png` | Placeholder — not yet captured |
| Service-specific order intake | `docs/screenshots/order-intake.png` | Placeholder — not yet captured |
| Customer order tracking & history | `docs/screenshots/customer-orders.png` | Placeholder — not yet captured |
| Staff Orders & Quotations | `docs/screenshots/staff-orders.png` | Placeholder — not yet captured |
| Staff workspace overview | `docs/screenshots/staff-dashboard.png` | Placeholder — not yet captured |

## Contributing

Issues and pull requests are welcome. Keep changes focused, preserve existing tenant-isolation and authentication behavior, and run the relevant backend/frontend tests and production build before opening a pull request. Do not include real credentials, `.env` files, local databases or customer data in commits.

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
- [Frontend testing](frontend/TESTING.md)
