# Frontend Testing

Node.js **22.22.2+** (or 24.15+/26+) is required: the installed
Vitest 5 / jsdom 31 toolchain declares those engine ranges. CI pins Node
`22.22.3` to match local verification.

Two complementary suites live under `frontend/tests`:

| Command | Runner | Scope |
|---|---|---|
| `npm test` | `node:test` (`--experimental-strip-types`) | Fast service-level tests: API clients, permissions, storage, reducers |
| `npm run test:components` | Vitest + jsdom + React Testing Library | Rendered React components in `tests/components/*.test.tsx` |
| `npm run test:all` | both of the above | Full frontend verification |
| `npm run build` | `tsc` + Vite | TypeScript check and production bundle |

## Component tests

Configuration: `vitest.config.ts` (jsdom environment, setup file
`tests/components/setup.ts`, only `tests/components/**/*.test.tsx`).
No backend, browser or credentials are required: components receive an
`AuthorizedRequest` prop that is a deterministic in-test mock.

Covered components:

- `ProtectedRoute` - loading, unauthenticated and expired-session login
  rendering (never workspace), and authenticated rendering.
- `AuthBar` - signed-in identity, active company switcher entries, company
  switch action and sign-out removing the workspace view.
- `WorkspaceNav` - management entries hidden for read-only roles and shown
  for permitted roles with working actions.
- `AgentSettingsPanel` - agent details/tools/controls, loading, error, empty,
  and saving company-scoped configuration updates.
- `KnowledgeBasePanel` - management visibility by role, document statuses,
  loading, empty and error states, and read-only document views.
- `TeamView` - member list, role controls for owner, read-only analyst view,
  invitation banner, loading, error + retry and empty states.
- `DashboardView` - real summary/analytics rendering, loading, summary error +
  retry, analytics failure, empty activity, date-window reload, and
  unavailable metrics shown as "not tracked" rather than fabricated zeros.
- `CustomerApp` - customer authentication entry, discovery/company flow,
  company support drawer, explicit customer-code verification without sending
  the code with messages, partial/interrupted stream labelling and bounded
  loading states.

Current verification (2026-12-25): `npm run test:all` passes 92 service tests
and 60 component tests across 14 files; `npm run build` succeeds.

Tests use accessible queries and are cleaned up after each test.
Principle: prefer behavior over implementation details; no snapshots.

## Dependency security status

As of Release Remediation Phase 2 (`npm audit`, 2026-12):

- Production dependencies: **0 vulnerabilities** (`npm audit --omit=dev`) both
  before and after remediation.
- Development dependencies: **0 vulnerabilities** after remediation (previously
  2 dev-only advisories: 1 high direct `vite` and 1 moderate transitive
  `esbuild`).
- Toolchain changes: Vite upgraded to `7.3.8` and `@vitejs/plugin-react` to
  `5.2.0` (the advisories affected older Vite and its bundled esbuild), plus
  `vitest@5.1.2`, `jsdom` and Testing Library for component tests.
- Compatibility was verified by running both test suites and the production
  build after the upgrade. Re-run `npm audit` after future dependency changes.
- Re-verified in Release Remediation Phase 3: `npm test` (54 tests),
  `npm run test:components` (29 tests), `npm run build`, `npm audit` and
  `npm audit --omit=dev` all passed with 0 vulnerabilities.

## CI

`.github/workflows/ci.yml` runs the backend `pytest` suite plus the frontend
service tests, component tests and production build (`npm ci`, lockfile-based)
on Node `22.22.3`. Workflow YAML, least-privilege `contents: read` permissions,
commands and lockfile usage were validated locally, but actual GitHub Actions
execution remains unverified until an authorized remote run occurs.
