# API Contract v1 — ALL ENDPOINTS PROPOSED

Nothing in this document is implemented or tested. The base path is `/api/v1`, and JSON fields use snake_case (see §10 for the frontend mapping).

## Conventions
- Auth: `Authorization: Bearer <Supabase access token>` on every endpoint except `/health`.
- Roles: `analyst`, `reviewer`, `administrator`. Resource access means the caller is the owner or an analysis member.
- Pagination: `?limit=1..100 (default 20)&cursor=<opaque>` → `{ items, next_cursor, total? }`.
- IDs are UUIDv4. Timestamps are RFC 3339 UTC.
- Error envelope: `{ error: { code, message, details?, request_id } }`.
- Common errors: 401 unauthenticated, 403 forbidden, 404 not found or not visible (no existence leak), 422 validation, 429 rate limited, 500 internal.

## 1. Health
| Method | Path | Auth | Response |
|---|---|---|---|
| GET | /health | none | `{ status: "ok", version, time }` |
| GET | /health/ready | none (internal network only via Nginx) | `{ db: "ok"\|"fail" }` → 200/503 |

## 2. Identity
| GET | /me | any user | `{ id, email, display_name, roles[], locale }` |
|---|---|---|---|

## 3. Analyses
| Method | Path | Permission | Request | Response | Errors |
|---|---|---|---|---|---|
| POST | /analyses | analyst | `CreateAnalysisRequest` (title 1–200, objective 1–4000, category enum, alternatives ≥2, criteria ≥1 with weights summing to 100±0.01, languages ISO-639-1) | 201 `Analysis` | 422 |
| GET | /analyses | any user; returns only visible analyses | `?status&category&limit&cursor` | `{ items: AnalysisSummary[], next_cursor, total }` | — |
| GET | /analyses/{id} | owner/member/reviewer assigned | — | `Analysis` | 404 |
| PATCH | /analyses/{id} | owner/editor; status must be `draft` or `returned` | partial, with `If-Match: <version>` | `Analysis` | 409 version conflict, 422 |
| POST | /analyses/{id}/alternatives | owner/editor | `{ alternatives: AlternativeInput[] }` | `Alternative[]` | 422 |

## 4. Evidence
| POST | /analyses/{id}/evidence | owner/editor | `{ title, source, source_type, url?(http/https), date?, kind: fact\|assumption, source_language?, original_text? (≤200k chars), notes? }` | 201 `Evidence` |
|---|---|---|---|---|
| GET | /analyses/{id}/evidence | visible | paginated | `{ items: Evidence[] }` |
| GET | /evidence/{evidence_id} | visible via analysis | — | `Evidence` |
| POST | /analyses/{id}/evidence/{eid}/file | owner/editor | multipart; PDF/DOCX/TXT/PNG/JPG/WEBP; ≤20 MB | 201 `{ file_id, sha256 }` | 413, 415 |
| GET | /evidence/{eid}/file-url | visible | — | `{ url, expires_at }` (signed, 5 min) |

## 5. Evaluation
| POST | /analyses/{id}/evaluate | owner/editor | `{ method: "weighted_sum" }` | 202 `{ analysis_id, job_id, status: "processing" }` |
|---|---|---|---|---|
| GET | /analyses/{id}/results | visible | — | `{ method, method_version, computed_at, results: EvaluationResult[], sensitivity: SensitivityScenario[] }` or 409 when not computed |

The calculation must be deterministic and reproducible from stored inputs. AI is never used to produce scores.

## 6. Review workflow
| POST | /analyses/{id}/submit | owner | — | `Analysis` (status `awaiting_review`) | 409 invalid transition |
|---|---|---|---|---|---|
| POST | /analyses/{id}/review | reviewer, not the owner | `{ decision: approved\|rejected\|changes_requested, comments 1–4000 }` | 201 `HumanReview` | 403, 409 |
| GET | /analyses/{id}/reviews | visible | — | `HumanReview[]` |

Allowed transitions: draft→submitted→processing→completed→awaiting_review→reviewed. Any review state can go to returned→draft.

## 7. Reports
| POST | /analyses/{id}/reports | owner/editor | `{ language: "ar"\|"en", format: "json"\|"pdf" }` | 202 `{ report_id, status }` |
|---|---|---|---|---|
| GET | /analyses/{id}/report?report_language= | visible | — | `Report` (sections with provenance) — keeps the existing frontend call |
| GET | /reports/{report_id} | visible | — | `ReportMeta` incl. signed `download_url` when ready |

## 8. Audit (admin)
| GET | /audit-events | administrator | `?analysis_id&actor&from&to&limit&cursor` | paginated `AuditEvent` |
|---|---|---|---|---|

## 9. OpenAPI plan
- Pydantic v2 models are the single source of truth, and FastAPI serves `/api/v1/openapi.json`.
- CI exports the spec, runs `openapi-spec-validator`, and diffs against the committed `docs/openapi.json`. A breaking diff fails the build unless the version changes.
- The frontend types can later be generated with `openapi-typescript` into `src/lib/api/generated.ts`. The generated types are compared with `src/types/domain.ts`, not swapped in blindly.

## 10. Existing frontend contract and mismatches
Existing calls: src/lib/api/analyses.ts, src/lib/api/platform.ts (contract list `API_CONTRACT`), src/lib/api/strategic.ts (no requests).

| # | Mismatch | Smallest compatible change (not implemented) |
|---|---|---|
| 1 | The client sends `credentials: "include"` and no Authorization header. Supabase Auth requires a bearer token | Add an optional token provider to `apiRequest` that sets `Authorization`; switch to `credentials: "omit"` |
| 2 | Mixed casing: the frontend sends camelCase for most fields and snake_case only for language fields; responses are typed camelCase | Pick one: either FastAPI uses `alias_generator=to_camel` with `populate_by_name`, or the client gets a single case-mapper in client.ts. Recommended: camelCase aliases in FastAPI so `domain.ts` stays unchanged |
| 3 | `ListAnalysesResponse` has `{items,total}` and no cursor | Add an optional `nextCursor` and keep `total` |
| 4 | `review` is posted directly; there is no submit step | Add `analysesApi.submit`; keep `review` |
| 5 | `evaluate` expects `{analysisId,status}` synchronously | The 202 body matches; add a `getResults` call |
| 6 | Error body is ignored apart from the status code | Read `error.code`/`request_id` into `ApiError.details` (already captured) |
| 7 | No `/me` or `/health` call | Add `platformApi.me()` and `health()` |
| 8 | Strategic assessment, defense, agents and workflows endpoints are outside MVP scope | Keep them listed as PROPOSED. The backend does not implement them in MVP |
| 9 | Missing 409/413/415/429 in `ApiErrorKind` | Add `conflict`, `payload_too_large`, `unsupported_media`, `rate_limited` |
