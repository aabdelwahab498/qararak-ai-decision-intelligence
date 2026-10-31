# Database Schema Specification — Backend Phase 1

This document specifies the relational database schema, tables, foreign keys, indexes, triggers, and migrations implemented in the **Backend Phase 1 Scaffold**.

---

## 1. Schema Overview

The database uses PostgreSQL 15.19 (compatible with PostgreSQL 15+ and 16). All migrations are tracked via Alembic (`alembic/versions/001_initial_schema.py`).

```mermaid
erDiagram
    users ||--o{ sessions : "has"
    users ||--o{ analyses : "authors"
    users ||--o{ human_reviews : "reviews"
    users ||--o{ audit_events : "acts"
    analyses ||--o{ alternatives : "contains"
    analyses ||--o{ criteria : "contains"
    analyses ||--o{ evidence_items : "references"
    analyses ||--o{ human_reviews : "evaluated_by"
    analyses ||--o{ audit_events : "audited_in"
    idempotency_keys ||--|| analyses : "protects"
```

---

## 2. Table Specifications

### 2.1 `users`
System accounts with role-based access control.
- `id` (VARCHAR(64), PK): Unique user identifier (e.g. `usr-alice`).
- `username` (VARCHAR(64), UNIQUE, NOT NULL, INDEX): Normalized login username.
- `hashed_password` (VARCHAR(256), NOT NULL): Password hash (e.g., Argon2id/bcrypt).
- `display_name` (VARCHAR(128), NOT NULL): Full human name for audit/display.
- `role` (VARCHAR(32), NOT NULL): Enum (`administrator`, `analyst`, `reviewer`).
- `is_active` (BOOLEAN, NOT NULL, DEFAULT true): Active account flag.
- `created_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).

### 2.2 `sessions`
Server-side opaque sessions.
- `id` (VARCHAR(64), PK): Public session reference (`sess-...`).
- `user_id` (VARCHAR(64), FK `users.id` ON DELETE CASCADE, NOT NULL, INDEX).
- `token_hash` (VARCHAR(64), UNIQUE, NOT NULL, INDEX): SHA-256 hash of the opaque bearer token.
- `expires_at` (TIMESTAMPTZ, NOT NULL, INDEX): Timestamp after which session is rejected.
- `is_revoked` (BOOLEAN, NOT NULL, DEFAULT false, INDEX): Explicit logout/revocation flag.
- `created_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).
- `last_active_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).

### 2.3 `analyses`
Core decision intelligence analyses.
- `id` (VARCHAR(64), PK): Unique analysis ID (`anl-...`).
- `title` (VARCHAR(255), NOT NULL).
- `description` (TEXT, NULL).
- `objective` (TEXT, NOT NULL).
- `category` (VARCHAR(64), NOT NULL).
- `context` (TEXT, NULL).
- `constraints` (TEXT, NULL): Textual operational constraints.
- `time_horizon` (VARCHAR(32), NOT NULL, DEFAULT 'medium_term').
- `status` (VARCHAR(32), NOT NULL, DEFAULT 'draft', INDEX): Enum (`draft`, `submitted`, `processing`, `completed`, `failed`, `awaiting_review`, `reviewed`).
- `input_language` (VARCHAR(10), NOT NULL, DEFAULT 'en').
- `document_language` (VARCHAR(10), NOT NULL, DEFAULT 'en').
- `analysis_language` (VARCHAR(10), NOT NULL, DEFAULT 'en').
- `report_language` (VARCHAR(10), NOT NULL, DEFAULT 'en').
- `author_id` (VARCHAR(64), FK `users.id`, NOT NULL, INDEX).
- `author` (VARCHAR(255), NOT NULL): Cached author display name.
- `version` (INTEGER, NOT NULL, DEFAULT 1).
- `risk_score` (DOUBLE PRECISION, NOT NULL, DEFAULT 0.0).
- `requires_human_review` (BOOLEAN, NOT NULL, DEFAULT true).
- `created_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).
- `updated_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).

### 2.4 `alternatives`
Options under evaluation for an analysis.
- `id` (VARCHAR(64), PK): Unique alternative ID (`alt-...`).
- `analysis_id` (VARCHAR(64), FK `analyses.id` ON DELETE CASCADE, NOT NULL, INDEX).
- `name` (VARCHAR(255), NOT NULL).
- `description` (TEXT, NULL).
- `origin` (VARCHAR(32), NOT NULL, DEFAULT 'human').
- `created_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).

### 2.5 `criteria`
Decision criteria for scoring alternatives.
- `id` (VARCHAR(64), PK): Unique criterion ID (`crt-...`).
- `analysis_id` (VARCHAR(64), FK `analyses.id` ON DELETE CASCADE, NOT NULL, INDEX).
- `name` (VARCHAR(255), NOT NULL).
- `description` (TEXT, NULL).
- `type` (VARCHAR(32), NOT NULL, DEFAULT 'benefit'): Enum (`benefit`, `cost`).
- `weight` (DOUBLE PRECISION, NOT NULL, DEFAULT 1.0).
- `unit` (VARCHAR(32), NULL).
- `min_threshold` (DOUBLE PRECISION, NULL).
- `created_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).

### 2.6 `evidence_items`
Evidence items linked to an analysis.
- `id` (VARCHAR(64), PK): Unique evidence ID (`evi-...`).
- `analysis_id` (VARCHAR(64), FK `analyses.id` ON DELETE CASCADE, NOT NULL, INDEX).
- `title` (VARCHAR(255), NOT NULL).
- `source` (VARCHAR(255), NOT NULL).
- `source_type` (VARCHAR(32), NOT NULL, DEFAULT 'manual').
- `kind` (VARCHAR(32), NOT NULL, DEFAULT 'document').
- `verification_status` (VARCHAR(32), NOT NULL, DEFAULT 'unverified').
- `source_language` (VARCHAR(10), NOT NULL, DEFAULT 'en').
- `translation_status` (VARCHAR(32), NOT NULL, DEFAULT 'original').
- `original_text` (TEXT, NULL).
- `notes` (TEXT, NULL).
- `url` (TEXT, NULL).
- `date` (VARCHAR(32), NULL).
- `created_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).

### 2.7 `human_reviews`
Append-only review determinations submitted by human reviewers.
- `id` (INTEGER, PK, AUTOINCREMENT): Sequential integer review ID.
- `analysis_id` (VARCHAR(64), FK `analyses.id` ON DELETE RESTRICT, NOT NULL, INDEX).
- `reviewer_id` (VARCHAR(64), FK `users.id`, NOT NULL, INDEX).
- `reviewer_name` (VARCHAR(128), NOT NULL).
- `decision` (VARCHAR(32), NOT NULL): Enum (`approved`, `rejected`, `changes_requested`).
- `comment` (TEXT, NOT NULL).
- `reviewed_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).

### 2.8 `audit_events`
Immutable, append-only compliance audit trail.
- `id` (BIGINT GENERATED ALWAYS AS IDENTITY, PK).
- `event_type` (VARCHAR(64), NOT NULL, INDEX).
- `actor_id` (VARCHAR(64), NOT NULL, INDEX).
- `target_id` (VARCHAR(64), NULL, INDEX).
- `details` (JSONB, NOT NULL, DEFAULT '{}').
- `created_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now(), INDEX).

### 2.9 `idempotency_keys`
Transactional deduplication records.
- `idempotency_key` (VARCHAR(128), PK).
- `request_fingerprint` (VARCHAR(64), NOT NULL).
- `endpoint` (VARCHAR(255), NOT NULL).
- `status` (VARCHAR(32), NOT NULL, DEFAULT 'IN_PROGRESS'): (`IN_PROGRESS`, `RESOLVED`, `FAILED`).
- `response_code` (INTEGER, NULL).
- `response_body` (JSONB, NULL).
- `created_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).
- `updated_at` (TIMESTAMPTZ, NOT NULL, DEFAULT now()).

---

## 3. Database Triggers & Immutability Enforcements

To guarantee that the audit trail cannot be manipulated even by an application bug or rogue query, Alembic migration `001_initial_schema.py` installs a PostgreSQL PL/pgSQL trigger function:

```sql
CREATE OR REPLACE FUNCTION prevent_audit_tampering()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Audit records are immutable and append-only. UPDATE and DELETE operations are strictly prohibited.';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_audit_events_immutable
BEFORE UPDATE OR DELETE ON audit_events
FOR EACH ROW
EXECUTE FUNCTION prevent_audit_tampering();
```

**Verification**:
Automated integration test `tests/test_audit_trigger.py::test_audit_events_immutability_trigger_rejects_update_and_delete` executes both `UPDATE` and `DELETE` queries directly against PostgreSQL and proves that both raise `InternalServerError` / `OperationalError` with the exact trigger rejection message.
