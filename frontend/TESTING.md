# Frontend Testing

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

- `ProtectedRoute` - loading, unauthenticated (login page, never workspace)
  and authenticated rendering.
- `AgentSettingsPanel` - agent details/tools/controls, loading, error, empty.
- `KnowledgeBasePanel` - management visibility by role, document statuses,
  empty and error states.
- `TeamView` - member list, role controls for owner, read-only analyst view,
  invitation banner, empty state.
- `DashboardView` - real summary/analytics rendering, loading, error + retry,
  date-window reload, and unavailable metrics shown as "not tracked" rather
  than fabricated zeros.

Tests use accessible queries and are cleaned up after each test.
Principle: prefer behavior over implementation details; no snapshots.

## Dependency security status

As of Release Remediation Phase 2 (`npm audit`, 2026-12):

- Production dependencies: **0 vulnerabilities** (`npm audit --omit=dev`).
- Development dependencies: **0 vulnerabilities**.
- Toolchain changes: Vite `5.x -> 7.3.8` and `@vitejs/plugin-react 4 -> 5.2.0`
  (the Vite/esbuild advisories were only fixed in newer majors), plus
  `vitest@5.1.2`, `jsdom` and Testing Library for component tests.
- Compatibility was verified by running both test suites and the production
  build after the upgrade. Re-run `npm audit` after future dependency changes.

## CI

`.github/workflows/ci.yml` runs the service tests, component tests and the
production build. Actual GitHub Actions execution is not verified from the
local environment.
