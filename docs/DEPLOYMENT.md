# Deployment Guide

Two supported topologies:

**(A) Docker Compose (same origin, recommended for self-hosting)**
`browser -> nginx frontend :8080 -> /api proxy -> FastAPI :8000 -> PostgreSQL`

**(B) Separately deployed frontend and backend**
`browser -> static frontend (VITE_API_BASE_URL=https://api.example.com) -> FastAPI`
with `CORS_ORIGINS` containing the frontend origin.

In both cases terminate TLS at a reverse proxy in front of the stack.

## Docker Compose

`deploy/.env.example` is a **production-oriented** example (APP_ENV=production,
COOKIE_SECURE=true, explicit HTTPS CORS origin, trusted proxy CIDR). For a plain
HTTP localhost stack use `deploy/.env.development.example` instead.

```bash
cp deploy/.env.example deploy/.env     # fill placeholders; never commit it
docker compose --env-file deploy/.env up --build
# frontend: http://127.0.0.1:8080    backend: http://127.0.0.1:8000
```

Startup sequence: `db` becomes healthy -> the one-shot `migrate` service runs
`alembic upgrade head` -> the backend starts -> the frontend starts. A failed
migration prevents the backend from starting. `/health/ready` additionally
returns 503 until the database revision matches the shipped head (production
only), while `/health/live` stays independent.

PostgreSQL and Redis are not published; only the frontend and backend bind to
`127.0.0.1`. Optional shared rate-limit store:

```bash
docker compose --env-file deploy/.env --profile shared-rate-limit up -d redis
# then set RATE_LIMIT_STORAGE_URI=redis://redis:6379/0 in deploy/.env and restart backend
```

### First-run database

The `migrate` service applies the baseline automatically on `up`. To run it
explicitly:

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

## Manual deployment

Backend:

```bash
cd backend
pip install -r requirements.txt
export APP_ENV=production DATABASE_URL=postgresql+psycopg2://... JWT_SECRET=... ...
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

Increase `--workers` only when `RATE_LIMIT_STORAGE_URI` points at Redis.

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

Signing out (or session expiry) clears every SupportPilot conversation key from
browser `localStorage`; unrelated application keys are untouched. No server-side
conversation data is created or deleted by this cleanup.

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

## Known limitations

- No automatic deployment, TLS provisioning or backup scheduling is included;
  those remain operator actions.
- The compose stack is production-like for local use; a real deployment needs
  a TLS proxy, off-host backups and a pinned image registry strategy.
