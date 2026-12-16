# Backend-to-n8n execution boundary

This document records how SupportPilot invokes the internal n8n support
workflow after Step 5.7. It is the deployment reference for the boundary.

## Request flow

```
Browser
  -> FastAPI POST /api/support/message        (JWT access token required)
     -> verifies session + company context   (app.auth_routes.get_auth_context)
     -> n8n webhook                         (backend-only URL + header auth)
        -> FastAPI POST /api/support/context (X-API-Key, internal caller)
           -> company-scoped customer/order/product/FAQ lookup
        -> AI response
  <- FastAPI gateway response
```

The browser never receives the n8n URL or any n8n credential. The frontend
only knows `VITE_API_BASE_URL`.

> Phase 6 coexistence: the new AI Agent Platform (`/api/agents/*`) is
> orchestrated locally by FastAPI and does not call n8n. This legacy
> `/api/support/message` gateway and the existing n8n workflow remain unchanged
> for backward compatibility. See `AGENT_PLATFORM.md`.

## Backend configuration

Set these in `backend/.env` (never commit real values):

| Variable | Meaning |
|---|---|
| `N8N_WEBHOOK_URL` | Internal n8n webhook URL. Backend-only. |
| `N8N_WEBHOOK_SECRET` | Shared secret sent to n8n in the webhook auth header. |
| `N8N_WEBHOOK_HEADER_NAME` | Header name; default `X-SupportPilot-Webhook-Secret`. Must match the n8n credential. |
| `N8N_TIMEOUT_SECONDS` | Upstream timeout (default 45). |

`APP_ENV=production` refuses to start when the n8n URL is configured but the
webhook secret is missing. In development the gateway returns `503` instead.

## n8n configuration

1. Create a **Header Auth** credential in n8n, for example
   `SupportPilot Backend Webhook Auth`:
   * Header name: `X-SupportPilot-Webhook-Secret`
   * Header value: the same value as `N8N_WEBHOOK_SECRET`.
2. Open the `Webhook` node in `n8n/workflow.json` and attach that credential.
   The exported workflow intentionally contains no credential id or secret; it
   is configured as `authentication: headerAuth` and fails closed until the
   operator attaches the credential.
3. The `Backend Context Retrieval` node uses a separate Header Auth credential
   (`Header Auth account`) that sends the backend `X-API-Key`. Keep it
   backend-only and rotate it independently.

## Network requirements

* Do not publish n8n on a public interface. Bind it to loopback or a private
  Docker network (for example `127.0.0.1:5678:5678`), because n8n's editor and
  other workflows share the same instance.
* Use TLS between FastAPI and n8n when they are not on the same trusted host.
* Never put `N8N_WEBHOOK_URL`, `N8N_WEBHOOK_SECRET` or `API_KEY` in Vite
  environment variables (`VITE_*` values are embedded in the browser bundle).

## Verification

The boundary rejects any non-2xx upstream response (including redirects;
redirects are never followed), maps failures to safe errors, and writes only
request ids/error classes to logs without URLs or secrets. Local Phase 3 live
verification runs `python scripts/run_live_integration_tests.py -q`: it starts
a fresh disposable local n8n container with an isolated test workflow, checks
trusted-context forwarding and header-secret rejection, and exercises a
missing-path error plus a real socket timeout without secret leakage. It does
not modify existing n8n containers/workflows. Real deployed n8n workflow
configuration remains an operator check.

## Rotation

Rotate the webhook secret by updating `N8N_WEBHOOK_SECRET` in the backend and
the n8n Header Auth credential together. In-flight requests fail closed during
the change window.

## Residual risks (documented, not silently accepted)

* The webhook uses a static shared-secret header. It authenticates the backend
  but does not provide per-request HMAC replay protection. Keep n8n on a
  private network and rotate the secret if it may have leaked.
* `/api/support/context` remains API-key based for the n8n callback (legacy
  boundary). It now requires the tenant to be consistent with any supplied
  `company_id` and with verified customer/order ownership.
* n8n `Manual Test Trigger` can still execute the workflow from inside n8n by
  an operator; that is an n8n-operator capability, not an external entry point.
