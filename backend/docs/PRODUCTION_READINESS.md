# Production Readiness (Phase 10)

SupportPilot is prepared for a self-hosted production deployment while keeping
the existing SQLite development workflow intact.

Status labels used below:

- **[Tested]** implemented and covered by automated tests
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
       -> Ollama (optional local embeddings)
```

FastAPI remains the security and tenant authority. n8n executes automation at
the existing boundary; the browser never receives n8n/Ollama URLs or secrets.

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
| `RATE_LIMIT_STORAGE_URI` | Required for multi-worker/production limits (e.g. `redis://...`) |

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
- Error responses use generic details; internal exception text is not returned.

## Rate limiting

slowapi limits use `RATE_LIMIT_STORAGE_URI` when configured. The in-memory store
is per-process and does **not** protect multi-worker deployments; production
should use Redis (the compose file provides an optional `shared-rate-limit`
profile). Auth endpoints, authenticated endpoints and expensive agent/automation
paths have separate bounded limits. Trusted client IP extraction is spoof-proof
(see above). Startup logs a production warning when no shared store is set.
**[Not live-verified]** Redis-backed limiting in this environment.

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

## Browser data & logout

Customer conversations are stored in browser `localStorage` per company. When
authentication ends (logout, expiry or failed refresh) the frontend removes
every SupportPilot conversation key for all companies (plus the legacy key) and
never touches unrelated application storage, so a shared device cannot show a
previous user's chats. Conversation persistence during an active session and
the manual "Clear all" remain unchanged. This is browser-side cleanup, not
server-side conversation storage.

## Backup

See `BACKUP_AND_RECOVERY.md`. SQLite backups use the online backup API and are
integrity-checked; restores require explicit confirmation.

## Deployment & CI

See `docs/DEPLOYMENT.md` at the repository root. CI (`.github/workflows/ci.yml`)
runs tests and the production build only; it never deploys.

## n8n / Ollama readiness

Preserve the existing boundaries: n8n is called server-side with a header-auth
secret; Ollama is reached via server-side `OLLAMA_BASE_URL` with bounded
timeouts. Operator verification checklist:

- [ ] n8n workflow `AI Customer Support Agent - v1` imported and webhook path
      `support` reachable from the backend host.
- [ ] Header Auth credential matches `N8N_WEBHOOK_HEADER_NAME`/`N8N_WEBHOOK_SECRET`.
- [ ] `POST /api/integrations/n8n_support/test` returns connected.
- [ ] Ollama running with the configured embedding model (`ollama pull ...`).
- [ ] `POST /api/integrations/ollama_local/test` returns connected.
- [ ] Outbound webhook host allow-listed and `POST .../outbound_webhook/test`
      succeeds against the real destination.

## Verification checklist

- [ ] `APP_ENV=production` starts only with validated configuration.
- [ ] `curl -i https://host/health/live` -> 200; `/health/ready` -> 200.
- [ ] `X-Request-ID` present in responses.
- [ ] Logs are JSON and contain no secrets.
- [ ] Login/refresh/logout work over HTTPS with `__Host-` cookie.
- [ ] Rate limits return 429 under load; Redis configured for multi-worker.
- [ ] `alembic current` shows the baseline and backups restore into a scratch DB.
- [ ] CI is green on the repository.

## Known limitations

- Multi-process deployments require Redis for meaningful rate limiting.
- SQLite is single-host and serializes writes; use PostgreSQL for real scale.
- No automated backup scheduler or WAL/PITR archive is shipped.
- No metrics/tracing backend (Prometheus/OpenTelemetry) is included; structured
  logs and health endpoints are the foundation.
- PostgreSQL and Docker runs are validated only where the local environment
  provides them (see the final Phase 10 report).
- n8n/Ollama/outbound webhook connectivity depends on the operator's live
  services and is not verifiable in CI.
