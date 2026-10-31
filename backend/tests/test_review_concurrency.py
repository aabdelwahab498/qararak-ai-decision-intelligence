import asyncio
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis import Analysis
from app.models.review import HumanReview
from app.models.user import User


@pytest.mark.anyio
async def test_separation_of_duties_prevents_author_self_approval(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    db_session: AsyncSession
):
    """
    Verifies that even if an author possesses reviewer privileges, they cannot
    review or approve their own analysis (HTTP 403 Separation of Duties violation).
    Also proves that an independent reviewer CAN approve the analysis.
    """
    # 1. Alice creates analysis
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Alice Defense Posture",
            "objective": "Border Surveillance",
            "category": "strategic_planning",
            "alternatives": [{"name": "Plan A"}, {"name": "Plan B"}],
            "criteria": [{"name": "Effectiveness", "weight": 100.0}],
        }
    )
    analysis_id = create_res.json()["id"]

    # 2. Alice submits it
    await alice_client.post(f"/api/v1/analyses/{analysis_id}/submit")

    # 3. Promote Alice in DB to 'reviewer' role to explicitly test Separation of Duties
    stmt_usr = select(User).where(User.id == "usr-test-alice")
    res_usr = await db_session.execute(stmt_usr)
    alice_user = res_usr.scalars().first()
    original_role = alice_user.role
    alice_user.role = "reviewer"
    await db_session.commit()

    try:
        # Alice attempts self-approval with verified 'reviewer' role
        review_res = await alice_client.post(
            f"/api/v1/analyses/{analysis_id}/review",
            json={"decision": "approved", "comment": "Author self-approval attempt."}
        )
        # Blocked strictly by service-level Separation of Duties
        assert review_res.status_code == 403
        body = review_res.json()
        assert "error" in body
        assert body["error"]["code"] == "SEPARATION_OF_DUTIES_VIOLATION"
        assert "separation of duties" in body["error"]["message"].lower()

        # 4. Independent authorized reviewer (Bob) can review and approve it
        bob_res = await bob_client.post(
            f"/api/v1/analyses/{analysis_id}/review",
            json={"decision": "approved", "comment": "Independent approval by Bob."}
        )
        assert bob_res.status_code == 200
        assert bob_res.json()["decision"] == "approved"
        assert bob_res.json()["reviewerName"] == "Bob Reviewer"

    finally:
        # Restore Alice's original role
        alice_user.role = original_role
        await db_session.commit()


@pytest.mark.anyio
async def test_concurrent_review_conflict_race(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    charlie_client: AsyncClient,
    db_session: AsyncSession
):
    """
    Simulates two authorized reviewers (Bob and Charlie) submitting conflicting reviews
    simultaneously against the exact same analysis.
    Verifies that:
    1. Exactly one reviewer commits successfully (status becomes 'reviewed').
    2. Exactly one reviewer receives a deterministic 409 Conflict with code 'REVIEW_CONFLICT'.
    3. The human_reviews table contains exactly 1 row.
    4. The analysis version is incremented exactly once.
    """
    # 1. Alice creates and submits analysis
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Tactical Deployment Conflict Test",
            "objective": "Resolve concurrent reviews",
            "category": "equipment_readiness",
            "alternatives": [{"name": "Alt 1"}, {"name": "Alt 2"}],
            "criteria": [{"name": "Readiness", "weight": 100.0}],
        }
    )
    analysis_id = create_res.json()["id"]
    await alice_client.post(f"/api/v1/analyses/{analysis_id}/submit")

    # 2. Launch concurrent review requests
    async def bob_review():
        return await bob_client.post(
            f"/api/v1/analyses/{analysis_id}/review",
            json={"decision": "approved", "comment": "Approved by Bob."}
        )

    async def charlie_review():
        return await charlie_client.post(
            f"/api/v1/analyses/{analysis_id}/review",
            json={"decision": "rejected", "comment": "Rejected by Charlie."}
        )

    responses = await asyncio.gather(bob_review(), charlie_review())

    status_codes = [r.status_code for r in responses]
    assert 200 in status_codes, f"Expected a winning 200 OK, got {status_codes}"
    assert 409 in status_codes, f"Expected a losing 409 Conflict, got {status_codes}"

    # Verify winning vs losing payloads
    winner_res = [r for r in responses if r.status_code == 200][0]
    loser_res = [r for r in responses if r.status_code == 409][0]

    assert winner_res.json()["decision"] in ("approved", "rejected")
    loser_body = loser_res.json()
    assert loser_body["error"]["code"] == "REVIEW_CONFLICT"
    assert "already finalized" in loser_body["error"]["message"].lower()

    # 3. Database consistency verification
    stmt = select(HumanReview).where(HumanReview.analysis_id == analysis_id)
    reviews_in_db = (await db_session.execute(stmt)).scalars().all()
    assert len(reviews_in_db) == 1, f"Expected exactly 1 review in DB, found {len(reviews_in_db)}"

    stmt_anl = select(Analysis).where(Analysis.id == analysis_id)
    final_analysis = (await db_session.execute(stmt_anl)).scalars().first()
    assert final_analysis.status == "reviewed"
    assert final_analysis.version == 2


@pytest.mark.anyio
async def test_forged_reviewer_name_ignored(alice_client: AsyncClient, bob_client: AsyncClient):
    """
    Verifies that a client supplying a forged 'reviewerName' in the JSON body is ignored;
    the backend derives the reviewer's identity strictly from verified session context.
    """
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Identity Forgery Probe",
            "objective": "Verify server identity enforcement",
            "category": "general",
            "alternatives": [{"name": "A"}, {"name": "B"}],
            "criteria": [{"name": "C", "weight": 100.0}]
        }
    )
    analysis_id = create_res.json()["id"]
    await alice_client.post(f"/api/v1/analyses/{analysis_id}/submit")

    # Bob submits with a forged display name claiming to be "General Commander 99"
    res = await bob_client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={
            "decision": "approved",
            "comment": "Legitimate comments",
            "reviewerName": "General Commander 99"  # Forged client claim
        }
    )
    assert res.status_code == 200
    data = res.json()
    assert data["reviewerId"] == "usr-test-bob"
    assert data["reviewerName"] == "Bob Reviewer"  # Server-derived identity
    assert data["reviewerName"] != "General Commander 99"
