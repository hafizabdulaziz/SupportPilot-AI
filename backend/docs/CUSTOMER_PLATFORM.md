# Customer Platform (five-company discovery and support)

SupportPilot has two independent identity systems:

| Identity | Table | Used for |
|---|---|---|
| Company staff | `users` + `company_memberships` | The existing company workspace (owner/admin/agent/analyst) |
| Customer | `customer_accounts` | The customer portal: discovery, company relationships, support |

A customer is **never** given a `CompanyMembership`. Customer tokens carry
`ptype=customer` and a customer session id; they are not registered in the
staff token registry, so staff endpoints reject them. Staff tokens lack the
customer principal claim and are rejected by the customer dependency.

## Customer authentication

- Registration: `POST /api/customer/auth/register` creates an **inactive**
  account and emails a six-digit code. If SMTP is not configured the request
  returns `503` and the account is rolled back.
- OTP codes are generated with `secrets`, stored only as Argon2id hashes,
  expire (`CUSTOMER_OTP_TTL_MINUTES`), are single-use, limited to
  `CUSTOMER_OTP_MAX_ATTEMPTS` wrong attempts, with a resend cooldown
  (`CUSTOMER_OTP_RESEND_COOLDOWN_SECONDS`) and hourly cap
  (`CUSTOMER_OTP_MAX_SENDS_PER_HOUR`).
- `POST /api/customer/auth/verify-email` activates the account and starts a
  session. `POST /api/customer/auth/login` is email + password only (no OTP).
  An unverified login returns `403` with code `verification_required`; the
  frontend moves the customer to the verification screen for recovery.
- Persisted greeting state: `customer_accounts.returning_customer` defaults to
  `false`. The auto sign-in after email verification leaves it `false`, so the
  first portal greeting is `Welcome, {name}`. A later successful password
  sign-in sets `returning_customer = true` in the same database commit that
  creates the customer session, so the greeting becomes `Welcome back, {name}`
  only after that sign-in actually succeeds. The flag is returned by
  `GET /api/customer/auth/me` and survives refresh, session restoration, logout
  and re-login. It is backend state, not `localStorage` or account-age
  guessing.
- Profile and settings are backend-backed and self-service: `PATCH
  /api/customer/auth/me` updates only the signed-in customer's own editable
  `full_name` and `theme_preference` (`dark` or `light`). Email is the
  login/verification identity and is read-only; an empty update returns `400`
  and an unknown theme returns `422`. `GET /api/customer/auth/me` also reports
  the verified email flag, account status, creation date and `identity`
  (`customer`), so the Profile screen displays read-only email, verification
  status, status, identity and creation date. The frontend applies the stored
  theme after authentication and persists header/profile theme toggles through
  this endpoint, reverting the UI and showing an error if the request fails.
- Profile avatar: `GET /api/customer/auth/avatar` serves the stored image only
  to the authenticated owner (404 when absent); `POST
  /api/customer/auth/avatar` validates MIME declaration, size (1 MiB max) and
  image magic bytes (`PNG`, `JPEG`, `WebP`) before persisting;
  `DELETE /api/customer/auth/avatar` clears it. Bytes are stored in additive
  columns on the customer's external PostgreSQL row
  (`avatar_data`, `avatar_content_type`, `avatar_updated_at`), so they survive
  container restarts/redeploys. The UI shows initials as fallback and supports
  upload, replace, remove and preview. `AvatarStorage` is a swappable interface
  if object storage is provisioned later; no paid bucket is required for
  persistence.
- Sessions and safe account activity: `GET /api/customer/auth/sessions` lists
  the signed-in customer's own persisted session rows (with a current-session
  marker and safe metadata, never tokens); `DELETE
  /api/customer/auth/sessions/{id}` revokes one owned session and `POST
  /api/customer/auth/sessions/revoke-others` revokes all others while keeping
  the current session. `GET /api/customer/auth/activity` returns a bounded,
  safe event list derived from persisted account/session rows (account
  created/verified, sign-ins, session revocations, profile/password/avatar
  changes) with no IP addresses, user agents, tokens or passwords stored or
  returned; there is no separate activity table.
- Password change: `POST /api/customer/auth/change-password` verifies the
  current password using the existing Argon2id hash, requires a new password
  of 8-1024 characters that differs from the current one, re-hashes and
  commits it, then revokes every other active customer session while keeping
  the current session valid. A wrong current password returns `400` (not
  `401`, so the client does not treat it as an expired access token). There is
  no self-service account deletion.
- Access tokens live in memory; the refresh token is an HttpOnly cookie with
  rotation and reuse detection (`customer_refresh_tokens`). Replaying a rotated
  token revokes the whole session. Refresh rotation also rejects accounts that
  are inactive or not email-verified, and logout revokes the session identified
  by the refresh cookie and/or the bearer access token before clearing the
  cookie (idempotent, non-disclosing).
- Duplicate registration is race-safe: the unique email constraint is the
  authority, and concurrent inserts return a safe `409` (`account_exists` or
  `verification_pending`) instead of `500`. Pending registrations can be
  recovered directly into the verification screen from the login or signup
  form.
- Registration, verification, resend, login and logout validate an `Origin`
  header when present (must match `CORS_ORIGINS`). Refresh requires `Origin`.

### Auth error contract and recovery

Customer auth errors keep the existing JSON `{"detail": "..."}` body and add
machine-readable metadata where useful (exposed through CORS):

| Header | Meaning |
|---|---|
| `X-Customer-Auth-Code` | Safe code such as `invalid_credentials`, `verification_required`, `verification_pending`, `account_exists`, `otp_invalid`, `otp_expired`, `otp_attempts_exceeded`, `resend_cooldown`, `resend_limit`, `email_unavailable`, `registration_unavailable`, `verification_unavailable` |
| `Retry-After` | Seconds until another code may be requested (cooldown/rate-limit responses) |

Registration, verification, resend and login responses include
`resend_cooldown_seconds` so the UI can disable resend with a visible countdown.
Pending-recovery responses (`409 verification_pending`, `403
verification_required`) also include `Retry-After` when a code was sent recently,
so the verification screen starts its countdown immediately instead of
prompting an avoidable `429`. Exhausting the OTP attempt limit keeps the code
row present (still subject to resend cooldown) and reports
`otp_attempts_exceeded` on subsequent attempts until a new code is issued.
Unexpected database/session failures during registration, verification, resend,
login, refresh or logout roll back the transaction and return a safe `503`
without internal error details.

### Session lifecycle and logout

- On app open the frontend attempts a cookie refresh. A valid persistent
  HttpOnly refresh cookie restores the session; an expired, revoked or
  unverified session stays on the entry screen and protected APIs still
  enforce backend authentication.
- Logout clears local state and the refresh cookie. If the server logout call
  fails (for example offline), a non-secret local marker
  (`supportpilot.customer.logged-out`) is kept so the surviving cookie cannot
  silently restore the session on reopen; the app retries revocation once on
  next open and stays signed out until the customer signs in again.
- Login and registration have independent per-route rate-limit buckets. In
  Compose the backend trusts the private Docker network proxy
  (`TRUST_PROXY_HEADERS=true`, `TRUSTED_PROXY_IPS=172.16.0.0/12`) and resolves
  `X-Forwarded-For` right-to-left, skipping trusted proxy hops. Deployments
  where nginx receives distinct client addresses get a bucket per client.
  Browsers running on the Docker host can share one bucket: published-port NAT
  may present the bridge gateway address to nginx, and because that address is
  trusted too, resolution falls back to the nginx container address.

### SMTP configuration

Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM_EMAIL` and, when required,
`SMTP_USERNAME`/`SMTP_PASSWORD`, plus `SMTP_USE_TLS` or `SMTP_USE_SSL`. There is
no paid email provider. Every outbound customer email uses the fixed display
name `SupportPilot` (`From: SupportPilot <SMTP_FROM_EMAIL>`); the configured
sender address is preserved.

Operator setup for a real SMTP provider:

1. Use an SMTP-capable mail provider or your own mail server (this project
   selects none and buys nothing). Create a sending identity/credential.
2. Verify the sender domain/address with that provider if it requires it.
3. Put the values in the git-ignored environment file (`backend/.env` for a
   local run, `deploy/.env` for Compose) - never in the repository.
4. Choose TLS correctly: STARTTLS is usually port 587 (`SMTP_USE_TLS=true`,
   `SMTP_USE_SSL=false`); implicit TLS is usually port 465
   (`SMTP_USE_SSL=true`). `SMTP_USE_SSL` takes precedence if both are set.
5. Start the backend, register a customer and confirm the OTP email arrives.
   Registration returns an honest `503` when SMTP is unconfigured or rejects
   the message synchronously. A successful log line is
   `email.delivery.accepted`: it means the SMTP server accepted the message for
   delivery, not that the recipient's mailbox accepted it. Asynchronous bounces
   (for example a non-existent recipient address, or a full mailbox) are sent
   to the sender mailbox; check the recipient address and bounce notices if no
   email appears. Failed synchronous sends log `email.delivery.failed` with the
   exception type and SMTP response code only; no credentials, recipient
   address, upstream body or OTP values are logged.

### Local email testing with Mailpit

Mailpit is an optional Compose profile for development only:

```bash
docker compose --env-file deploy/.env --profile mail-testing up -d mailpit
```

Web UI <http://127.0.0.1:8025>, SMTP on `127.0.0.1:1025` (or `mailpit:1025`
from the backend container). Set `SMTP_HOST=mailpit`, `SMTP_PORT=1025`,
`SMTP_FROM_EMAIL=supportpilot@example.test`, `SMTP_USE_TLS=false` and register a
customer; the OTP email appears in the Mailpit inbox. Stop it with
`docker compose --env-file deploy/.env --profile mail-testing stop mailpit`.
It is never part of the production stack and holds no persistent data.

## Data model

- `customer_accounts` - global customer identity, including persisted
  `returning_customer` (default `false`; existing rows backfilled to `true` by
  migration `c1d2e3f4a5b6`), `theme_preference` (default `dark`), and
  persisted avatar fields (`avatar_data`, `avatar_content_type`,
  `avatar_updated_at` via migration `e4f5a6b7c8d9`).
- `customer_company_relationships` - at most one row per customer/company pair
  with a company-specific `customer_code` (unique per company), an optional
  link to the company-scoped `customers` record and a persisted
  `code_verified_at` timestamp. Relationships are created only by intentional
  business actions (for example creating an order draft or an explicit support
  order/quotation request), never by browsing the directory, opening a company
  detail/support panel or asking general company questions.
- `customer_purchases` - purchased services for a company customer record.
- `companies` public profile columns (`tagline`, `description`, `industry`,
  `founded_year`, `about`, `mission`, `vision`, `support_email`, `support_phone`,
  `website`, `location`, `is_demo`) plus persisted owner columns
  `owner_name`, `owner_role` and `owner_bio` (additive migration
  `d2e3f4a5b6c7`; the five demo owners are seeded idempotently from
  `app/demo_catalogue.py` by `f5a6b7c8d9e0`, which only fills rows where all
  three fields are `NULL`, preserving custom owners). Owner values are returned
  by the company directory/detail APIs and injected into the company knowledge,
  support and discovery prompts from database rows; nothing is hardcoded in
  prompts, and a company without owner data is described honestly as having no
  owner recorded. Owners are distinct from staff, employees and customers.
- `company_services`, `company_packages`, `company_policies` - public catalogue.
  Services and packages include rich fields (full description, features,
  deliverables, duration, revisions, requirements, terms, pricing notes,
  quote-based flags, sort order). `company_testimonials` holds fictional demo
  testimonials.
- `customer_conversations` / `customer_conversation_messages` - one private
  general-support conversation per customer/company pair, unique on
  `(customer_account_id, company_id)` (migration `d3e4f5a6b7c8`), with an
  optional/nullable `relationship_id`. A conversation does not imply or create
  a relationship, and its history is isolated per account/company.
- `customer_orders`, `customer_order_items`, `customer_order_events` - order
  and quotation requests, server-resolved line items, manual quotation fields
  and the append-only status history.

Existing staff tables (`users`, `company_memberships`, `conversations`,
`support_faqs`, knowledge tables, ...) are unchanged in meaning.

## Customer codes and verification

A customer code (e.g. `WEB-1042`) is an identifier, **not** a password, and is
never disclosed by the platform: relationship list/detail responses and
verification responses omit the stored code (`CustomerRelationshipOut` and
`CustomerCodeVerifyResponse` expose only verification state/company id), the UI
never displays `Company customer code: ...` or prefills the expected value,
logs do not contain codes/OTP values, and the expected code is never placed in
AI model context.

Verification is backend-enforced and purchase-specific:

- General company support (owner, services, pricing, policies, browsing and
  opening the support drawer) works for any authenticated customer without a
  relationship or customer code, and never creates a relationship.
- Only intentional business actions (creating an order draft, explicit support
  order/quotation intents, or a verified code path) create or use a
  relationship.
- Purchase-specific support requires both a persisted relationship and
  `code_verified_at` set by backend verification. Before that, questions about
  the customer's own order/purchase/payment receive a deterministic
  verification request (and no order/purchase data in AI context); the UI shows
  the contextual verification form only in that state. Entering the correct
  customer-entered code in `POST .../verify-code` or the support request marks
  it verified; the value is never returned or sent to the model.
- Every lookup filters by the authenticated customer account **and** the
  company, so a code from company A never retrieves company B's records, and
  another customer's code returns the same generic `404` as a nonexistent one.
  The model's claims are never treated as proof of identity. Wrong codes leave
  the relationship unverified and create no relationship when none exists.

## APIs

| Area | Endpoints |
|---|---|
| Auth | `/api/customer/auth/{register,verify-email,resend-code,login,refresh,logout,me,change-password}` (`GET`/`PATCH /auth/me` for profile and theme) |
| Profile media | `GET`/`POST`/`DELETE /api/customer/auth/avatar` |
| Sessions | `GET /api/customer/auth/sessions`, `DELETE /api/customer/auth/sessions/{id}`, `POST /api/customer/auth/sessions/revoke-others` |
| Account activity | `GET /api/customer/auth/activity` |
| Directory | `GET /api/customer/companies`, `GET /api/customer/companies/{id}` (include persisted owner fields) |
| Discovery | `POST /api/customer/discovery` |
| Relationships | `GET /api/customer/relationships`, `GET /api/customer/relationships/{company_id}` |
| Codes | `POST /api/customer/companies/{id}/verify-code` |
| Purchases | `GET /api/customer/companies/{id}/purchases` |
| Support | `POST /api/customer/companies/{id}/support`, `POST .../support/stream`, `GET .../support/history` |
| Orders | `POST /api/customer/orders`, `GET /api/customer/orders`, `GET /api/customer/orders/{id}`, `POST /api/customer/orders/{id}/{confirm,cancel,accept-quotation}`, `PUT /api/customer/orders/{id}/requirements` |
| Staff orders | `GET /api/orders`, `GET /api/orders/{id}`, `POST /api/orders/{id}/{status,quotation}`, `PUT /api/orders/{id}/notes` |

Only demo/discoverable companies are exposed. The existing owner company is
not part of the customer directory.

## Discovery grounding

`app/discovery/service.py` ranks companies deterministically from persisted
service/package/profile/owner text. The bounded matched catalogue text
(including persisted `owner_name`, `owner_role`, `owner_bio` when present) and
recent conversation history are the only company information sent to the
model, which is instructed to quote the exact listed prices, attribute owners
only from that data and never invent services or owners. Recommendations
returned to the client come from the backend ranking, not from the model.
Responses include intent, model and latency metadata. If the model is
unavailable, times out or returns an invalid response, the endpoint still
returns the persisted catalogue matches with an honest deterministic answer
(`model: "rules"`) that states AI wording is temporarily unavailable and never
invents companies, prices, services or owners.

## Complete catalogue overviews

Broad catalogue questions - listing services, packages, prices, policies and
timelines, including Roman Urdu phrasings such as "saari services aur packages
ki prices batao" - are detected deterministically and answered directly from
the persisted company-scoped rows with `model: "rules"`. This avoids asking a
small local model to summarise a truncated retrieval context and silently drop
rows. The output is bounded at 7,200 characters: if a future catalogue is too
large it is first compacted (descriptions removed, shorter policy excerpts)
and then clipped with an explicit "Overview shortened" notice rather than
silently losing rows. Specific questions (for example "What is the revision
policy?" or "How much is the Business Website package?") still use bounded
retrieval plus the local model. Order, quotation and payment intents remain
deterministic and take precedence.

## Support streaming and bounded requests

`POST /api/customer/companies/{id}/support/stream` returns
`application/x-ndjson` events:

- `meta` - intent, model and verification state;
- `delta` - incremental answer text;
- `done` - final answer, order/action state and latency metadata;
- `error` - a safe error code and message.

General company Q&A uses a compact retrieval-grounded prompt (a bounded
~1600-character relevant catalogue context, including persisted owner details,
and at most two short history messages) with `llm_support_max_output_tokens`
(default 180), `llm_support_timeout_seconds` (default 70) and
`llm_stream_timeout_seconds` (default 70). The effective LLM timeout is the
maximum of the two timeout settings, so a valid streamed response is not cut
off before the portal's client deadlines. Order and quotation intents are
detected and answered deterministically by the backend, as are broad catalogue
overviews described above.

The provider is selected by `LLM_PROVIDER`: local Compose defaults to real
Ollama (`llama3.2:3b`) and public deployment uses `LLM_PROVIDER=gemini` with a
backend-only `GEMINI_API_KEY` (never returned, logged, or bundled into the
frontend). The provider stream completes only when a terminal completion signal
is present (Ollama `done: true`, or Gemini finish reason); an early close or
non-JSON/empty stream raises `LLMResponseError`. In streaming mode that maps
to a safe `llm_incomplete` error event, the user message remains persisted,
and partial output is never stored as a completed assistant turn. The frontend
applies both a total timeout (85s) and an idle timeout (75s) while reading the
stream (ordinary and discovery requests allow 80s, leaving headroom after the
backend's 70s model bound), shows elapsed time, lets the customer cancel, and
labels any partial text received before an interruption with "(Response
interrupted before completion.)" instead of presenting it as complete.

## Orders and quotations

Order requests are backend-enforced:

1. `POST /api/customer/orders` accepts a company id plus a package or service
   id and optional sanitized requirement answers/notes. It resolves the name,
   price, currency, duration, features and deliverables server-side from
   company-scoped catalogue rows; any client price field is ignored.
2. The order is stored as a `draft`. Nothing is submitted or charged until the
   customer explicitly confirms it through `POST .../confirm` (or an explicit
   confirmation message in the company support chat).
3. Confirming a fixed-price order moves it to `pending_payment` with
   `manual_payment_pending` (no card charge is attempted). Confirming a
   quote-based package/service moves it to `quotation_requested`.
4. Staff with owner/admin/agent role can send or revise a manual quotation
   via `POST /api/orders/{id}/quotation` (`quotation_sent`, amount/ref/notes)
   and record status transitions or internal notes. The company is derived
   from the verified staff token, never from a client-supplied id.
5. The customer accepts a sent quotation (`accept-quotation` ->
   `quotation_requested` -> customer accept -> `pending_payment`) or cancels
   before completion. Staff move `pending_payment` -> `in_progress` ->
   `completed` or cancel. Every transition is appended to
   `customer_order_events`.
6. Payment status remains honest: `not_applicable` for drafts/quotes,
   `manual_payment_pending` after acceptance/confirmation,
   `manual_or_offline` once fulfilment is in progress/completed. No payment
   gateway or fake transaction exists.

Customers only see their own orders; staff only see orders for the active
company. All company roles may read orders; only owner/admin/agent may mutate
status, quotations or internal notes.

## Five fictional companies and ten demo customers

`python seed_customer_demo.py` seeds Webora Digital, Motionova Studios,
Brandora Group, Nexora Technologies and Elevanta Consulting with their
services, demo packages, policies/FAQs, persisted owners (Webora: Hassan Raza;
Motionova: Zara Qureshi; Brandora: Daniyal Farooq; Nexora: Mehreen Aslam;
Elevanta: Usman Tariq, with roles/bios from `app/demo_catalogue.py`) and two
fictional customers each (email addresses use reserved `example.com`). All
names, prices and scenarios are fictional demonstration data, not market
quotations.

The seed is idempotent: it keys rows by company slug, service/package code,
policy title, customer email, relationship pair and purchase reference. It
never overwrites a non-demo company or an existing active account, and it
never touches the existing owner account. Migration `f5a6b7c8d9e0` performs an
idempotent one-time backfill of the three owner columns for the five demo rows
only when they are all `NULL`; downgrade is intentionally a no-op so custom
data is not destroyed.

Demo customer accounts are inactive records with an unusable random password;
they are data, not sign-in accounts.
