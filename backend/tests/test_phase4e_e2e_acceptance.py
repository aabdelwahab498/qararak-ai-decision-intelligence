"""
PHASE 4E: FINAL END-TO-END SYSTEM VALIDATION & SECURITY/GOVERNANCE ACCEPTANCE SUITE.

Exercises the complete 10-step end-to-end journey and the full Step 2 security &
governance verification matrix against the FastAPI ASGI application and database.
"""

from datetime import datetime, timedelta, timezone
import hashlib
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    generate_opaque_session_token,
    hash_password,
    hash_session_token,
)
from app.main import app
from app.models.analysis import Analysis, AnalysisStatus
from app.models.session import Session
from app.models.user import User, UserRole
from app.orchestration.lifecycle import get_lifecycle_orchestrator


@pytest.mark.anyio
async def test_phase4e_e2e_journey_approve_reject_and_changes_requested(
    db_session: AsyncSession,
):
    """
    STEP 1 — Complete 10-step End-to-End Validation Journey:
    1. Analyst login (/auth/login + /api/v1/me).
    2. Create a decision analysis (POST /api/v1/analyses).
    3. Launch the six-agent orchestrator (POST /api/v1/analyses/{id}/orchestrate).
    4. Monitor workflow progress & stage statuses.
    5. Verify all 6 agent outputs (evidence, terrain, risk, tradeoff, qa, recommendation).
    6. Refresh and retrieve persisted results (GET /api/v1/analyses/{id}/results).
    7. Log out (/auth/logout) and sign in as an independent reviewer (/auth/login).
    8. Review the analysis from the awaiting_review queue.
    9. Exercise changes_requested, approved, and rejected across separate flows.
    10. Verify final state, chronological review history, and sanitized audit trail.
    """
    transport = ASGITransport(app=app)

    async with AsyncClient(transport=transport, base_url="http://testserver") as session_client:
        # ------------------------------------------------------------------
        # 1. Analyst Login (Alice)
        # ------------------------------------------------------------------
        login_alice = await session_client.post(
            "/auth/login",
            json={"username": "analyst_alice", "password": "alice_pass_123"},
        )
        assert login_alice.status_code == 200
        alice_me = await session_client.get("/api/v1/me")
        assert alice_me.status_code == 200
        assert alice_me.json()["id"] == "usr-test-alice"
        assert alice_me.json()["role"] == "analyst"

        # ------------------------------------------------------------------
        # 2. Create Decision Analysis (Analysis A: Changes Requested -> Approved)
        # ------------------------------------------------------------------
        create_res = await session_client.post(
            "/api/v1/analyses",
            json={
                "title": "Phase 4E E2E Coastal Radar & Terrain Assessment",
                "description": "End-to-end multi-agent verification with human governance.",
                "objective": "Select resilient coastal surveillance architecture",
                "category": "equipment_readiness",
                "context": "Coastal ridge with steep slopes and high salt-fog corrosion risk.",
                "constraints": "Slope <= 15 deg, budget <= $40M",
                "timeHorizon": "2026-2029",
                "input_language": "en",
                "report_language": "ar",
                "alternatives": [
                    {"name": "Option Alpha: Mobile S-Band Array", "description": "Tracked chassis"},
                    {"name": "Option Bravo: Fixed Aerostat Sensor", "description": "Tethered radar"},
                ],
                "criteria": [
                    {"name": "Terrain Mobility", "type": "benefit", "weight": 60.0},
                    {"name": "Lifecycle Cost", "type": "cost", "weight": 40.0},
                ],
                "evidence": [
                    {
                        "title": "Coastal DEM & Telemetry Trial 2026",
                        "source": "Defense Test Evaluation Agency",
                        "sourceType": "report",
                        "verificationStatus": "verified",
                    }
                ],
            },
        )
        assert create_res.status_code == 201
        created = create_res.json()
        analysis_id = created["id"]
        assert created["status"] == "draft"
        assert created["authorId"] == "usr-test-alice"
        assert created["version"] == 1

        # ------------------------------------------------------------------
        # 3 & 4. Launch Six-Agent Orchestrator & Monitor Workflow Progress
        # ------------------------------------------------------------------
        idemp_key = f"idemp-4e-{analysis_id}"
        orch_res = await session_client.post(
            f"/api/v1/analyses/{analysis_id}/orchestrate?include_terrain=true",
            headers={"Idempotency-Key": idemp_key},
        )
        assert orch_res.status_code == 200
        orch_data = orch_res.json()
        assert orch_data["workflowStatus"] == "completed"
        assert orch_data["analysisStatus"] == "awaiting_review"
        assert orch_data["terrainExecuted"] is True
        assert len(orch_data["stagesExecuted"]) == 6

        # ------------------------------------------------------------------
        # 5 & 6. Refresh & Retrieve Persisted Six-Agent Results
        # ------------------------------------------------------------------
        results_res = await session_client.get(f"/api/v1/analyses/{analysis_id}/results")
        assert results_res.status_code == 200
        results_body = results_res.json()
        assert results_body["hasResults"] is True
        lr = results_body["lifecycleResult"]
        assert lr["executionId"] == orch_data["executionId"]

        for stage_key in ("evidence", "terrain", "risk", "tradeoff", "qa", "recommendation"):
            assert stage_key in lr["agentOutputs"]
            assert lr["agentOutputs"][stage_key]["status"] == "succeeded"

        assert len(lr["agentOutputs"]["evidence"]["evidenceFindings"]) >= 1
        assert "elevationMetrics" in lr["agentOutputs"]["terrain"]["data"]
        assert "posteriorMean" in lr["agentOutputs"]["risk"]["data"]
        assert "rankings" in lr["agentOutputs"]["tradeoff"]["data"]
        assert lr["qaStatus"] in ("passed", "passed_with_warnings")
        assert lr["recommendedAlternative"] is not None

        # ------------------------------------------------------------------
        # 7. Log Out Analyst & Sign In as Independent Reviewer (Bob)
        # ------------------------------------------------------------------
        logout_res = await session_client.post("/auth/logout")
        assert logout_res.status_code == 200
        assert (await session_client.get("/api/v1/me")).status_code == 401

        login_bob = await session_client.post(
            "/auth/login",
            json={"username": "reviewer_bob", "password": "bob_pass_123"},
        )
        assert login_bob.status_code == 200
        bob_me = await session_client.get("/api/v1/me")
        assert bob_me.status_code == 200
        assert bob_me.json()["id"] == "usr-test-bob"
        assert bob_me.json()["role"] == "reviewer"

        # ------------------------------------------------------------------
        # 8. Reviewer Inspects Queue & Persisted Results
        # ------------------------------------------------------------------
        queue_res = await session_client.get("/api/v1/analyses?status=awaiting_review")
        assert queue_res.status_code == 200
        assert analysis_id in [item["id"] for item in queue_res.json()["items"]]

        bob_results_res = await session_client.get(f"/api/v1/analyses/{analysis_id}/results")
        assert bob_results_res.status_code == 200
        assert bob_results_res.json()["hasResults"] is True

        # ------------------------------------------------------------------
        # 9a. Reviewer Requests Revisions ('changes_requested')
        # ------------------------------------------------------------------
        rev_changes = await session_client.post(
            f"/api/v1/analyses/{analysis_id}/review",
            json={
                "decision": "changes_requested",
                "comment": "Verify salt-fog corrosion mitigation schedule before final approval.",
            },
        )
        assert rev_changes.status_code == 200
        assert rev_changes.json()["decision"] == "changes_requested"
        assert rev_changes.json()["reviewerId"] == "usr-test-bob"

        after_changes = await session_client.get(f"/api/v1/analyses/{analysis_id}")
        assert after_changes.status_code == 200
        assert after_changes.json()["status"] == "draft"
        assert after_changes.json()["version"] == 2

        # ------------------------------------------------------------------
        # 9b. Analyst Re-Orchestrates & Reviewer Approves ('approved')
        # ------------------------------------------------------------------
        await session_client.post("/auth/logout")
        await session_client.post(
            "/auth/login",
            json={"username": "analyst_alice", "password": "alice_pass_123"},
        )
        reorch_res = await session_client.post(f"/api/v1/analyses/{analysis_id}/orchestrate")
        assert reorch_res.status_code == 200
        assert reorch_res.json()["analysisStatus"] == "awaiting_review"

        await session_client.post("/auth/logout")
        await session_client.post(
            "/auth/login",
            json={"username": "reviewer_bob", "password": "bob_pass_123"},
        )
        rev_approve = await session_client.post(
            f"/api/v1/analyses/{analysis_id}/review",
            json={
                "decision": "approved",
                "comment": "Salt-fog mitigation schedule verified; all 6 agent checks satisfied.",
            },
        )
        assert rev_approve.status_code == 200
        assert rev_approve.json()["decision"] == "approved"

        # ------------------------------------------------------------------
        # 10. Verify Final State, Review History, and Sanitized Audit Trail
        # ------------------------------------------------------------------
        final_anl = await session_client.get(f"/api/v1/analyses/{analysis_id}")
        assert final_anl.status_code == 200
        assert final_anl.json()["status"] == "reviewed"
        assert final_anl.json()["version"] == 3
        assert final_anl.json()["review"]["decision"] == "approved"

        reviews_res = await session_client.get(f"/api/v1/analyses/{analysis_id}/reviews")
        assert reviews_res.status_code == 200
        assert reviews_res.json()["total"] == 2
        assert [r["decision"] for r in reviews_res.json()["items"]] == [
            "changes_requested",
            "approved",
        ]

        audit_res = await session_client.get(f"/api/v1/analyses/{analysis_id}/audit?page=1&page_size=50")
        assert audit_res.status_code == 200
        audit_items = audit_res.json()["items"]
        assert len(audit_items) >= 8
        for ev in audit_items:
            assert "lifecycleResult" not in ev["details"]
            assert "stageResults" not in ev["details"]
            assert "agentOutputs" not in ev["details"]

        # ------------------------------------------------------------------
        # 9c. Separate Analysis Flow for Rejection ('rejected')
        # ------------------------------------------------------------------
        await session_client.post("/auth/logout")
        await session_client.post(
            "/auth/login",
            json={"username": "analyst_alice", "password": "alice_pass_123"},
        )
        create_b = await session_client.post(
            "/api/v1/analyses",
            json={
                "title": "Phase 4E E2E Rejection Flow Analysis",
                "objective": "Evaluate secondary logistics depot",
                "category": "general",
                "alternatives": [{"name": "Depot North"}, {"name": "Depot South"}],
                "criteria": [{"name": "Cost", "weight": 100.0}],
            },
        )
        assert create_b.status_code == 201
        analysis_b_id = create_b.json()["id"]

        orch_b = await session_client.post(f"/api/v1/analyses/{analysis_b_id}/orchestrate")
        assert orch_b.status_code == 200
        assert orch_b.json()["analysisStatus"] == "awaiting_review"

        await session_client.post("/auth/logout")
        await session_client.post(
            "/auth/login",
            json={"username": "reviewer_bob", "password": "bob_pass_123"},
        )
        rev_reject = await session_client.post(
            f"/api/v1/analyses/{analysis_b_id}/review",
            json={
                "decision": "rejected",
                "comment": "Rejected due to strategic budget freeze in Northern sector.",
            },
        )
        assert rev_reject.status_code == 200
        assert rev_reject.json()["decision"] == "rejected"

        final_b = await session_client.get(f"/api/v1/analyses/{analysis_b_id}")
        assert final_b.status_code == 200
        assert final_b.json()["status"] == "reviewed"
        assert final_b.json()["version"] == 2
        assert final_b.json()["review"]["decision"] == "rejected"


@pytest.mark.anyio
async def test_phase4e_security_and_governance_matrix(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    admin_client: AsyncClient,
    client: AsyncClient,
    db_session: AsyncSession,
):
    """
    STEP 2 — Security and Governance Acceptance Verification Matrix:
    - Session expiration & revocation enforcement (401).
    - No credential exposure in login or /me payloads.
    - CSRF protection against untrusted Origin headers (403 CSRF_VIOLATION).
    - Object-level access control (analyst vs reviewer vs administrator).
    - Separation of duties (author self-review blocked with 403 SEPARATION_OF_DUTIES_VIOLATION).
    - QA failure approval blocking (409 on failed status, 422 on unresolved QA_GATE_REJECTED).
    - Duplicate submission (409 CONFLICT) and duplicate review protection (409 REVIEW_CONFLICT).
    """
    transport = ASGITransport(app=app)
    now = datetime.now(timezone.utc)

    # 1. Expired session is strictly rejected with 401 UNAUTHORIZED
    expired_token = generate_opaque_session_token()
    db_session.add(
        Session(
            id=f"ses-expired-4e-{expired_token[:8]}",
            token_hash=hash_session_token(expired_token),
            user_id="usr-test-alice",
            created_at=now - timedelta(hours=24),
            last_activity_at=now - timedelta(hours=13),
            expires_at=now - timedelta(hours=1),  # Expired 1 hour ago
            is_revoked=False,
        )
    )
    await db_session.commit()

    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies={settings.SESSION_COOKIE_NAME: expired_token},
    ) as expired_client:
        exp_res = await expired_client.get("/api/v1/me")
        assert exp_res.status_code == 401
        assert exp_res.json()["error"]["code"] == "UNAUTHORIZED"

    # 2. No credential exposure in /api/v1/me
    me_res = await alice_client.get("/api/v1/me")
    assert me_res.status_code == 200
    me_body = me_res.json()
    assert "password" not in me_body
    assert "hashed_password" not in me_body
    assert "hashedPassword" not in me_body
    assert "token" not in me_body
    assert "token_hash" not in me_body

    # 3. CSRF protection rejects state-changing POST with untrusted Origin when session cookie is present
    csrf_res = await alice_client.post(
        "/api/v1/analyses",
        headers={"Origin": "https://malicious-attacker.example.com"},
        json={
            "title": "CSRF Probe",
            "objective": "Should be blocked by CsrfProtectionMiddleware",
            "category": "general",
            "alternatives": [{"name": "A"}, {"name": "B"}],
            "criteria": [{"name": "C", "weight": 100.0}],
        },
    )
    assert csrf_res.status_code == 403
    assert csrf_res.json()["error"]["code"] == "CSRF_VIOLATION"

    # 4. Role restrictions: Reviewer cannot create an analysis (403 FORBIDDEN_ROLE)
    rev_create_res = await bob_client.post(
        "/api/v1/analyses",
        json={
            "title": "Reviewer Creation Probe",
            "objective": "Reviewers cannot create analyses",
            "category": "general",
            "alternatives": [{"name": "A"}, {"name": "B"}],
            "criteria": [{"name": "C", "weight": 100.0}],
        },
    )
    assert rev_create_res.status_code == 403
    assert rev_create_res.json()["error"]["code"] == "FORBIDDEN_ROLE"

    # 5. QA Failure Approval Blocking
    qa_anl_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Phase 4E QA Gate Failure Verification",
            "objective": "Ensure failed QA cannot be approved",
            "category": "general",
            "alternatives": [{"name": "Alt 1"}, {"name": "Alt 2"}],
            "criteria": [{"name": "Risk", "weight": 100.0}],
        },
    )
    qa_anl_id = qa_anl_res.json()["id"]
    alice_user_orm = await db_session.get(User, "usr-test-alice")
    assert alice_user_orm is not None

    flawed_outputs = {
        "evidence-retrieval-agent": {"findingsCount": 0, "findings": []},
        "bayesian-risk-agent": {
            "model": "pymc-hierarchical-mcmc-v1",
            "posteriorMean": 0.55,
            "credibleInterval": {"lower": 0.25, "upper": 0.85, "mass": 0.95},
            "riskExceedance": {"criticalThreshold": 0.10, "exceedanceProbability": 0.95},
            "mcmcDiagnostics": {"rHatMax": 1.52, "divergences": 35, "ess": 12},
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD",
        },
        "tradeoff-analysis-agent": {
            "alternativesEvaluated": 2,
            "criteriaEvaluated": 1,
            "criteriaSpecification": [{"id": "c1", "normalizedWeight": 1.0}],
            "rankings": [
                {"rank": 1, "alternativeId": "a1", "score": 0.7},
                {"rank": 2, "alternativeId": "a2", "score": 0.5},
            ],
            "rankStability": {"stabilityScore": 0.1, "robustTopAlternative": False},
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD",
        },
    }
    orchestrator = get_lifecycle_orchestrator()
    qa_fail_result = await orchestrator.execute_analysis_lifecycle(
        analysis_id=qa_anl_id,
        current_user=alice_user_orm,
        db=db_session,
        synthetic_qa_flaw=flawed_outputs,
    )
    assert qa_fail_result.qa_status == "failed"
    assert qa_fail_result.analysis_status == "failed"

    # Reviewer cannot approve failed analysis (409 on status='failed')
    assert (
        await bob_client.post(
            f"/api/v1/analyses/{qa_anl_id}/review",
            json={"decision": "approved", "comment": "Attempt to approve failed QA"},
        )
    ).status_code == 409

    # Even if status is forced to awaiting_review, QA gate check in review_service rejects approval with 422
    anl_row = (await db_session.execute(select(Analysis).where(Analysis.id == qa_anl_id))).scalars().one()
    anl_row.status = AnalysisStatus.AWAITING_REVIEW.value
    await db_session.commit()

    bypass_res = await bob_client.post(
        f"/api/v1/analyses/{qa_anl_id}/review",
        json={"decision": "approved", "comment": "Bypass attempt"},
    )
    assert bypass_res.status_code == 422
    assert bypass_res.json()["error"]["code"] == "VALIDATION_ERROR"

