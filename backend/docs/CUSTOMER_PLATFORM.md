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
- Access tokens live in memory; the refresh token is an HttpOnly cookie with
  rotation and reuse detection (`customer_refresh_tokens`). Replaying a rotated
  token revokes the whole session.

### SMTP configuration

Set `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM_EMAIL` and, when required,
`SMTP_USERNAME`/`SMTP_PASSWORD`, plus `SMTP_USE_TLS` or `SMTP_USE_SSL`. There is
no paid email provider.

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
   Until then, registration returns an honest `503` configuration error.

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

- `customer_accounts` - global customer identity.
- `customer_company_relationships` - one row per customer/company pair with a
  company-specific `customer_code` (unique per company) and an optional link to
  the company-scoped `customers` record.
- `customer_purchases` - purchased services for a company customer record.
- `companies` public profile columns (`tagline`, `description`, `industry`,
  `founded_year`, `is_demo`).
- `company_services`, `company_packages`, `company_policies` - public catalogue.
- `customer_conversations` / `customer_conversation_messages` - one private
  support conversation per relationship.

Existing staff tables (`users`, `company_memberships`, `conversations`,
`support_faqs`, knowledge tables, ...) are unchanged in meaning.

## Customer codes

A customer code (e.g. `WEB-1042`) is an identifier, **not** a password. Every
lookup filters by the authenticated customer account **and** the company, so:

- a code from company A never retrieves company B's records;
- another customer's code returns the same generic `404` as a nonexistent one;
- the support LLM only receives purchase context after backend verification.
  The model's claims are never treated as proof of identity.

## APIs

| Area | Endpoints |
|---|---|
| Auth | `/api/customer/auth/{register,verify-email,resend-code,login,refresh,logout,me}` |
| Directory | `GET /api/customer/companies`, `GET /api/customer/companies/{id}` |
| Discovery | `POST /api/customer/discovery` |
| Relationships | `GET /api/customer/relationships`, `GET /api/customer/relationships/{company_id}` |
| Codes | `POST /api/customer/companies/{id}/verify-code` |
| Purchases | `GET /api/customer/companies/{id}/purchases` |
| Support | `POST /api/customer/companies/{id}/support`, `GET .../support/history` |

Only demo/discoverable companies are exposed. The existing owner company is
not part of the customer directory.

## Discovery grounding

`app/discovery/service.py` ranks companies deterministically from persisted
service/package/profile text. The bounded catalogue text is the only company
information sent to the model, which is instructed to quote the exact listed
prices and never invent services. Recommendations returned to the client come
from the backend ranking, not from the model.

## Five fictional companies and ten demo customers

`python seed_customer_demo.py` seeds Webora Digital, Motionova Studios,
Brandora Group, Nexora Technologies and Elevanta Consulting with their
services, demo packages, policies/FAQs, and two fictional customers each
(email addresses use reserved `example.com`). All names, prices and scenarios
are fictional demonstration data, not market quotations.

The seed is idempotent: it keys rows by company slug, service/package code,
policy title, customer email, relationship pair and purchase reference. It
never overwrites a non-demo company or an existing active account, and it
never touches the existing owner account.

Demo customer accounts are inactive records with an unusable random password;
they are data, not sign-in accounts.
