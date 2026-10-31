# Security Model & Threat Assessment — Backend Phase 1

This document outlines the authentication architecture, authorization controls, separation of duties, CSRF defense, and residual security risks for the **Backend Phase 1 Scaffold**.

---

## 1. Authentication Architecture

### 1.1 Server-Side Opaque Sessions
Instead of stateless JSON Web Tokens (which present revocation lag and key distribution complexities), Phase 1 uses cryptographically secure, server-side opaque session identifiers:
1. **Token Generation**: 32 bytes of cryptographically secure random entropy (`secrets.token_urlsafe(32)`).
2. **Database Storage**: The raw bearer token is **never stored in the database**. Only its deterministic SHA-256 hash (`hashlib.sha256(raw_token.encode()).hexdigest()`) is stored in `sessions.token_hash`.
3. **Cookie Attributes**:
   - `HttpOnly`: Strictly prevents client-side JavaScript from accessing the session token.
   - `SameSite`: Configured to `Lax` to prevent standard cross-site request forgery while permitting top-level navigation.
   - `Secure`: Configurable via `SESSION_COOKIE_SECURE`. Set to `false` in local development / Docker testing environments; must be set to `true` (HTTPS only) in production.
4. **Session Lifecycle**: Explicit logout sets `sessions.is_revoked = true` and clears the cookie immediately. Sessions are also validated against `expires_at`.

---

## 2. Authorization & Separation of Duties (SoD)

### 2.1 Role-Based Access Control (RBAC) & Object-Level Visibility
System privileges are governed by predefined roles (`UserRole` enum: `analyst`, `reviewer`, `administrator`):
- `administrator`: Full administrative access, user management, and read/governance visibility across all analyses.
- `analyst`: Can create, orchestrate, and submit own draft analyses. Read and governance visibility (`GET /api/v1/analyses`, `GET /api/v1/analyses/{id}`, `/results`, `/reviews`, `/audit`) is strictly scoped to analyses authored by that analyst (`analysis.author_id == current_user.id`).
- `reviewer`: Can inspect, evaluate, approve, reject, or request changes on submitted/orchestrated/reviewable analyses (`status != 'draft'` or `version > 1` after `changes_requested`, or own analyses). Reviewers are strictly prohibited from listing or inspecting another analyst's private unsubmitted initial draft (`status == 'draft' and version <= 1`).
- Unsupported roles (e.g., `observer`, `viewer`, or unrecognized roles): Rejected with HTTP `403 FORBIDDEN_ROLE`. (Cross-analyst or `viewer` read access to finalized `reviewed` analyses requires explicit Product Owner authorization before enabling.)

Endpoints enforce roles via FastAPI dependencies:
```python
require_role(UserRole.ANALYST.value, UserRole.ADMINISTRATOR.value)
```

### 2.2 Mandatory Separation of Duties (Four-Eyes Principle)
To prevent conflict of interest in defense and high-stakes operational decision intelligence:
- **Rule**: An analysis author cannot review or approve their own analysis.
- **Enforcement**: Even if a user possesses both `analyst` and `reviewer` roles, `review_service.py` evaluates:
  ```python
  if analysis.author_id == reviewer.id:
      raise ForbiddenError("Separation of duties violation: An author cannot review their own analysis.")
  ```
- **Reviewer Identity Forgery Prevention**: The API explicitly ignores any `reviewerName` supplied in the request body. Reviewer identity is resolved strictly from the authenticated database session (`current_user.id` and `current_user.display_name`).

---

## 3. Origin Verification & CSRF Protection

Because browser cookies are automatically attached by user agents, cross-origin state-changing attacks must be blocked before reaching business logic:
1. **Pre-Routing Interception**: `app/api/middleware.py` intercepts all incoming requests whose HTTP method is state-changing (`POST`, `PUT`, `DELETE`, `PATCH`).
2. **Header Evaluation**:
   - Inspects the `Origin` header (or `Referer` fallback).
   - Compares the origin against configured trusted origins (`CSRF_TRUSTED_ORIGINS`).
   - If missing or untrusted on a state-changing mutation, the request is immediately rejected with HTTP 403 `CSRF_ORIGIN_FORBIDDEN` before any route handler or database query executes.
3. Safe HTTP methods (`GET`, `HEAD`, `OPTIONS`) are exempt from origin validation.

---

## 4. Audit Trail Immutability

1. **Trigger-Level Defense**: `audit_events` is safeguarded at the database engine level via the PostgreSQL trigger `prevent_audit_tampering`.
2. Any `UPDATE` or `DELETE` statement targeting `audit_events` is aborted with an exception, guaranteeing that audit logs cannot be scrubbed even if an attacker achieves application-level code execution.
3. Every critical lifecycle event (`ANALYSIS_CREATED`, `ANALYSIS_SUBMITTED`, `REVIEW_SUBMITTED`, `SESSION_CREATED`, `SESSION_REVOKED`) appends an immutable audit record containing actor ID, target ID, event type, timestamp, and metadata payload.

---

## 5. Threat Modeling & Residual Risks

| Threat | Mitigation in Phase 1 | Residual Risk / Phase 2+ Scope |
| :--- | :--- | :--- |
| **Session Hijacking** | SHA-256 token hashing, HttpOnly cookie, immediate revocation | Local test environment does not enforce HTTPS (`SESSION_COOKIE_SECURE=false`). HTTPS is mandatory for production. |
| **Self-Approval (Conflict of Interest)** | Database-verified author check in `review_service.py` | None in single-tenant; multi-tenancy organization boundaries will be addressed in future phases. |
| **Review Race Condition** | `SELECT ... FOR UPDATE` row lock on analysis record | None on PostgreSQL. Concurrency is fully serialized. |
| **Audit Log Tampering** | PostgreSQL PL/pgSQL trigger rejecting UPDATE/DELETE | Superuser access to PostgreSQL could drop the trigger. In production, superuser credentials must be strictly isolated. |
| **Replay Attacks** | Deterministic SHA-256 request fingerprinting with row-locked idempotency keys | Protection applies only to database transactions. External notifications or third-party API calls must use an outbox pattern. |
| **Identity Provider Integration** | Standalone server-side sessions | External SSO/IdP (OAuth2, OIDC, Supabase Auth) was explicitly deferred by user authorization. |
