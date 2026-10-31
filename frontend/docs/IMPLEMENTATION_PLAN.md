# Implementation Plan — awaiting approval

| # | Stage | Dependencies | Expected changes | Tests | Acceptance | Rollback |
|---|---|---|---|---|---|---|
| 1 | Confirm repositories and environment | Backend repo access, VPS, Supabase dev/staging projects, domain | new `backend/` repo skeleton (FastAPI, Dockerfile, compose, Nginx conf); no frontend change | `/health` smoke | staging `/health` 200 over HTTPS | destroy the stack |
| 2 | Schema and migrations | 1 | Alembic or Supabase migrations for DATABASE_SCHEMA.md MVP tables, RLS, helper functions | migration up/down, pgTAP RLS | cross-tenant RLS test passes | down migration / restore |
| 3 | Auth and authorization | 2 | JWT dependency, roles, `/me`; frontend: Supabase Auth sign-in page + bearer token provider in `src/lib/api/client.ts` | auth matrix, isolation | an unauthenticated call gets 401; user B cannot see A | feature flag: keep the API unconfigured |
| 4 | Analysis and evidence persistence | 3 | `/analyses`, `/evidence`, file upload, signed URLs | integration, contract, upload limits | wizard draft is saved and listed after refresh | revert the API image tag |
| 5 | Connect frontend | 4 | set `VITE_API_BASE_URL`; small client fixes from API_CONTRACT.md §10; move the comparison/risks/report sources from memory to the API | MSW + Playwright | existing pages show real data; error states still work | unset the env var (the UI already handles not_configured) |
| 6 | Decision evaluation | 5 | deterministic weighted-sum + sensitivity, `evaluation_runs` | golden fixtures | the same inputs always give the same ranking; the method version is shown | disable the endpoint |
| 7 | Source retrieval and AI | 6, provider choice, source policy | retrieval adapter, AI explanations labeled `ai_explanation` with citations | citation validation tests | no AI text without linked evidence; human review required | feature flag off |
| 8 | Reports and human review | 6 | submit/review endpoints, report rendering (AR/EN PDF), private storage | transition tests, PDF RTL snapshot | reviewer ≠ owner; report stores provenance per section | disable export |
| 9 | Deployment and regression | all | production compose, backups, monitoring, restore drill | full E2E, ZAP, restore test | RPO/RTO targets met | previous image + DB restore |

## Unresolved decisions
1. Migration tool: Alembic in the backend repo vs Supabase CLI migrations. Pick one owner only.
2. Wire casing: camelCase aliases in FastAPI (recommended) vs a case-mapper in the client.
3. Is the strategic assessment its own table or mapped onto analyses?
4. Sign-in methods (email or SSO), and who assigns roles.
5. Hosting region and data-residency requirements.
6. AI provider and the allowed source domains (stage 7).

## Risks
- The backend repository and VPS are not yet accessible, which blocks stage 1.
- The admin gate uses `node:crypto` on the edge runtime and hasn't been verified after publishing.
- ESLint debt can hide real issues during the integration work.

## Recommended first task
Stage 1 plus the schema half of stage 2: create the backend repo with `/health`, the Compose + Nginx setup, and MVP migrations with RLS, and prove the cross-tenant isolation test. Everything else depends on durable, owned records.
