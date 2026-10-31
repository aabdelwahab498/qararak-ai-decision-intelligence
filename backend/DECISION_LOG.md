# Decision Log & Unresolved Semantics — Backend Phase 1

This document records the architectural decisions finalized during Phase 1 implementation, alongside unresolved product and workflow semantics requiring stakeholder decision.

---

## 1. Architectural Decisions Finalized

### 1.1 Web Framework & Asynchronous Runtime
- **Decision**: Adopt FastAPI with Pydantic v2 and `asyncio`.
- **Rationale**: Delivers high-throughput asynchronous request processing, automatic OpenAPI specification generation, robust schema validation, and seamless integration with async database drivers.

### 1.2 Database Engine & ORM
- **Decision**: SQLAlchemy 2.0 Async with `psycopg` (v3) driver (`postgresql+psycopg://`).
- **Rationale**: Modern SQLAlchemy 2.0 syntax provides static type clarity, async context management, and row-level locking capabilities (`with_for_update`). Psycopg 3 provides native binary protocol support and async compatibility with PostgreSQL 16.

### 1.3 State & Checkpoint Persistence
- **Decision**: LangGraph `PostgresSaver` via `langgraph-checkpoint-postgres`.
- **Rationale**: Enables human-in-the-loop workflows where long-running multi-agent evaluations pause at interrupt points, persist execution graphs to PostgreSQL, and safely resume across process lifecycles.

### 1.4 Authentication & Session Management
- **Decision**: Server-side opaque random tokens (32 bytes entropy), SHA-256 hashed in PostgreSQL (`sessions.token_hash`), delivered via `HttpOnly` and `SameSite=Lax` cookies.
- **Rationale**: Eliminates JWT revocation latency, enables instant session termination upon logout, and conceals token values from client-side scripts.

### 1.5 Database-Level Audit Immutability
- **Decision**: PostgreSQL PL/pgSQL trigger function (`audit_events_immutability_trigger`) that raises an exception on any `UPDATE` or `DELETE` against `audit_events`.
- **Rationale**: Application-level checks can be bypassed by coding mistakes or direct queries. An engine-level trigger guarantees tamper-proof compliance logs.

### 1.6 Idempotency Guarantee Boundary
- **Decision**: Row-locked idempotency record tracking with canonical SHA-256 request payload fingerprinting.
- **Rationale**: Guarantees exactly-once execution for database transactions committed within PostgreSQL. External integrations (emails, external webhooks) are explicitly out of scope for Phase 1.

---

## 2. Unresolved Workflow Semantics (Provisional Behaviors)

The following workflow questions cannot be unilaterally decided by engineering and require explicit product and operational authorization:

| Unresolved Issue | Provisional Behavior in Phase 1 Scaffold | Required Product Decision |
| :--- | :--- | :--- |
| **1. Target status for `changes_requested`** | Status returns to `draft` with the review recorded, allowing the author to update alternatives/criteria and re-submit. | Should `changes_requested` transition to `draft`, or should a dedicated public status `changes_requested` be introduced? |
| **2. Terminality of `rejected` decision** | Status transitions to `reviewed` with the review record storing `decision = 'rejected'`. The author cannot re-submit. | Is rejection strictly terminal, or should an appeal / re-open workflow be supported? |
| **3. Evidence submission preconditions** | Drafts allow an empty evidence array (`[]`). Submission requires at least 2 alternatives and 1 criterion; evidence count is not blocked if empty. | Must evidence items be mandatory prior to submission, or is preliminary analysis submission permitted without attached evidence? |
| **4. Reviewer assignment routing** | Any user holding the `reviewer` role may review any analysis (provided Separation of Duties is satisfied). | Should the system introduce explicit reviewer assignment (e.g., `assigned_reviewer_id`), or remain pool-based? |
| **5. Post-review analysis status** | Upon review submission (approved or rejected), the analysis status transitions to `reviewed`. | Does the client application expect `reviewed`, or should distinct statuses like `approved` and `rejected` be reflected on the analysis entity? |

---

## 3. Deferred Capabilities

- **MCDA Scoring Engine & Performance Matrix**: Explicitly deferred to Phase 8 per project authorization.
- **External Identity Provider (SSO / OIDC)**: Deferred to future security phases.
- **Autonomous Weapon or Direct Action Controls**: Strictly out of scope; system remains advisory decision support.
