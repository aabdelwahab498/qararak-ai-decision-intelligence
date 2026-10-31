# API Contract Specification — Backend Phase 1

This document defines the wire protocol, route contracts, request/response shapes, casing rules, and error envelopes implemented in the **Backend Phase 1 Scaffold**.

---

## 1. Global Conventions

### 1.1 Wire Casing Rules
- **Outbound Responses**: Strictly camelCase for all domain and metadata fields (e.g., `displayName`, `timeHorizon`, `minThreshold`, `reviewedAt`, `requiresHumanReview`).
- **Inbound Create Requests**: Supports the frontend's existing **hybrid casing** contract without requiring frontend modifications:
  - Language fields: snake_case (e.g., `input_language`, `document_language`, `analysis_language`, `report_language`).
  - Domain fields: camelCase (e.g., `timeHorizon`, `minThreshold`, `sourceType`, `verificationStatus`, `originalText`).
  - The backend Pydantic models use `validation_alias=AliasChoices(...)` to seamlessly accept either casing style.
- **List Envelopes**: Always returned as `{"items": [...], "total": <integer>}`.
- **Evidence Array**: Non-null guarantee. If an analysis has no evidence items, it returns an empty array `[]`, never `null`.

### 1.2 Enumerations
- **Analysis Statuses**: `draft`, `submitted`, `processing`, `completed`, `failed`, `awaiting_review`, `reviewed`.
- **Review Decisions**: `approved`, `rejected`, `changes_requested`.
- **User Roles**: `administrator`, `analyst`, `reviewer`, `viewer`.

### 1.3 Uniform Error Envelope
All error responses (including 400, 401, 403, 404, 409, 422, and 500) return the standard JSON envelope:
```json
{
  "error": {
    "code": "STRING_ERROR_CODE",
    "message": "Human-readable explanation of error"
  }
}
```

---

## 2. Authentication & Session Endpoints

### 2.1 POST /auth/login
Authenticates a user and establishes a server-side session.

**Request:**
```json
{
  "username": "analyst_alice",
  "password": "valid_password"
}
```

**Response (200 OK):**
```json
{
  "user": {
    "id": "usr-alice",
    "username": "analyst_alice",
    "displayName": "Alice Analyst",
    "role": "analyst",
    "isActive": true,
    "createdAt": "2026-10-14T10:00:00Z"
  },
  "sessionId": "sess-a1b2c3d4...",
  "expiresAt": "2026-10-15T10:00:00Z"
}
```
*Sets `Set-Cookie: session_id=...; Path=/; HttpOnly; SameSite=Lax`.*

### 2.2 POST /auth/logout
Revokes the current server-side session.

**Response (200 OK):**
```json
{
  "message": "Successfully logged out"
}
```
*Sets `Set-Cookie: session_id=; Path=/; Max-Age=0`.*

### 2.3 GET /api/v1/me
Returns profile of the authenticated user. Supports both session cookie and `Authorization: Bearer <token>` header.

**Response (200 OK):**
```json
{
  "id": "usr-alice",
  "username": "analyst_alice",
  "displayName": "Alice Analyst",
  "role": "analyst",
  "isActive": true,
  "createdAt": "2026-10-14T10:00:00Z"
}
```

---

## 3. Analysis Management Endpoints

### 3.1 POST /api/v1/analyses
Creates a new analysis draft. Accepts optional `Idempotency-Key` header.

**Headers:**
- `Cookie: session_id=...`
- `Origin: http://localhost:3000`
- `Idempotency-Key: idem-12345` (optional)

**Request Body (Hybrid Casing):**
```json
{
  "title": "Tactical Radar Procurement Assessment",
  "objective": "Select optimal mobile 3D radar battery",
  "category": "radar_systems",
  "timeHorizon": "medium_term",
  "input_language": "en",
  "document_language": "en",
  "analysis_language": "en",
  "report_language": "en",
  "alternatives": [
    {"name": "Vendor A - Sentinel 400", "description": "High mobility S-band"},
    {"name": "Vendor B - SkyGuard 3D", "description": "Extended range L-band"}
  ],
  "criteria": [
    {"name": "Detection Range", "type": "benefit", "weight": 40.0, "minThreshold": 250.0},
    {"name": "Procurement Cost", "type": "cost", "weight": 60.0}
  ],
  "evidence": []
}
```

**Response (201 Created):**
```json
{
  "id": "anl-8b3c4d9e1f2a",
  "title": "Tactical Radar Procurement Assessment",
  "description": null,
  "objective": "Select optimal mobile 3D radar battery",
  "category": "radar_systems",
  "context": null,
  "constraints": null,
  "timeHorizon": "medium_term",
  "status": "draft",
  "inputLanguage": "en",
  "documentLanguage": "en",
  "analysisLanguage": "en",
  "reportLanguage": "en",
  "author": "Alice Analyst",
  "authorId": "usr-alice",
  "version": 1,
  "riskScore": 0.0,
  "requiresHumanReview": true,
  "createdAt": "2026-10-14T10:15:00Z",
  "updatedAt": "2026-10-14T10:15:00Z",
  "evidence": [],
  "alternatives": [
    {"id": "alt-111", "name": "Vendor A - Sentinel 400", "description": "High mobility S-band", "origin": "human"}
  ],
  "criteria": [
    {"id": "crt-222", "name": "Detection Range", "description": null, "type": "benefit", "weight": 40.0, "unit": null, "minThreshold": 250.0}
  ],
  "review": null
}
```

### 3.2 GET /api/v1/analyses
Lists analyses with pagination and filtering. Supports dual pagination models: `skip`/`limit` (offset-based) and `page`/`page_size` (page-based).

**Query Parameters:**
- `page`: integer (1-based, default `1`)
- `page_size`: integer (default `50`, max `100`)
- `skip`: integer (0-based, optional, overrides `page` if provided)
- `limit`: integer (optional, max `100`, overrides `page_size` if provided)
- `status`: string (optional filter)
- `category`: string (optional filter)

**Response (200 OK):**
```json
{
  "items": [
    {
      "id": "anl-8b3c4d9e1f2a",
      "title": "Tactical Radar Procurement Assessment",
      "status": "draft",
      "author": "Alice Analyst",
      "evidence": [],
      "alternatives": [...],
      "criteria": [...],
      "review": null,
      "createdAt": "2026-10-14T10:15:00Z",
      "updatedAt": "2026-10-14T10:15:00Z"
    }
  ],
  "total": 1
}
```

### 3.3 GET /api/v1/analyses/{id}
Retrieves a single analysis by its identifier.

**Response (200 OK):** Identical shape to `POST /api/v1/analyses` (201 response).

### 3.4 POST /api/v1/analyses/{id}/submit
Submits a draft analysis for human review.

**Validation Preconditions:**
1. Only the author or an administrator may submit.
2. Must have at least 2 alternatives.
3. Must have at least 1 criterion.
4. Status must currently be `draft`.

**Response (200 OK):**
```json
{
  "id": "anl-8b3c4d9e1f2a",
  "status": "awaiting_review",
  "submittedAt": "2026-10-14T10:20:00Z",
  "message": "Analysis submitted successfully and queued for human review."
}
```

---

## 4. Human Review & Audit Endpoints

### 4.1 POST /api/v1/analyses/{id}/review
Submits an approval, rejection, or changes requested decision.

**Security Constraints:**
- Must have role `reviewer` or `administrator`.
- **Separation of Duties (SoD)**: The analysis author cannot review their own analysis, even if they hold reviewer credentials.
- Client-supplied `reviewerName` is discarded; reviewer identity is derived solely from the authenticated session.
- Analysis must currently have status `awaiting_review`. Concurrency conflicts return `409 Conflict`.

**Request Body:**
```json
{
  "decision": "approved",
  "comment": "All criteria and radar thresholds meet operational specs."
}
```

**Response (200 OK):**
```json
{
  "id": 1,
  "analysisId": "anl-8b3c4d9e1f2a",
  "reviewerId": "usr-bob",
  "reviewerName": "Bob Reviewer",
  "decision": "approved",
  "comment": "All criteria and radar thresholds meet operational specs.",
  "comments": "All criteria and radar thresholds meet operational specs.",
  "reviewedAt": "2026-10-14T10:30:00Z"
}
```

### 4.2 GET /api/v1/analyses/{id}/reviews
Lists the complete, append-only history of reviews for an analysis.

**Response (200 OK):**
```json
{
  "items": [
    {
      "id": 1,
      "analysisId": "anl-8b3c4d9e1f2a",
      "reviewerId": "usr-bob",
      "reviewerName": "Bob Reviewer",
      "decision": "approved",
      "comment": "All criteria and radar thresholds meet operational specs.",
      "comments": "All criteria and radar thresholds meet operational specs.",
      "reviewedAt": "2026-10-14T10:30:00Z"
    }
  ],
  "total": 1
}
```
