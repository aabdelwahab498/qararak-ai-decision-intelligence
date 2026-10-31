import pytest
from httpx import AsyncClient
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.analysis import Analysis


import uuid

@pytest.mark.anyio
async def test_idempotent_replay_returns_cached_response(alice_client: AsyncClient, db_session: AsyncSession):
    """
    Verifies that replaying a request with the same Idempotency-Key returns
    the cached response without creating duplicate database records.
    """
    uid = uuid.uuid4().hex[:8]
    key = f"idem-key-phase1-{uid}"
    title = f"Idempotent Tactical Evaluation {uid}"
    payload = {
        "title": title,
        "objective": "Verify deduplication in Phase 1 scaffold",
        "category": "equipment_readiness",
        "alternatives": [{"name": "A"}, {"name": "B"}],
        "criteria": [{"name": "Weight", "weight": 100.0}],
    }

    headers = {"Idempotency-Key": key}

    # First call: Executes creation
    res1 = await alice_client.post("/api/v1/analyses", json=payload, headers=headers)
    assert res1.status_code == 201
    analysis_id = res1.json()["id"]

    # Second call (Replay): Must return identical response
    res2 = await alice_client.post("/api/v1/analyses", json=payload, headers=headers)
    assert res2.status_code == 200 or res2.status_code == 201
    assert res2.json()["id"] == analysis_id

    # Verify database has exactly 1 analysis with this title
    stmt = select(func.count(Analysis.id)).where(Analysis.title == title)
    count = (await db_session.execute(stmt)).scalar_one()
    assert count == 1, f"Expected exactly 1 analysis record, found {count}"


@pytest.mark.anyio
async def test_idempotency_key_reuse_with_conflicting_payload_rejected(alice_client: AsyncClient):
    """
    Verifies that reusing an existing idempotency key with an altered payload
    is detected via fingerprint mismatch and rejected with HTTP 422.
    """
    key = "idem-key-phase1-conflict-002"
    payload_orig = {
        "title": "Original Analysis",
        "objective": "Initial run",
        "category": "general",
        "alternatives": [{"name": "A"}],
        "criteria": [{"name": "C", "weight": 100.0}],
    }

    payload_altered = {
        "title": "Altered Analysis",
        "objective": "Tampered payload",
        "category": "general",
        "alternatives": [{"name": "A"}],
        "criteria": [{"name": "C", "weight": 100.0}],
    }

    # Execute original
    res1 = await alice_client.post("/api/v1/analyses", json=payload_orig, headers={"Idempotency-Key": key})
    assert res1.status_code == 201

    # Replay with altered payload must fail with 422
    res2 = await alice_client.post("/api/v1/analyses", json=payload_altered, headers={"Idempotency-Key": key})
    assert res2.status_code == 422
    body = res2.json()
    assert "error" in body
    assert body["error"]["code"] == "IDEMPOTENCY_PAYLOAD_MISMATCH"
