# Database Schema — PROPOSED (no migrations created)

Target: Supabase PostgreSQL. Conventions:
- `id uuid primary key default gen_random_uuid()`.
- `created_at`/`updated_at timestamptz not null default now()`, with an updated_at trigger.
- Soft delete via `deleted_at` where noted.
- RLS is enabled on every `public` table.

| Table | Key columns | FKs / delete behavior | Constraints / indexes | RLS |
|---|---|---|---|---|
| profiles | id (= auth.users.id), display_name, locale ar\|en | auth.users ON DELETE CASCADE | — | read self; admin read all |
| user_roles | user_id, role enum(analyst, reviewer, administrator) | profiles CASCADE | unique(user_id, role) | read self; writes by server only |
| analyses | owner_id, title, objective, description, category enum, context, constraints, time_horizon, status enum, input/analysis/report_language, version int, deleted_at | owner → profiles RESTRICT | idx(owner_id, status), idx(updated_at desc) | member or reviewer read; owner/editor write |
| analysis_members | analysis_id, user_id, role enum(owner, editor, viewer, reviewer) | analyses CASCADE, profiles CASCADE | pk(analysis_id, user_id) | members read |
| alternatives | analysis_id, name, description, origin | analyses CASCADE | unique(analysis_id, name) | via analysis |
| criteria | analysis_id, name, type benefit\|cost, weight numeric(5,2) 0–100, unit, min_threshold | analyses CASCADE | unique(analysis_id, name); weight sum is enforced in the API | via analysis |
| criterion_values | alternative_id, criterion_id, raw_value numeric null, evidence_id null | CASCADE; evidence SET NULL | pk(alternative_id, criterion_id) | via analysis |
| evidence_sources | analysis_id, title, publisher, url, source_type, published_at, accessed_at, source_language, kind fact\|assumption, verification_status, translation_status, original_text, notes, file_path, file_sha256, created_by | analyses CASCADE | unique(analysis_id, file_sha256) where not null; idx(analysis_id) | via analysis |
| evidence_translations | evidence_id, language, text, status | evidence CASCADE | unique(evidence_id, language) | via analysis |
| evidence_claims | evidence_id, statement, passage, classification fact\|estimate\|hypothesis\|unknown | evidence CASCADE | idx(evidence_id) | via analysis |
| indicators | analysis_id, category, entity, name, definition, unit | analyses CASCADE | unique(analysis_id, entity, name) | via analysis |
| indicator_observations | indicator_id, period, value numeric null, evidence_id, limitations | indicator CASCADE; evidence RESTRICT | unique(indicator_id, period) | via analysis |
| findings | analysis_id, kind, statement, confidence enum, relevance, verified_at, review_status | analyses CASCADE | — | via analysis |
| finding_evidence | finding_id, evidence_id, relation supports\|contradicts | CASCADE both | pk(finding_id, evidence_id, relation) | via analysis |
| evaluation_runs | analysis_id, method, method_version, inputs_hash, status, results jsonb, sensitivity jsonb, computed_at | analyses CASCADE | idx(analysis_id, computed_at desc) | read via analysis; server writes |
| reviews | analysis_id, reviewer_id, decision, comments, reviewed_at | analyses CASCADE; reviewer RESTRICT | check reviewer ≠ owner (enforced in the API) | read via analysis; insert by reviewer |
| reports | analysis_id, evaluation_run_id, language, format, status, storage_path, generated_by, generated_at | analyses CASCADE; run RESTRICT | idx(analysis_id) | via analysis |
| audit_events | actor_id, action, entity_type, entity_id, analysis_id null, details jsonb, ip_hash, at | no FK cascade (keeps history) | idx(analysis_id, at), idx(actor_id, at); append-only (no UPDATE/DELETE grants) | admin read only |

Ownership: `analyses.owner_id` plus `analysis_members`. Child tables inherit access through `analysis_id`, using a `security definer` helper `can_read_analysis(uuid)` / `can_edit_analysis(uuid)`.
Roles live only in `user_roles`, never on `profiles`, and are checked with a `has_role()` security-definer function.
Out of MVP: strategic_assessments (it can map onto analyses + indicators + findings), defense_systems, agents and workflows.
