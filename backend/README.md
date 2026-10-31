# AI Decision Intelligence — Backend Phase 1 Scaffold

Dedicated, isolated backend scaffold for **Phase 1: Backend Foundation, Authentication, Schema, and Workflow Persistence**.

> **SAFETY MANDATE:**
> This codebase resides strictly in `D:\AI Decision Intelligence\open-source-review\backend-phase1` and operates exclusively against the isolated local test container (`ai-decision-intel-poc-pg` on port `5433`).
> The primary repository (`D:\AI Decision Intelligence\source`) is strictly read-only and remains 100% untouched.

---

## Architecture Overview

- **Framework**: FastAPI (async ASGI)
- **Settings & Validation**: Pydantic v2 + Pydantic-Settings
- **ORM & Database Driver**: SQLAlchemy 2.0 (asyncio) + Psycopg 3 (`postgresql+psycopg://`)
- **Workflow Engine & Checkpointer**: LangGraph + `langgraph-checkpoint-postgres` (`PostgresSaver`)
- **Database Migrations**: Alembic 1.20.0
- **Session Security**: Server-side opaque tokens, SHA-256 hashed in PostgreSQL, HttpOnly/SameSite=Lax cookies
- **Origin / CSRF Protection**: Strict origin verification for state-changing HTTP methods
- **API Error Envelope**: Uniform `{"error": {"code": "...", "message": "..."}}`
- **Audit Immutability**: Native PostgreSQL trigger `trg_audit_events_immutable` (function `prevent_audit_tampering`) rejecting `UPDATE` and `DELETE` on `audit_events`

---

## Directory Layout

```
backend-phase1/
├── alembic/                      # Database migration scripts
│   ├── env.py                    # Async Alembic migration runner
│   ├── script.py.mako            # Migration template
│   └── versions/
│       └── 001_initial_schema.py # Phase 1 tables + audit immutability trigger
├── alembic.ini                   # Alembic configuration
├── app/
│   ├── api/                      # Routing & middleware
│   │   ├── deps.py               # Auth & RBAC FastAPI dependencies
│   │   ├── middleware.py         # CSRF/Origin validator & Global error handler
│   │   └── v1/
│   │       ├── analyses.py       # Core analysis & review endpoints
│   │       ├── auth.py           # Login, logout, session management
│   │       ├── health.py         # Health checks
│   │       └── router.py         # Unified v1 router
│   ├── core/                     # Core application infrastructure
│   │   ├── config.py             # Pydantic Settings (.env aware)
│   │   ├── database.py           # Async SQLAlchemy engine & session factory
│   │   ├── exceptions.py         # Standardized domain exceptions
│   │   └── security.py           # Secure token generation & hashing
│   ├── models/                   # SQLAlchemy 2.0 declarative models
│   │   ├── analysis.py           # Analysis, Alternative, Criterion, EvidenceItem
│   │   ├── audit.py              # Append-only AuditEvent model
│   │   ├── base.py               # Declarative Base
│   │   ├── idempotency.py        # IdempotencyKey model
│   │   ├── review.py             # Append-only HumanReview model
│   │   ├── session.py            # UserSession model (hashed tokens)
│   │   └── user.py               # User model & UserRole enum
│   ├── schemas/                  # Pydantic request/response schemas
│   │   ├── analysis.py           # Analysis wire schemas (camelCase / hybrid)
│   │   ├── auth.py               # User and Session schemas
│   │   ├── error.py              # Uniform error envelope schema
│   │   └── review.py             # Human review schemas
│   ├── services/                 # Business logic & transactional boundaries
│   │   ├── analysis_service.py   # Analysis CRUD & submit logic
│   │   ├── idempotency_service.py# Row-locked idempotent execution
│   │   └── review_service.py     # Concurrency-safe review & SoD validation
│   ├── workflows/                # LangGraph persistent workflow
│   │   ├── checkpoint.py         # PostgresSaver checkpointer lifecycle
│   │   └── decision_graph.py     # StateGraph with human-in-the-loop interrupt
│   └── main.py                   # FastAPI application factory
├── tests/                        # 29 automated integration tests
│   ├── conftest.py               # Pytest async fixtures & client setups
│   ├── test_analyses.py          # Analysis CRUD, casing & pagination tests
│   ├── test_audit_trigger.py     # PostgreSQL trigger immutability tests
│   ├── test_auth.py              # Session auth & RBAC tests
│   ├── test_csrf.py              # Origin & CSRF protection tests
│   ├── test_health.py            # Health endpoints
│   ├── test_idempotency.py       # Deduplication & payload mismatch tests
│   ├── test_review_concurrency.py# Race conditions & Separation of Duties
│   ├── test_submit.py            # Preconditions & state transitions
│   └── test_workflow.py          # LangGraph PostgreSQL pause & resume
├── API_CONTRACT.md               # Complete wire protocol documentation
├── ARCHITECTURE.md               # Architectural specification & request flow
├── DATABASE_SCHEMA.md            # Database schema, indexes, constraints & triggers
├── DECISION_LOG.md               # Architectural decisions & unresolved semantics
├── IMPLEMENTATION_REPORT.md      # Final phase implementation report
├── README.md                     # This file
├── SECURITY_MODEL.md             # Security architecture & threat model
└── TEST_REPORT.md                # Automated test execution evidence
```

---

## Environment Setup & Quickstart

### 1. Prerequisites
- Python 3.11+ (verified on Python 3.14.5)
- Docker Desktop running isolated PostgreSQL test container
- Active test container: `ai-decision-intel-poc-pg` on `localhost:5433` (PostgreSQL 15.19)

### 2. Environment Configuration
Configuration is managed through environment variables or a `.env` file:
```env
APP_ENV=test
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
POSTGRES_DB=decision_intel_poc
POSTGRES_USER=poc_user
POSTGRES_PASSWORD=poc_secure_password_2026
SESSION_COOKIE_SECURE=false
CORS_ORIGINS=["http://localhost:3000","http://127.0.0.1:3000"]
CSRF_TRUSTED_ORIGINS=["http://localhost:3000","http://127.0.0.1:3000"]
```

### 3. Running Alembic Migrations
```bash
# From D:\AI Decision Intelligence\open-source-review\backend-phase1
..\poc\.venv\Scripts\alembic upgrade head
```

### 4. Running the Automated Test Suite
All 29 automated integration tests run against the live PostgreSQL database:
```bash
..\poc\.venv\Scripts\pytest -v tests
```
Output:
```
======================= 29 passed in 4.50s =======================
```

### 5. Running the Local Backend Server
```bash
..\poc\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```
Interactive OpenAPI documentation will be accessible at:
- `http://127.0.0.1:8000/docs`
- `http://127.0.0.1:8000/redoc`
