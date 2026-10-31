import pytest
from httpx import AsyncClient


@pytest.mark.anyio
async def test_create_analysis_with_hybrid_casing(alice_client: AsyncClient):
    """
    Verifies that POST /api/v1/analyses:
    1. Accepts hybrid request casing (snake_case language fields + camelCase domain fields).
    2. Returns HTTP 201 Created.
    3. Output schema is formatted strictly in camelCase.
    4. Evidence is guaranteed to be a non-null array.
    """
    payload = {
        "title": "Air Defense Readiness Assessment",
        "description": "Evaluating strategic air defense postures.",
        "objective": "Select optimal defense radar configuration.",
        "category": "equipment_readiness",
        "context": "Northern sector operational constraints.",
        "constraints": "Budget limit $50M.",
        "timeHorizon": "2026-2030",
        # Multilingual snake_case fields sent by frontend serialization
        "input_language": "ar",
        "document_language": "en",
        "analysis_language": "en",
        "report_language": "ar",
        "alternatives": [
            {"name": "Option A: Mobile Radar Unit", "description": "High mobility radar", "origin": "user"},
            {"name": "Option B: Fixed Phased Array", "description": "Long range fixed system", "origin": "user"}
        ],
        "criteria": [
            {"name": "Detection Range", "type": "benefit", "weight": 60.0, "unit": "km"},
            {"name": "Maintenance Cost", "type": "cost", "weight": 40.0, "unit": "USD/yr"}
        ],
        "evidence": [
            {
                "title": "Field Test Telemetry Report",
                "source": "Air Defense Command",
                "sourceType": "report",
                "kind": "fact",
                "verificationStatus": "verified",
                "source_language": "en",
                "translation_status": "human_verified",
                "originalText": "All test targets intercepted at 120km."
            }
        ]
    }

    res = await alice_client.post("/api/v1/analyses", json=payload)
    assert res.status_code == 201
    data = res.json()

    # Invariant: Output keys are strictly camelCase
    assert data["title"] == "Air Defense Readiness Assessment"
    assert data["category"] == "equipment_readiness"
    assert data["timeHorizon"] == "2026-2030"
    assert data["inputLanguage"] == "ar"
    assert data["documentLanguage"] == "en"
    assert data["reportLanguage"] == "ar"
    assert data["status"] == "draft"
    assert data["author"] == "Alice Analyst"
    assert data["authorId"] == "usr-test-alice"
    assert data["version"] == 1
    assert data["requiresHumanReview"] is True

    # Invariant: Evidence is a non-null list
    assert isinstance(data["evidence"], list)
    assert len(data["evidence"]) == 1
    ev0 = data["evidence"][0]
    assert ev0["sourceType"] == "report"
    assert ev0["verificationStatus"] == "verified"
    assert ev0["translationStatus"] == "human_verified"
    assert ev0["sourceLanguage"] == "en"


@pytest.mark.anyio
async def test_create_draft_with_empty_evidence_array(alice_client: AsyncClient):
    """
    Verifies that an empty evidence array is permitted on draft creation,
    and the returned response preserves evidence: [].
    """
    payload = {
        "title": "Draft Initial Planning",
        "objective": "Early stage brainstorming",
        "category": "general",
        "alternatives": [{"name": "Plan Alpha"}],
        "criteria": [{"name": "Feasibility", "weight": 100.0}],
        "evidence": []  # Empty list
    }

    res = await alice_client.post("/api/v1/analyses", json=payload)
    assert res.status_code == 201
    data = res.json()
    assert data["status"] == "draft"
    assert isinstance(data["evidence"], list)
    assert len(data["evidence"]) == 0
    assert data["evidence"] == []


@pytest.mark.anyio
async def test_list_analyses_pagination_shape(alice_client: AsyncClient):
    """
    Verifies that GET /api/v1/analyses returns the exact shape:
    {"items": [...], "total": number}
    """
    res = await alice_client.get("/api/v1/analyses?page=1&page_size=10")
    assert res.status_code == 200
    data = res.json()
    assert "items" in data
    assert "total" in data
    assert isinstance(data["items"], list)
    assert isinstance(data["total"], int)
    assert data["total"] >= 1


@pytest.mark.anyio
async def test_list_analyses_dual_pagination_skip_limit(alice_client: AsyncClient):
    """
    Verifies that GET /api/v1/analyses supports skip/limit parameters alongside page/page_size.
    """
    res = await alice_client.get("/api/v1/analyses?skip=0&limit=5")
    assert res.status_code == 200
    data = res.json()
    assert "items" in data
    assert "total" in data
    assert isinstance(data["items"], list)
    assert isinstance(data["total"], int)
    assert len(data["items"]) <= 5


@pytest.mark.anyio
async def test_get_analysis_by_id(alice_client: AsyncClient):
    """Verifies retrieval of a single analysis with non-null evidence list."""
    # First create
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Fetchable Target",
            "objective": "Verify GET by ID",
            "category": "general",
            "alternatives": [{"name": "A"}],
            "criteria": [{"name": "C", "weight": 100.0}]
        }
    )
    analysis_id = create_res.json()["id"]

    # Fetch
    get_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}")
    assert get_res.status_code == 200
    data = get_res.json()
    assert data["id"] == analysis_id
    assert data["title"] == "Fetchable Target"
    assert isinstance(data["evidence"], list)


@pytest.mark.anyio
async def test_get_analysis_not_found(alice_client: AsyncClient):
    """Verifies that non-existent analysis ID returns 404 with unified error envelope."""
    res = await alice_client.get("/api/v1/analyses/anl-non-existent-999")
    assert res.status_code == 404
    body = res.json()
    assert "error" in body
    assert body["error"]["code"] == "NOT_FOUND"
    assert "anl-non-existent-999" in body["error"]["message"]


@pytest.mark.anyio
async def test_sec01_object_level_authorization_and_horizontal_isolation(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    admin_client: AsyncClient,
    client: AsyncClient,
    db_session,
):
    """
    SEC-01 Regression: Enforces shared, server-side analysis object-level authorization
    across GET /api/v1/analyses/{id}, GET /api/v1/analyses, and governance endpoints:
    1. Unauthenticated users receive 401 on GET /api/v1/analyses/{id}.
    2. Analysts cannot access another analyst's private draft or reviewed analysis (horizontal isolation).
    3. Reviewers cannot inspect another analyst's private unsubmitted initial draft (403).
    4. Reviewers can access submitted/awaiting_review/reviewed analyses (200).
    5. Administrators retain governance visibility across all analyses (200).
    6. Unsupported roles (e.g., observer/viewer) are rejected with 403 FORBIDDEN_ROLE.
    """
    from datetime import datetime, timedelta, timezone
    from httpx import ASGITransport, AsyncClient as HttpxAsyncClient
    from app.core.config import settings
    from app.core.security import generate_opaque_session_token, hash_password, hash_session_token
    from app.main import app
    from app.models.session import Session
    from app.models.user import User

    now = datetime.now(timezone.utc)

    # Seed a second analyst (sec01_analyst_2) and an unsupported role user (sec01_observer)
    for uid, uname, urole in [
        ("usr-test-sec01-analyst2", "sec01_analyst_2", "analyst"),
        ("usr-test-sec01-observer", "sec01_observer", "observer"),
    ]:
        existing = await db_session.get(User, uid)
        if not existing:
            db_session.add(
                User(
                    id=uid,
                    username=uname,
                    display_name=uname,
                    role=urole,
                    hashed_password=hash_password("pass_123456"),
                    is_active=True,
                )
            )
        else:
            existing.role = urole
            existing.is_active = True
    await db_session.flush()

    charlie_token = generate_opaque_session_token()
    dave_token = generate_opaque_session_token()
    db_session.add_all(
        [
            Session(
                id=f"ses-charlie-{charlie_token[:8]}",
                token_hash=hash_session_token(charlie_token),
                user_id="usr-test-sec01-analyst2",
                created_at=now,
                last_activity_at=now,
                expires_at=now + timedelta(hours=4),
                is_revoked=False,
            ),
            Session(
                id=f"ses-dave-{dave_token[:8]}",
                token_hash=hash_session_token(dave_token),
                user_id="usr-test-sec01-observer",
                created_at=now,
                last_activity_at=now,
                expires_at=now + timedelta(hours=4),
                is_revoked=False,
            ),
        ]
    )
    await db_session.commit()

    # Alice creates a private initial draft
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Alice Confidential Draft Analysis",
            "objective": "Evaluate classified perimeter defense sensors",
            "category": "equipment_readiness",
            "alternatives": [{"name": "Sensor X"}, {"name": "Sensor Y"}],
            "criteria": [{"name": "Detection Range", "weight": 100.0}],
        },
    )
    assert create_res.status_code == 201
    analysis_id = create_res.json()["id"]

    # 1. Unauthenticated caller -> 401
    unauth_res = await client.get(f"/api/v1/analyses/{analysis_id}")
    assert unauth_res.status_code == 401
    assert unauth_res.json()["error"]["code"] == "UNAUTHORIZED"

    # 2. Reviewer Bob cannot inspect Alice's private unsubmitted initial draft (status='draft', version=1) -> 403
    bob_draft_res = await bob_client.get(f"/api/v1/analyses/{analysis_id}")
    assert bob_draft_res.status_code == 403
    bob_list_res = await bob_client.get("/api/v1/analyses")
    assert bob_list_res.status_code == 200
    assert analysis_id not in [item["id"] for item in bob_list_res.json()["items"]]

    # 3. Administrator can inspect Alice's private draft -> 200
    admin_draft_res = await admin_client.get(f"/api/v1/analyses/{analysis_id}")
    assert admin_draft_res.status_code == 200
    assert admin_draft_res.json()["id"] == analysis_id

    transport = ASGITransport(app=app)
    async with HttpxAsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies={settings.SESSION_COOKIE_NAME: charlie_token},
    ) as charlie_client, HttpxAsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies={settings.SESSION_COOKIE_NAME: dave_token},
    ) as dave_client:
        # 4. Analyst Charlie cannot access Alice's draft by direct ID or list -> 403
        charlie_draft_res = await charlie_client.get(f"/api/v1/analyses/{analysis_id}")
        assert charlie_draft_res.status_code == 403
        charlie_list_res = await charlie_client.get("/api/v1/analyses")
        assert charlie_list_res.status_code == 200
        assert analysis_id not in [item["id"] for item in charlie_list_res.json()["items"]]

        # 5. Unsupported role (observer_dave) is rejected with 403 FORBIDDEN_ROLE on both detail and list
        dave_detail_res = await dave_client.get(f"/api/v1/analyses/{analysis_id}")
        assert dave_detail_res.status_code == 403
        assert dave_detail_res.json()["error"]["code"] == "FORBIDDEN_ROLE"
        dave_list_res = await dave_client.get("/api/v1/analyses")
        assert dave_list_res.status_code == 403
        assert dave_list_res.json()["error"]["code"] == "FORBIDDEN_ROLE"

        # 6. Alice submits her analysis -> Reviewer Bob can now access it (200), but Analyst Charlie still cannot (403)
        sub_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/submit")
        assert sub_res.status_code == 200

        bob_sub_res = await bob_client.get(f"/api/v1/analyses/{analysis_id}")
        assert bob_sub_res.status_code == 200
        assert bob_sub_res.json()["status"] == "awaiting_review"

        charlie_sub_res = await charlie_client.get(f"/api/v1/analyses/{analysis_id}")
        assert charlie_sub_res.status_code == 403
        charlie_sub_list = await charlie_client.get("/api/v1/analyses")
        assert analysis_id not in [item["id"] for item in charlie_sub_list.json()["items"]]

