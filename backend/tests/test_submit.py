import pytest
from httpx import AsyncClient


@pytest.mark.anyio
async def test_submit_valid_analysis_transitions_to_awaiting_review(alice_client: AsyncClient):
    """
    Verifies that an analysis meeting all preconditions (objective, >= 2 alternatives, >= 1 criterion)
    transitions cleanly from 'draft' to 'awaiting_review'.
    """
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Submittable Analysis",
            "objective": "Complete pre-flight requirements",
            "category": "logistics",
            "alternatives": [{"name": "Route 1"}, {"name": "Route 2"}],
            "criteria": [{"name": "Speed", "weight": 100.0}],
            "evidence": [{"title": "Weather Data", "source": "Met Office", "sourceType": "dataset"}]
        }
    )
    analysis_id = create_res.json()["id"]

    submit_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/submit")
    assert submit_res.status_code == 200
    data = submit_res.json()
    assert data["analysisId"] == analysis_id
    assert data["status"] == "awaiting_review"


@pytest.mark.anyio
async def test_submit_fewer_than_two_alternatives_rejected(alice_client: AsyncClient):
    """Verifies that submitting with fewer than 2 alternatives returns 422 Validation Error."""
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Incomplete Alternatives",
            "objective": "Missing second alternative",
            "category": "general",
            "alternatives": [{"name": "Only One Alt"}],
            "criteria": [{"name": "Cost", "weight": 100.0}],
        }
    )
    analysis_id = create_res.json()["id"]

    res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/submit")
    assert res.status_code == 422
    body = res.json()
    assert body["error"]["code"] == "VALIDATION_ERROR"
    assert "at least 2 alternatives" in body["error"]["message"].lower()


@pytest.mark.anyio
async def test_submit_by_non_author_blocked(alice_client: AsyncClient, charlie_client: AsyncClient):
    """
    Verifies that a user who is not the author (Charlie) cannot submit Alice's draft analysis (HTTP 403).
    """
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Alice's Secret Draft",
            "objective": "Restricted",
            "category": "general",
            "alternatives": [{"name": "A1"}, {"name": "A2"}],
            "criteria": [{"name": "C1", "weight": 100.0}]
        }
    )
    analysis_id = create_res.json()["id"]

    # Charlie attempts to submit
    res = await charlie_client.post(f"/api/v1/analyses/{analysis_id}/submit")
    assert res.status_code == 403
    body = res.json()
    assert body["error"]["code"] == "FORBIDDEN"
    assert "author" in body["error"]["message"].lower()


@pytest.mark.anyio
async def test_submit_already_submitted_analysis_rejected(alice_client: AsyncClient):
    """Verifies that submitting an already submitted analysis raises 409 Conflict."""
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Double Submit Target",
            "objective": "Check 409 conflict",
            "category": "general",
            "alternatives": [{"name": "A1"}, {"name": "A2"}],
            "criteria": [{"name": "C1", "weight": 100.0}]
        }
    )
    analysis_id = create_res.json()["id"]

    # First submit succeeds
    res1 = await alice_client.post(f"/api/v1/analyses/{analysis_id}/submit")
    assert res1.status_code == 200

    # Second submit fails with 409
    res2 = await alice_client.post(f"/api/v1/analyses/{analysis_id}/submit")
    assert res2.status_code == 409
    body = res2.json()
    assert body["error"]["code"] == "CONFLICT"
