# Authentication security model (Step 5.5 remediation)

This document records the session/token semantics implemented after the
independent M1–M3 security audit. It is the reference for deployment and future
changes.

## Session model

A `RefreshTokenFamily` is an authentication **session**, not just a token chain:

| Column | Meaning |
|---|---|
| `sid` | Opaque session id (UUID hex). Embedded in access tokens as `sid`. |
| `company_id` | The **one** active company context for this session. |
| `revoked_at` | Set when the session is revoked (logout, replay, invalid context). |

An access token carries `sub`, `type`, `iat`, `exp`, `jti`, `iss`, `aud`, plus:

* `cid` — company context
* `sid` — session identifier

Every authenticated request (`get_auth_context`) performs all of the following,
and fails closed (**401**) if any check cannot be completed:

1. HS256 signature, expiry, required claims, issuer and audience.
2. The token `jti` **must** exist in `access_token_records`.
3. The `jti` record must not be revoked.
4. `sid` must identify a live (non-revoked) session.
5. The session `user_id` must equal `sub`.
6. The session `company_id` must equal `cid`.
7. The user must be active, the membership active, and the company active
   (company/membership failures return **403**).

There is no crypto-only fallback in authenticated request paths. The separate
`verify_token_signature()` helper is used only for internal minting/registration,
idempotent logout and unit tests.

## Refresh lifecycle

`POST /api/auth/refresh` (cookie-authenticated):

1. Validates Origin (required; see CSRF below).
2. Loads the refresh token row and its session.
3. Rejects and revokes sessions with missing `sid`/`company_id`, revoked state,
   expiry, wrong token type, or replay.
4. **Before rotating**, re-validates the user, membership and company using the
   session's persisted `company_id`.
5. Atomically revokes the presented token and creates the replacement, registers
   the new access token, and commits **once**.
6. If context validation fails, the session is revoked and no replacement token
   is persisted (no orphaned/unreachable token).
7. If rotation fails mid-transaction, the transaction is rolled back and the
   presented token remains usable (client may retry).

After login → switch to Company B → refresh, the access token is **Company B**.
This is regression-tested, including reversed membership insertion order.

## Company switching

`POST /api/auth/switch-company` validates the target membership and the
target company's access code (the same second credential as login; failures
return `X-Company-Auth-Code`), then atomically:

* updates the session `company_id`;
* revokes all access-token registry rows for that session;
* issues a new access token with the new `cid` and the same `sid`.

Consequence: **one active company context per session**. Access tokens issued
before the switch can no longer authenticate under that session. Other sessions
(other devices) keep their own company context until they switch or log out.

Company at login: selected by the company access code among the user's active
memberships and persisted on the new session. Legacy users whose companies have
no configured code yet keep the oldest active membership
(`ORDER BY membership.id`). Refresh never re-derives a company implicitly.

## Cookies

| Setting | Development | Production |
|---|---|---|
| Name | `refresh_token` | `__Host-refresh_token` |
| `HttpOnly` | true | true |
| `Secure` | configurable (`COOKIE_SECURE`) | **required** (startup fails otherwise) |
| `SameSite` | `Lax` (configurable) | `Lax` recommended; `None` requires `Secure` |
| `Path` | `/` | `/` (required by `__Host-`) |
| `Domain` | unset (host-only) | unset |
| `Max-Age` | refresh TTL (604800s) | refresh TTL |

Cookie clearing uses exactly the same name/path/Secure/SameSite attributes plus
`Max-Age=0`. Changing `APP_ENV` or cookie settings between set and clear can
orphan the old cookie, so treat it as a deployment-level change.

`APP_ENV=production` refuses to start if `COOKIE_SECURE=false`, the JWT secret is
missing/too short, or `SameSite=None` is used without `Secure`.

## CSRF / Origin policy

* `/api/auth/refresh` is cookie-authenticated: an `Origin` header is **required**
  and must exactly match `CORS_ORIGINS`.
* `/api/auth/login`, `/logout`, `/switch-company` are bearer/credential based:
  an `Origin`, if present, is validated and must match; a missing Origin is
  allowed for non-browser clients.
* Missing Origin on refresh, `null`, malformed and disallowed origins are all
  rejected (403). CORS is not treated as CSRF protection.

Non-browser refresh clients must send an allowed `Origin` header.

## Rate limiting

* One shared limiter (`app.limiter.limiter`) is used by auth and support routes.
* Sensitive endpoints (`login`, `refresh`, `logout`, `switch-company`) use
  `AUTH_RATE_LIMIT_PER_MINUTE` (default 5/min/IP per endpoint).
* `/api/auth/me` uses `AUTHENTICATED_RATE_LIMIT_PER_MINUTE` (default 120/min/IP).
* Login also applies a secondary per-account in-memory throttle
  (`LOGIN_ACCOUNT_RATE_LIMIT_PER_MINUTE`, default 10/min). It does not reveal
  whether an account exists (all attempts are throttled identically).
* Storage is in-memory per process by default. Multi-worker/container
  deployments must set `RATE_LIMIT_STORAGE_URI` (e.g. a self-hosted Redis) so
  limits are shared. In-memory storage is not presented as distributed.
* `TRUST_PROXY_HEADERS` only when the API is behind a trusted proxy that
  authenticates/restricts the peer and safely handles `X-Forwarded-For`.
  `TRUSTED_PROXY_IPS` must list that proxy's IP/CIDR; forwarded entries from
  other peers are ignored and the chain is resolved right-to-left.
* The Compose topology is same-origin behind the bundled nginx proxy on the
  private Docker network, so `docker-compose.yml` defaults
  `TRUST_PROXY_HEADERS=true` and `TRUSTED_PROXY_IPS=172.16.0.0/12`. The
  resolver walks `X-Forwarded-For` right-to-left and skips trusted hops, so
  distinctly forwarded client addresses get separate auth buckets. Browsers
  on the Docker host can still share one bucket: published-port NAT may make
  nginx see the bridge gateway address, which is itself trusted, so the key
  falls back to the nginx container address. Operators exposing the backend
  directly must leave proxy trust disabled.
* Customer auth routes use the same limiter with per-route scopes
  (`key_style="url"`), so login and registration do not consume each other's
  buckets; resend cooldowns and per-email send caps are enforced in addition
  to the IP limit.

## Logout

Logout is a **full-user logout**: it revokes every refresh session/family and all
access-token records for the user in a single transaction, then clears the
cookie. It is idempotent (a second logout with an already-revoked token succeeds).
Atomic rollback is tested: if revocation fails, nothing is committed and the
session remains usable.

Customer logout is session-scoped and revokes the session identified by the
HttpOnly refresh cookie and/or the bearer access token (verified signature,
`ptype=customer`, registered `jti` and `csid` matching the session). Unknown,
expired or missing credentials still return success and clear the cookie
without disclosing whether a session existed. See
`backend/docs/CUSTOMER_PLATFORM.md` for the customer auth error codes, OTP
recovery flow and frontend session-restoration marker.

## JWT configuration

* `JWT_SECRET` is required and must be at least 32 characters in production.
* `iss`/`aud` are issued and validated (`JWT_ISSUER` / `JWT_AUDIENCE`).
* Only HS256 is accepted; `none` and asymmetric algorithms are rejected.
* `python-jose` must be `>=3.5.0` (CVE-2024-33663 / CVE-2024-33664 fixed in
  3.4.0; 3.4.0 still pins a vulnerable `pyasn1`).
* Missing/weak configuration in development returns **503** from auth endpoints
  instead of an internal **500**; production refuses to start.

## Company membership, onboarding and invitations

A company is not a user. Access is determined exclusively by an active
`CompanyMembership(user_id, company_id, role, status)` row; a user may belong
to multiple companies and keep separate role and context per company. The
verified session pins one company context, and switching companies validates
the target membership and revokes prior access tokens for that session.

Onboarding rules:

* The schema migration creates no users or companies. The first company and
  owner are created only by the documented operator bootstrap in
  `docs/DEPLOYMENT.md`, which refuses to run when any user already exists.
  There is no public signup endpoint and no in-app platform-admin company
  creation flow.
* Owners/admins create access invitations in `company_access_invitations`
  (`POST /api/invitations`). Each invitation is bound to one company, one
  normalized target email and one role. Owner can invite `admin`, `agent`,
  `analyst`; admin can invite `agent`, `analyst`. Nobody can invite
  themselves, and an existing active member is rejected.
* The raw token is 32 random bytes (`secrets.token_urlsafe(32)`) returned
  **once** to the creating owner/admin. Only its SHA-256 digest is stored;
  tokens are never logged and are sent in JSON bodies to public endpoints
  (not URL paths) so access logs never record them.
* Tokens expire after `INVITATION_TTL_HOURS` (default 168 hours, bounded
  1-720), are **single-use**, and can be revoked by an owner/admin
  (`DELETE /api/invitations/{id}`, only while `pending`). A second use after
  acceptance, expiry or revocation fails with `404`; inspect, register and
  accept public endpoints are rate-limited.
* A new user registers only through a valid invitation bound to that email
  (`POST /api/invitations/register`), which creates the user and the active
  membership in one transaction and marks the invitation accepted. An existing
  account accepts the invitation after sign-in
  (`POST /api/invitations/accept`); the signed-in email must equal the
  invitation email (`403` otherwise).
* Invitation listing/creation/revocation requires owner/admin and is scoped to
  the current company; cross-company invitation ids return `404`.

Removing/suspending a membership (`DELETE /api/company/members/{id}` or status
change) immediately blocks that company through the per-request membership
check; the user's existing sessions still fail closed on the next request for
that company because the membership is no longer active.

### Company access codes

Staff sign-in requires the employee email, password and the company-specific
access code. Rules:

* Only an Argon2id hash is stored (`companies.access_code_hash`). The plaintext
  code is never stored, logged, returned by an API or written to audit
  metadata; the company profile exposes only `access_code_configured`.
* The code is validated against the companies of the user's **active**
  memberships only. A code for a company the employee does not belong to never
  authenticates them, and an employee active in several companies gets the
  company whose code matched.
* Owners rotate the code through `PUT /api/company/access-code`; admins,
  agents and analysts are rejected. Rotation is audited without the code.
* Rate limiting and the per-account login throttle apply to every failed
  attempt, including wrong codes.
* Transitional bootstrap: a company that has not configured a code yet can
  still be entered by its members without one. Once any company of that user
  has a code, a missing code is rejected (`company_access_code_required`).
  Invalid codes return `company_access_code_invalid` with the safe message
  `Invalid company access code.` via `X-Company-Auth-Code`.

## Profile, password and avatar security

`GET/PATCH /api/profile`, `POST /api/profile/password` and
`GET/POST/DELETE /api/profile/avatar` operate only on the user identified by
the verified access token; no user or company id is accepted from the browser.

* `display_name` is validated (trimmed, 1-120 chars, control characters
  rejected). The frontend never derives a name from the email prefix.
* Email change is not supported in this release because no verification-email
  delivery exists; account email changes remain an operator task.
* Password change requires the current password, stores a new Argon2id hash,
  revokes all refresh sessions and access tokens for the user (including the
  current session) and clears the refresh cookie. Login throttling and generic
  errors are preserved.
* Avatars accept only PNG, JPEG or WebP up to 1 MiB. The declared content type
  is checked **and** the magic bytes must match; files are stored in the user
  row and served back only through the authenticated
  `GET /api/profile/avatar` endpoint with `Cache-Control: private, no-store`,
  `X-Content-Type-Options: nosniff` and a content type from the validated
  allow-list. Each user can only read/replace/remove their own avatar.

## Server-side conversations and memory

`/api/conversations/*` and `/api/memory/*` are scoped by the JWT-derived
`(company_id, user_id)` pair; a conversation id belonging to another user or
company returns `404` (including on rename/delete). Messages belong to one
conversation and are deleted with it (`ON DELETE`/ORM cascade).

* Conversation context supplied to the LLM is bounded by
  `LLM_CONTEXT_MESSAGES` and `LLM_MAX_CONTEXT_CHARS`; only the owning user's
  conversation history for the active company is eligible.
* Long-term user memory is explicit, per `(company_id, user_id, key)`, bounded
  in size, never shared across users or companies, and individually deletable
  from Profile & Memory. Memory is prepended to the system prompt as untrusted
  facts and is separate from company knowledge-base RAG retrieval.
Web-search privacy (optional SearXNG provider): explicit `/web` queries are
checked before any provider call for email addresses, order/customer/invoice
identifiers, long numeric ids and the authenticated company or display name.
The web-search service repeats the public-query validation before contacting
the provider. Blocked or failed searches return honest statuses
(`web_search_private_blocked` / `web_search_failed`) and never send
tenant/private data to the public search provider.

`POST /api/invitations/inspect|register|accept` use the stricter auth rate
limit; `/api/invitations`, `/api/conversations/*`, `/api/memory/*` and
`/api/profile/*` use the authenticated rate limit.

## Existing database upgrade (operator action, not automatic)

The session-binding columns (`refresh_token_families.sid`,
`refresh_token_families.company_id`, `access_token_records.session_id`) and
the later conversation-memory, profile-field and invitation tables are applied
by the linear Alembic revision chain (`db205ce4fdf1` -> `a1b2c3d4e5f6` ->
`b2c3d4e5f6a7` -> `c3d4e5f6a7b8`). Existing databases are adopted with the
documented procedure (backup first):

```
alembic stamp head    # once, for databases created before Alembic
alembic upgrade head  # fresh databases
```

See `DATABASE_MIGRATIONS.md`. The former ad-hoc SQLite helper
(`app/auth_migrations.py`) was removed so Alembic is the single schema
evolution mechanism.

Sessions created before the upgrade have no `sid`/`company_id`; they fail closed
and require re-login after the columns exist.

## Cross-domain deployment requirements

* The refresh cookie is **host-only** (no `Domain` attribute). The frontend and
  the auth API must therefore share the same host, or the deployment must
  terminate both behind one origin. Do not broaden the cookie to a parent
  domain without a new threat-model review (it would also forbid the `__Host-`
  prefix).
* Any browser origin that calls the API must be listed exactly in
  `CORS_ORIGINS` (scheme + host + port). The same list is the CSRF Origin
  allow-list.
* Cross-site cookie delivery (`SameSite=None`) requires `Secure` and HTTPS and
  is rarely appropriate for this architecture; the default is `SameSite=Lax`.
* Serve production over HTTPS. `APP_ENV=production` refuses to start with
  `COOKIE_SECURE=false`.

## Legacy support-context tenant selection

`POST /api/support/context` predates the session/JWT model and is protected by
`X-API-Key` for server-to-server use. Its tenant resolution is fail-closed:

* a known `order_id` (or, failing that, `customer_id`) selects the owning tenant;
* an **unknown** client-supplied identifier returns `400` and never falls back
  to the first company;
* when neither identifier is supplied, the request is only accepted if exactly
  one active company exists; with multiple tenants it returns `400` and asks for
  a customer/order identifier.

This endpoint should eventually be replaced by tenant-scoped authentication
rather than an API key plus business identifiers.

## Security event logging

Structured `auth.*` events (no passwords, raw tokens, cookies or API keys) are
emitted for failed/successful login, refresh replay, invalid refresh/session
context, context rejection on authenticated requests, company switching,
revocation failures and logout. Tests assert sensitive values never appear in
logs.

## Dependency audit and residual risk

`python-jose` is constrained to `>=3.5.0,<4.0.0`; the verified environment uses
3.5.0. 3.4.0 resolves an old `pyasn1` (0.4.8) with multiple advisories, so it is
excluded. `pip-audit` (run against `requirements.txt`) additionally reports:

| Advisory | Package | Status |
|---|---|---|
| PYSEC-2026-4298 (CVE-2024-33663 incomplete fix) | python-jose ≤3.5.0 | **Not exploitable here / no fixed release.** Requires accepting a caller/asymmetric key as an HMAC secret. This service uses only a server-side symmetric `JWT_SECRET`, pins `alg` to HS256 before decoding, and passes `algorithms=["HS256"]` to the library. Track upstream for a fixed release. |
| PYSEC-2026-1325 (Minerva) | ecdsa (transitive) | **Not applicable.** Affects ECDSA signing/key generation; this service only verifies HS256 and never uses ECDSA. Upstream considers side channels out of scope. |
| PYSEC-2026-1845 | pytest <9.0.3 | **Remediated.** `requirements.txt` now pins `pytest>=9.0.3`; dev tooling only, never shipped. |

No paid services or hosted dependencies are required by any control in this
document.

## Test database isolation

`tests/conftest.py` forces `APP_ENV=test` and an absolute `DATABASE_URL` under a
disposable `supportpilot_pytest_*` temp directory before the app imports.
`tests/db_utils.py` refuses every `drop_all`/`create_all` unless the engine is a
SQLite file with the test prefix inside that temp root, outside the repository.
Regression tests assert this contract and that `backend/support.db`,
`test_verification.db` and the root `support.db` are never targeted.
