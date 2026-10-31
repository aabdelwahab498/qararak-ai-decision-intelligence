# Test Strategy

## Executed so far (frontend only, 2026-10-13)
- `vitest run`: 9 tests in 3 files passed (readSource, strategic logic, app routing).
- `tsgo --noEmit`: passed.
- ESLint: 872 errors (reported as auto-fixable) — open.
- No backend, RLS or integration tests exist.

## Planned
| Layer | Tool | Scope | Acceptance |
|---|---|---|---|
| Unit (API) | pytest | validators, weight-sum rule, status transitions, weighted-sum scoring (golden fixtures) | ≥90% line coverage on `evaluation` and `review` modules |
| Integration | pytest + testcontainers Postgres (or Supabase local) | repositories, migrations up/down | every migration applies to an empty DB and to the previous snapshot |
| Authorization | pytest | each endpoint × role matrix | 100% of endpoints are covered by the matrix; non-members get 404 |
| **Cross-tenant isolation** | pytest | User A creates an analysis and evidence; user B's GET/PATCH/list/file-url → 404, and B's list does not include A's items | must pass before any deploy |
| RLS | pgTAP or SQL tests run with `set role authenticated` and JWT claims | direct table access as user B returns 0 rows | all RLS tables are covered |
| Contract | schemathesis against openapi.json; spec diff in CI | no 5xx on fuzzing; no undocumented breaking change | CI gate |
| Frontend integration | vitest + MSW using the OpenAPI examples | `apiRequest` adds the bearer token and maps errors; pages show error, empty and data states | existing tests stay green |
| E2E | Playwright against staging | sign in → create analysis → add evidence → evaluate → submit → review → report, in AR and EN | passes on staging before production |
| Deployment | smoke script | `/health` 200, `/health/ready` 200, TLS valid, CORS rejects a foreign origin | run after every deploy |
| Security | ZAP baseline, upload of a disallowed type/size | 415/413 returned; no high findings | before go-live |
