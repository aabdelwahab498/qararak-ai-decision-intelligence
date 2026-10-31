# Security Model — PROPOSED

1. **Token verification:** FastAPI verifies the Supabase access token on every request. It checks the signature against the project JWKS (cached, rotated on `kid` miss), `iss`, `aud=authenticated` and `exp`, then extracts `sub` as user_id. The service-role key is never accepted as a user token.
2. **Authorization:** each endpoint declares a required role through `user_roles`, plus a resource check with `can_read/can_edit_analysis`. Hidden resources return 404. Reviewers cannot review their own analyses. Frontend nav `roles` are cosmetic only.
3. **RLS:** enabled on all tables (see DATABASE_SCHEMA.md). The API connects with a least-privilege DB role, and user-scoped queries also carry an explicit `owner/member` filter. `audit_events` is append-only.
4. **Keys:**
   - Browser: only the publishable key and `VITE_API_BASE_URL`.
   - Server only: the service-role key and `DATABASE_URL`.
   - The existing `ADMIN_PASSWORD`/`SESSION_SECRET` gate is retired once the administrator role exists.
5. **Secrets:** stored in the VPS environment file (mode 600) or Docker secrets, and in the Lovable secret store for the frontend server. Never committed. Rotated quarterly or after any incident.
6. **Storage:** a private bucket with path `analyses/{analysis_id}/{evidence_id}/{sha256}`. Downloads use signed URLs with a 5-minute TTL, issued only after an authorization check. No public buckets.
7. **Validation and uploads:**
   - Pydantic strict models with length limits.
   - URL scheme must be http/https; the server never fetches user URLs in MVP (prevents SSRF).
   - Uploads: allowlist checked by MIME and magic bytes, ≤20 MB (also enforced by Nginx `client_max_body_size 25m`), PDF ≤50 pages, zip-bomb guard for DOCX, files never executed. Malware scanning (ClamAV) is optional in phase 2.
8. **Rate limiting:** Nginx `limit_req` at 10 r/s per IP on `/api`, 1 r/s on upload/evaluate, and 5/min on auth-sensitive endpoints.
9. **Audit:** every create, update, delete, submit, review, evaluate, report and role change writes an `audit_events` row, with the actor and a hashed IP. Request IDs propagate to logs.
10. **Transport and CORS:** TLS 1.2+, HSTS, HTTP→HTTPS redirect. CORS allows only the configured frontend origins, `Authorization` and `Content-Type`, and no credentials.
11. **Errors:** a generic message plus `request_id`. No stack traces, SQL or internal paths in responses. Details go to server logs with PII minimized.
12. **Backup and recovery:** see ARCHITECTURE.md §7, plus encrypted off-site dumps and a quarterly restore test.
