# SupportPilot-AI — Frontend Application

The SupportPilot frontend is a React 18 + TypeScript single-page application
built with Vite and Tailwind CSS. It is the browser client for the FastAPI
SupportPilot backend and never talks directly to n8n, Ollama, PostgreSQL or
Redis.

## Features

- **Authentication lifecycle:** login, silent refresh with an HttpOnly cookie,
  protected routes, company switching and logout. Access tokens are kept in
  memory only; no refresh token is stored in JavaScript storage.
- **Support chat workspace:** authenticated support messages through the
  backend gateway, per-company local conversation history, citations and
  honest status/error states.
- **Agent platform:** company-scoped agent list, execution and configuration
  for authorized roles.
- **Knowledge base:** tenant-scoped knowledge base/document management,
  uploads and retrieval testing for authorized roles.
- **Automation & integrations:** integration configuration/connectivity tests,
  workflow validation/execution, approvals and execution history, and webhook
  endpoint management without exposing encrypted secrets.
- **Company administration & dashboard:** company profile, team/membership
  management, pending invitations, operations summary, analytics and unified
  activity view with role-based UI restrictions.
- **Logout privacy:** signing out (or session expiry) removes every
  SupportPilot conversation key for all companies from `localStorage` and
  leaves unrelated application keys untouched.

The browser only references the public build-time `VITE_API_BASE_URL` variable.
Production builds default to same-origin `/api` (empty value) and never fall
back implicitly to `localhost`.

## Component structure

```
frontend/src/
├── auth/                 # AuthContext, session controller, API client, guards
├── components/           # Chat, agent, knowledge, automation, dashboard,
│                         # team/company/admin views, navigation and auth bar
├── pages/                # Login page
├── services/             # Typed API/service clients, permissions, storage
├── App.tsx               # Application state and workspace routing
├── main.tsx              # React entry point
├── index.css             # Tailwind imports and global styles
└── types.ts              # Shared types
```

## Prerequisites

- Node.js **22.22.2+** (CI and the production Dockerfile pin `22.22.3`).
- npm.
- A running SupportPilot backend for local development.

## Local development

```bash
cd frontend
npm ci
cp .env.example .env
npm run dev
```

`frontend/.env.example` sets `VITE_API_BASE_URL=http://localhost:8000` for
development. The Vite dev server listens on port 3000 by default; ensure that
origin is listed in the backend `CORS_ORIGINS`. The backend must also be
reachable with credentials enabled for refresh-cookie requests.

Never put backend secrets (JWT secret, API key, n8n credentials, encryption
keys) in `VITE_*` values: they are embedded in the public browser bundle.

## Production build

```bash
npm ci
npm run build
```

The production bundle is written to `dist/`. Serve it with nginx or another
static host:

- Same-origin topology: leave `VITE_API_BASE_URL` empty so the browser calls
  `/api` on the same origin and the proxy forwards `/api` to FastAPI.
- Separate frontend/backend topology: set `VITE_API_BASE_URL` at build time to
  the absolute HTTPS API origin and list the frontend origin in backend
  `CORS_ORIGINS`.

The repository's `frontend/Dockerfile` builds with `node:22.22.3-alpine` and
serves the result from unprivileged nginx on port 8080, proxying `/api/` to the
Compose `backend` service.

## Vercel deployment

`frontend/vercel.json` configures the Vercel deployment of this SPA: framework
`vite`, `npm ci`, `npm run build`, output `dist/`, SPA fallback to
`/index.html`, baseline security/cache headers, and same-origin rewrites for
`/api/(.*)`, `/health` and `/health/(.*)` to
`https://supportpilot-ai-backend.vercel.app`. In Vercel set the project
**Root Directory** to `frontend` (production project `supportpilot-ai`, live at
<https://supportpilotapp.vercel.app>).

No `VITE_API_BASE_URL` is required for this same-origin deployment: browser
requests stay on the frontend origin and are proxied to the FastAPI backend, so
the HttpOnly refresh cookie remains first-party.

For a separately hosted backend instead, set `VITE_API_BASE_URL` (for example
`https://api.example.com`, no trailing slash) at build time for Preview and
Production; it is public and must never contain secrets. Add the exact frontend
origin(s) to backend `CORS_ORIGINS`; for cross-site refresh cookies also set
`COOKIE_SECURE=true` and `COOKIE_SAME_SITE=None`. External production
dependencies include a public HTTPS FastAPI backend with Neon PostgreSQL
(migrated with `alembic upgrade head`), a configured AI provider (Gemini in the
current public deployment), SMTP for customer OTP registration, and optionally
n8n/Redis. See the root
[Deployment Guide](../docs/DEPLOYMENT.md#public-production-deployment-vercel--neon--gemini)
for the complete procedure.

## Tests

See [TESTING.md](TESTING.md) for full details. Quick reference:

```bash
npm test                 # service-level node:test suite
npm run test:components  # Vitest + jsdom + React Testing Library
npm run test:all         # both suites
npm run build            # TypeScript check + production Vite build
npm audit                # dependency audit
npm audit --omit=dev     # production dependency audit
```

## Related documentation

- [Root README](../README.md) — project overview, architecture and setup.
- [Deployment Guide](../docs/DEPLOYMENT.md) — production deployment and proxy
  configuration.
- [Release Checklist](../docs/RELEASE_CHECKLIST.md) — verification evidence,
  troubleshooting and operator handover.
