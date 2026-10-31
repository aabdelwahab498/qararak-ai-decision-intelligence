# Architecture Specification — Backend Phase 1

This document outlines the architectural blueprint, package structure, request flow, and persistence lifecycle of the isolated **Backend Phase 1 Scaffold**.

---

## 1. System Topology & Layering

The backend is organized in a strict layered architecture to ensure separation of concerns, testability, and deterministic transaction management:

```
+-------------------------------------------------------------------------+
|                              FastAPI ASGI                               |
+-------------------------------------------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                           Global Middleware                             |
|  - CORS & Allowed Hosts                                                 |
|  - CSRF / Origin Header Validator (State-Changing HTTP Methods)         |
|  - Global Exception Interceptor (Enforces {"error": {...}} Envelope)    |
+-------------------------------------------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                          FastAPI Router & Deps                          |
|  - Session Token Extraction (Cookie or Bearer fallback)                |
|  - SHA-256 Token Hash Lookup & Expiration Verification                  |
|  - Role-Based Access Control (RBAC: Admin, Analyst, Reviewer, Viewer)   |
+-------------------------------------------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                             Service Layer                               |
|  - analysis_service.py: Analysis lifecycle & preconditions               |
|  - review_service.py: Separation of duties & SELECT ... FOR UPDATE      |
|  - idempotency_service.py: Deduplication via row-locked fingerprint     |
+-------------------------------------------------------------------------+
                    |                                 |
                    v                                 v
+-----------------------------------+  +----------------------------------+
|      SQLAlchemy 2.0 Async ORM     |  |         LangGraph Engine         |
|  - AsyncSession per request       |  |  - StateGraph Workflow           |
|  - PostgreSQL 15.19 (psycopg 3)   |  |  - PostgresSaver Checkpointing   |
|  - Append-Only Audit Trigger      |  |  - Human Review Interrupt Gate   |
+-----------------------------------+  +----------------------------------+
```

---

## 2. Package Organization

The package layout is designed for clarity and maintainability:

| Package | Purpose | Key Modules |
| :--- | :--- | :--- |
| `app/core/` | Core configuration and infrastructure | `config.py` (Pydantic Settings), `database.py` (Async engine), `security.py` (Crypto token generation/hashing), `exceptions.py` (Domain exceptions) |
| `app/models/` | Declarative SQLAlchemy 2.0 models | `user.py`, `session.py`, `analysis.py`, `review.py`, `audit.py`, `idempotency.py` |
| `app/schemas/` | Pydantic v2 serialization & validation | `analysis.py`, `review.py`, `auth.py`, `error.py` |
| `app/api/` | Routing, dependencies, and middleware | `deps.py` (Auth & RBAC), `middleware.py` (CSRF & Exception handler), `v1/` routers |
| `app/services/`| Business rules & transactional logic | `analysis_service.py`, `review_service.py`, `idempotency_service.py` |
| `app/workflows/`| LangGraph state graphs & checkpoints | `decision_graph.py`, `checkpoint.py` |
| `alembic/` | Database schema migrations | `001_initial_schema.py` |
| `tests/` | Automated integration test suite | 29 tests against PostgreSQL test container |

---

## 3. Concurrency Model & Transaction Boundaries

### 3.1 Review Decision Concurrency (Double-Review Prevention)
To prevent race conditions where two reviewers attempt to submit conflicting decisions simultaneously, `review_service.submit_review` executes within a database transaction utilizing row-level locking:
1. `SELECT * FROM analyses WHERE id = :id FOR UPDATE;`
2. The current status is verified. If `status != 'awaiting_review'`, a `ConflictError` (`409 Conflict`) is raised immediately.
3. Separation of Duties is enforced: If `analysis.author_id == reviewer.id`, a `ForbiddenError` (`403 Forbidden`) is raised.
4. The review is recorded in `human_reviews`, the analysis status is transitioned to `reviewed`, an immutable audit record is added, and the transaction is committed atomically.

### 3.2 Idempotency Deduplication Boundary
1. Client supplies an `Idempotency-Key` header with mutation requests.
2. The payload is canonically serialized and hashed via SHA-256 (`request_fingerprint`).
3. An idempotency record is created with `ON CONFLICT DO NOTHING`, followed by `SELECT ... FOR UPDATE`.
4. If the record exists and `status == 'RESOLVED'`:
   - If fingerprints match, the cached response payload is returned without re-executing database operations.
   - If fingerprints differ, an `IdempotencyPayloadMismatchError` (`422 Unprocessable Entity`) is raised.
5. Scope of Guarantee: Idempotency is strictly guaranteed across transactional database mutations within the PostgreSQL session. External integrations (emails, notifications) are out of scope for Phase 1.

---

## 4. LangGraph Persistent Checkpointer Lifecycle

Workflow persistence uses `langgraph-checkpoint-postgres` (`PostgresSaver`):
1. **Connection String**: Formatted as a raw PostgreSQL URI (`postgresql://...`) rather than SQLAlchemy's dialect URI.
2. **Setup**: Checkpoint tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`) are provisioned via `saver.setup()`.
3. **Interrupt Point**: The workflow defines a human review gate:
   ```python
   builder.add_node("human_review_gate", human_review_gate)
   # graph compiled with interrupt_before=["human_review_gate"]
   ```
4. **Execution & Pause**: When invoked with a thread ID, the workflow advances through `initial_assessment` and pauses cleanly at `human_review_gate`. The state is serialized and persisted to PostgreSQL.
5. **Resumption**: The workflow resumes via `app.invoke(Command(resume=decision_payload), config=thread_config)`, continuing to completion (`final_decision_node`).

---

## 5. Uniform Error Envelope Architecture

FastAPI's default error formatting leaks `{"detail": ...}`. Phase 1 intercepts all error sources through `app/api/middleware.py`:
- `AppException` (Domain errors): Translated to configured HTTP status codes with semantic error codes (`UNAUTHENTICATED`, `FORBIDDEN`, `CONFLICT`, etc.).
- `RequestValidationError`: Translated to HTTP 422 with `VALIDATION_ERROR` code and field-level message summaries.
- `HTTPException`: Standardized into the error envelope.
- Unhandled `Exception`: Caught and returned as HTTP 500 `INTERNAL_SERVER_ERROR` without leaking internal stack traces.

All error responses strictly conform to:
```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Human readable explanation"
  }
}
```
