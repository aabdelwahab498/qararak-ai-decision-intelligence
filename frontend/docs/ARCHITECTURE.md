# Architecture — AI Decision Intelligence Platform (PROPOSED)

Status: Phase 0 documentation. Nothing in this document is implemented unless it is marked VERIFIED.

## 1. Verified current state (2026-10-13)
| Component | State | Evidence |
|---|---|---|
| Frontend | VERIFIED: TanStack Start 1.168 / React 19 / Vite 7 / TypeScript, edge-worker entry | package.json, src/server.ts |
| API client | VERIFIED code, NO backend connected: `apiRequest` uses `VITE_API_BASE_URL` and throws `not_configured` when it is unset | src/lib/api/client.ts |
| Backend (FastAPI) | NOT FOUND: no source, URL or repository reference in this repo | repo search |
| Database / Supabase | NOT FOUND: no `supabase/` dir, no `@supabase/*` dependency, no Supabase env names | package.json, repo search |
| Auth | NOT IMPLEMENTED per user. Only a shared admin password gate (server fn + encrypted cookie) | src/lib/admin-gate.functions.ts |
| Storage | NONE. Uploaded files are processed in the browser and kept in memory | src/features/comparison/readSource.ts |

## 2. Target boundaries
```text
Browser (TanStack Start app, AR RTL / EN LTR)
  │  Supabase Auth (publishable key) → access token (JWT)
  │  HTTPS  Authorization: Bearer <JWT>
  ▼
Nginx (TLS, HSTS, body-size limit, rate limit, /api → upstream)
  ▼
FastAPI modular monolith (Docker, uvicorn, 1 container)
  modules: auth · analyses · evidence · evaluation · review · reports · audit · health
  │  SQLAlchemy/asyncpg (server DB role)      │ Supabase Storage (service key, server only)
  ▼                                           ▼
Supabase PostgreSQL (RLS on)               Private bucket, signed URLs (short TTL)
```
- The frontend never holds privileged keys. All writes go through FastAPI.
- FastAPI verifies the Supabase JWT on every request, then enforces role and resource ownership itself.
- RLS is defense in depth. It is not the only control.
- Not introduced: Redis, Celery, Kubernetes or microservices. Long jobs (evaluation, report rendering) run as in-process background tasks with a `jobs` status row, until there is a measured need for more.

## 3. Deployment topology (proposed)
- One VPS running Docker Compose with `nginx` and `api` services. Certbot (or a Caddy alternative) handles TLS.
- Frontend: Lovable hosting, unchanged.
- `api.<domain>` → Nginx → `api:8000`. CORS allowlists only the frontend origins.
- Images are tagged by git SHA. Rollback means redeploying the previous tag.

## 4. Environment configuration (names only)
| Where | Name | Notes |
|---|---|---|
| Frontend (public) | `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY` | safe for the browser |
| Frontend server fn | `ADMIN_PASSWORD`, `SESSION_SECRET` | existing; to be retired once real roles exist |
| API | `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_JWT_ISSUER`, `SUPABASE_JWKS_URL`, `SUPABASE_SERVICE_ROLE_KEY`, `STORAGE_BUCKET`, `CORS_ORIGINS`, `ENVIRONMENT`, `LOG_LEVEL` | never in the frontend |

## 5. Environments
dev (local Compose + Supabase dev project) → staging (separate Supabase project and VPS or Compose project) → production. Each environment has its own keys and database, and migrations are promoted in order.

## 6. Request and error flow
Browser → `apiRequest` → Nginx → FastAPI dependency `current_user` (JWT verify) → permission check → service → repository → DB.
Errors use one envelope, `{ "error": { "code", "message", "details?", "request_id" } }`, with status codes 400/401/403/404/409/413/415/422/429/500. These map onto the existing `ApiErrorKind`.

## 7. Backup and recovery
- Daily Supabase backups (PITR if the plan allows), plus a weekly `pg_dump` to off-VPS storage.
- Restore drill before go-live. Targets: RPO ≤ 24h, RTO ≤ 4h.
- Container config lives in git. Secrets live in the VPS secret store or `.env` with 600 permissions, never committed.

## 8. Proposed vs verified
Every element in sections 2–7 is PROPOSED. Only section 1 is verified.
