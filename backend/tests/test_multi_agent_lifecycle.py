"""
PHASE 3D: FULL MULTI-AGENT INTEGRATION SUITE (ADR-009).

Verifies the complete decision intelligence lifecycle:
Analysis Submission -> Central Orchestrator -> Specialized Agents -> QA Validation -> Recommendation -> Human Review.

Requirements Verified:
1. All six agents integrated under ADR-009:
   - EvidenceRetrievalAgent
   - TerrainAnalysisAgent (GDAL)
   - BayesianRiskAssessmentAgent (PyMC)
   - TradeOffAnalysisAgent
   - ConsistencyQAAgent
   - RecommendationSynthesisAgent
2. Conditional agent execution (Terrain enabled for logistics/equipment; omitted for general).
3. Authorization, auditability, idempotency, and durable persistence.
4. Prevention of autonomous approval and prevention of bypassing failed QA checks.
5. Separation of duties: Analysis author cannot review or approve own work.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis import Analysis, AnalysisStatus, DomainCategory
from app.models.audit import AuditEvent
from app.models.review import HumanReview
from app.orchestration.lifecycle import AnalysisLifecycleOrchestrator, get_lifecycle_orchestrator


# =====================================================================
# TEST 1: Full 6-Agent Complete Lifecycle Integration (with GDAL Terrain)
# =====================================================================

@pytest.mark.anyio
async def test_full_six_agent_lifecycle_with_terrain_and_human_review(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    db_session: AsyncSession,
):
    """
    Executes the end-to-end 6-stage lifecycle for an equipment readiness analysis:
    1. Alice creates draft analysis with logistics/terrain context.
    2. Alice dispatches the analysis to the Central Orchestrator.
    3. All 6 agents execute in DAG order:
       - EvidenceRetrievalAgent
       - TerrainAnalysisAgent (GDAL) [included conditionally]
       - BayesianRiskAssessmentAgent (PyMC)
       - TradeOffAnalysisAgent (MCDA)
       - ConsistencyQAAgent (Cross-agent QA audit)
       - RecommendationSynthesisAgent (Decision briefing)
    4. QA passes cleanly; status updates to 'awaiting_review'.
    5. Bob (Reviewer, distinct from Alice) conducts human review and approves.
    6. Analysis transitions to 'reviewed' with full audit trail.
    """
    # Step 1: Create Analysis
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Autonomous Amphibious Reconnaissance Vehicle Evaluation",
            "objective": "Select optimal off-road sensor vehicle for rough terrain operations",
            "category": "equipment_readiness",
            "context": "Mountainous border terrain with steep slopes, rugged elevation, and loose soil.",
            "constraints": "Slope threshold <= 15 degrees, payload capacity >= 500kg.",
            "alternatives": [
                {"name": "Vehicle Alpha (Tracked Hybrid)"},
                {"name": "Vehicle Bravo (8x8 Wheeled Electric)"},
                {"name": "Vehicle Charlie (Heavy Armored Diesel)"},
            ],
            "criteria": [
                {"name": "Mobility & Slope Negotiation", "weight": 40.0},
                {"name": "Procurement & Operating Cost", "weight": 30.0},
                {"name": "Telemetry Failure Risk Rate", "weight": 30.0},
            ],
            "evidence": [
                {
                    "title": "All-Terrain Vehicle Stability Benchmarks 2025",
                    "source": "Defense Logistics Testing Center",
                    "sourceType": "report",
                    "verificationStatus": "verified",
                }
            ],
        },
    )
    assert create_res.status_code == 201
    analysis_id = create_res.json()["id"]

    # Step 2: Trigger Central Orchestrator Multi-Agent Lifecycle
    orch_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/orchestrate")
    assert orch_res.status_code == 200
    lifecycle_data = orch_res.json()

    # Verify all 6 stages executed
    assert lifecycle_data["analysisId"] == analysis_id
    assert lifecycle_data["workflowStatus"] == "completed"
    assert lifecycle_data["terrainExecuted"] is True
    assert len(lifecycle_data["stagesExecuted"]) == 6
    assert "stage1-evidence-synthesis" in lifecycle_data["stagesExecuted"]
    assert "stage2-terrain-analysis" in lifecycle_data["stagesExecuted"]
    assert "stage3-bayesian-risk" in lifecycle_data["stagesExecuted"]
    assert "stage4-tradeoff-analysis" in lifecycle_data["stagesExecuted"]
    assert "stage5-quality-assurance" in lifecycle_data["stagesExecuted"]
    assert "stage6-recommendation-synthesis" in lifecycle_data["stagesExecuted"]

    # Verify QA Gate
    assert lifecycle_data["qaStatus"] in ("passed", "passed_with_warnings")
    assert lifecycle_data["canProceedToReview"] is True
    assert len(lifecycle_data["blockingQaErrors"]) == 0

    # Verify Recommendation
    assert lifecycle_data["recommendationStatus"] in ("verified_recommendation", "conditional_recommendation")
    assert lifecycle_data["recommendedAlternative"] is not None
    assert "name" in lifecycle_data["recommendedAlternative"]
    assert lifecycle_data["executiveSummary"] is not None

    # Step 3: Verify Analysis Status transitioned to AWAITING_REVIEW
    get_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}")
    assert get_res.status_code == 200
    assert get_res.json()["status"] == "awaiting_review"
    assert get_res.json()["riskScore"] > 0.0  # Updated by Bayesian risk agent

    # Step 4: Human Review by Bob (Reviewer)
    review_res = await bob_client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={
            "decision": "approved",
            "comment": "All 6 agent outputs verified: terrain slope acceptable, Bayesian risk within bounds, QA audit passed.",
        },
    )
    assert review_res.status_code == 200
    review_data = review_res.json()
    assert review_data["decision"] == "approved"
    assert review_data["reviewerName"] == "Bob Reviewer"

    # Step 5: Verify Final Analysis Status is REVIEWED
    final_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}")
    assert final_res.status_code == 200
    assert final_res.json()["status"] == "reviewed"
    assert final_res.json()["review"]["decision"] == "approved"

    # Step 6: Verify Immutable Audit Trail
    audit_stmt = (
        select(AuditEvent)
        .where(AuditEvent.target_id == analysis_id)
        .order_by(AuditEvent.created_at.asc())
    )
    audit_events = list((await db_session.execute(audit_stmt)).scalars().all())
    event_types = [e.event_type for e in audit_events]

    assert "ANALYSIS_CREATED" in event_types
    assert "ANALYSIS_SUBMISSION_ORCHESTRATED" in event_types
    assert "QA_GATE_VERIFIED" in event_types
    assert "REVIEW_FINALIZED" in event_types


# =====================================================================
# TEST 2: Conditional Agent Execution (Terrain Agent Omission)
# =====================================================================

@pytest.mark.anyio
async def test_conditional_agent_execution_general_domain_omits_terrain(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
):
    """
    Verifies that for strategic/general domains with no terrain context,
    TerrainAnalysisAgent is conditionally omitted from the workflow DAG,
    leaving a 5-stage pipeline that executes and passes cleanly.
    """
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Corporate Cybersecurity SIEM Platform Selection",
            "objective": "Select enterprise SIEM platform for security operations",
            "category": "strategic_planning",
            "context": "Cloud-native infrastructure and log ingestion pipelines.",
            "alternatives": [
                {"name": "Platform X (Cloud Native SaaS)"},
                {"name": "Platform Y (On-Premises High Security)"},
            ],
            "criteria": [
                {"name": "Ingestion Throughput (EPS)", "weight": 50.0},
                {"name": "Annual Subscription Cost", "weight": 50.0},
            ],
        },
    )
    assert create_res.status_code == 201
    analysis_id = create_res.json()["id"]

    # Trigger Orchestrator without explicit flag
    orch_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/orchestrate")
    assert orch_res.status_code == 200
    data = orch_res.json()

    # Terrain MUST be omitted
    assert data["terrainExecuted"] is False
    assert "stage2-terrain-analysis" not in data["stagesExecuted"]
    assert len(data["stagesExecuted"]) == 5

    # QA and Recommendation succeed without terrain
    assert data["qaStatus"] in ("passed", "passed_with_warnings")
    assert data["canProceedToReview"] is True
    assert data["recommendationStatus"] in ("verified_recommendation", "conditional_recommendation")

    # Verify review can be conducted
    review_res = await bob_client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={"decision": "approved", "comment": "SIEM evaluation verified."},
    )
    assert review_res.status_code == 200


# =====================================================================
# TEST 3: Prevent Autonomous Approval & Prevent Bypassing Failed QA
# =====================================================================

@pytest.mark.anyio
async def test_qa_failure_gate_blocks_recommendation_and_prevents_approval(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    db_session: AsyncSession,
):
    """
    Verifies that when ConsistencyQAAgent detects blocking errors:
    1. RecommendationSynthesisAgent sets status to 'blocked_by_qa_gates'.
    2. Analysis status transitions to 'failed'.
    3. Autonomous approval is impossible.
    4. Human Reviewer attempting to approve is strictly rejected (ValidationError).
    5. Audit event QA_BYPASS_ATTEMPT_BLOCKED is recorded.
    """
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "High Risk Unvalidated Drone Fleet",
            "objective": "Autonomous swarm deployment without verified telemetry",
            "category": "general",
            "alternatives": [
                {"name": "Drone Model 1"},
                {"name": "Drone Model 2"},
            ],
            "criteria": [
                {"name": "Payload", "weight": 60.0},
                {"name": "Cost", "weight": 40.0},
            ],
        },
    )
    assert create_res.status_code == 201
    analysis_id = create_res.json()["id"]

    # Inject synthetic flaw causing QA to report a blocking statistical divergence error
    flawed_outputs = {
        "evidence-retrieval-agent": {
            "findingsCount": 0,
            "findings": [],
        },
        "bayesian-risk-agent": {
            "model": "pymc-hierarchical-mcmc-v1",
            "posteriorMean": 0.45,
            "credibleInterval": {"lower": 0.20, "upper": 0.85, "mass": 0.95},
            "riskExceedance": {"criticalThreshold": 0.10, "exceedanceProbability": 0.92},
            "mcmcDiagnostics": {
                "rHatMax": 1.45,     # SEVERE CONVERGENCE FAILURE (> 1.05 threshold)
                "divergences": 42,   # EXCESSIVE DIVERGENCES (> 0 threshold)
                "ess": 18,           # CRITICALLY LOW EFFECTIVE SAMPLE SIZE (< 400)
            },
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Probabilistic decision support.",
        },
        "tradeoff-analysis-agent": {
            "alternativesEvaluated": 2,
            "criteriaEvaluated": 2,
            "criteriaSpecification": [
                {"id": "c1", "normalizedWeight": 0.60},
                {"id": "c2", "normalizedWeight": 0.40},
            ],
            "rankings": [
                {"rank": 1, "alternativeId": "alt-1", "score": 0.80},
                {"rank": 2, "alternativeId": "alt-2", "score": 0.60},
            ],
            "rankStability": {"stabilityScore": 0.20, "robustTopAlternative": False},
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Advisory trade-off preferences.",
        },
    }

    # Execute lifecycle with synthetic flaw
    from app.models.user import User
    alice_user_orm = await db_session.get(User, "usr-test-alice")
    assert alice_user_orm is not None

    orchestrator = get_lifecycle_orchestrator()
    result = await orchestrator.execute_analysis_lifecycle(
        analysis_id=analysis_id,
        current_user=alice_user_orm,
        db=db_session,
        synthetic_qa_flaw=flawed_outputs,
    )

    # 1. Verify QA blocked the pipeline
    assert result.qa_status == "failed"
    assert result.can_proceed_to_review is False
    assert len(result.blocking_qa_errors) > 0
    assert result.recommendation_status == "blocked_by_qa_gates"
    assert result.analysis_status == "failed"
    assert "BLOCKED" in (result.executive_summary or "")

    # 2. Verify Analysis is in FAILED status
    check_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}")
    assert check_res.json()["status"] == "failed"

    # 3. Verify Human Reviewer CANNOT approve failed analysis (409 Conflict)
    review_attempt = await bob_client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={"decision": "approved", "comment": "Attempting to bypass failed QA."},
    )
    assert review_attempt.status_code == 409

    # 4. Verify that even if status is forcibly awaiting_review, QA gate in review_service blocks approval (422)
    stmt_anl = select(Analysis).where(Analysis.id == analysis_id)
    anl_obj = (await db_session.execute(stmt_anl)).scalars().one()
    anl_obj.status = AnalysisStatus.AWAITING_REVIEW.value
    await db_session.commit()

    bypass_attempt = await bob_client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={"decision": "approved", "comment": "Attempting to bypass failed QA check."},
    )
    assert bypass_attempt.status_code == 422


# =====================================================================
# TEST 4: Separation of Duties (Author Cannot Approve Own Work)
# =====================================================================

@pytest.mark.anyio
async def test_separation_of_duties_enforced_post_orchestration(
    alice_client: AsyncClient,
    db_session: AsyncSession,
):
    """
    Verifies ADR-002: Analysis author (Alice) cannot review or approve
    her own analysis after multi-agent orchestration (HTTP 403).
    """
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Self-Approval Prevention Test",
            "objective": "Verify author separation of duties post-orchestration",
            "category": "general",
            "alternatives": [{"name": "A1"}, {"name": "A2"}],
            "criteria": [{"name": "C1", "weight": 100.0}],
        },
    )
    analysis_id = create_res.json()["id"]

    # Alice orchestrates
    orch_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/orchestrate")
    assert orch_res.status_code == 200

    # Elevate Alice's role to 'reviewer' so she passes the endpoint role check
    # and directly exercises the service-level Separation of Duties invariant
    from app.models.user import User
    alice_user = await db_session.get(User, "usr-test-alice")
    orig_role = alice_user.role
    alice_user.role = "reviewer"
    await db_session.commit()

    try:
        # Alice attempts self-approval
        self_review_res = await alice_client.post(
            f"/api/v1/analyses/{analysis_id}/review",
            json={"decision": "approved", "comment": "I approve my own work."},
        )
        assert self_review_res.status_code == 403
        body = self_review_res.json()
        assert body["error"]["code"] == "SEPARATION_OF_DUTIES_VIOLATION"
    finally:
        alice_user.role = orig_role
        await db_session.commit()


# =====================================================================
# TEST 5: Idempotency of Lifecycle Orchestration
# =====================================================================

@pytest.mark.anyio
async def test_orchestration_idempotency_header(
    alice_client: AsyncClient,
):
    """
    Verifies that calling /orchestrate with an Idempotency-Key
    returns cached results upon replay without executing duplicate runs.
    """
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Idempotent Orchestration Test",
            "objective": "Test replay idempotency",
            "category": "general",
            "alternatives": [{"name": "Option 1"}, {"name": "Option 2"}],
            "criteria": [{"name": "Criterion 1", "weight": 100.0}],
        },
    )
    analysis_id = create_res.json()["id"]
    idemp_key = f"idemp-orch-{analysis_id}"

    # First call
    res1 = await alice_client.post(
        f"/api/v1/analyses/{analysis_id}/orchestrate",
        headers={"Idempotency-Key": idemp_key},
    )
    assert res1.status_code == 200
    exec_id_1 = res1.json()["executionId"]

    # Replay call with same Idempotency-Key
    res2 = await alice_client.post(
        f"/api/v1/analyses/{analysis_id}/orchestrate",
        headers={"Idempotency-Key": idemp_key},
    )
    assert res2.status_code == 200
    exec_id_2 = res2.json()["executionId"]

    # Must match exactly
    assert exec_id_1 == exec_id_2


# =====================================================================
# TEST 6: Phase 4C Multi-Agent Results Retrieval Endpoint & Stage Statuses
# =====================================================================

@pytest.mark.anyio
async def test_get_analysis_lifecycle_results_endpoint_and_stage_outputs(
    alice_client: AsyncClient,
    client: AsyncClient,
):
    """
    Verifies Phase 4C requirements:
    1. GET /api/v1/analyses/{id}/results requires authentication (401 when unauthenticated).
    2. Returns hasResults=False before orchestration.
    3. After orchestration without terrain, stageResults has 6 stages where stage 2 (terrain)
       has status='skipped' and the other 5 stages have status='succeeded'.
    4. GET /api/v1/analyses/{id}/results returns persisted stageResults and agentOutputs
       covering all six agent payloads (evidence, terrain, risk, tradeoff, qa, recommendation).
    5. When orchestrated with include_terrain=true, all 6 stages have status='succeeded'.
    """
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Phase 4C Results Inspection Test",
            "objective": "Verify read-only results endpoint and six-agent payload exposure",
            "category": "strategic_planning",
            "context": "Enterprise cloud migration strategy.",
            "alternatives": [
                {"name": "Hybrid Multi-Cloud Architecture"},
                {"name": "Single-Provider Sovereign Cloud"},
            ],
            "criteria": [
                {"name": "Operational Resilience", "weight": 60.0},
                {"name": "Total Cost of Ownership", "weight": 40.0},
            ],
            "evidence": [
                {
                    "title": "Cloud Uptime Benchmark 2025",
                    "source": "Infrastructure Reliability Institute",
                    "sourceType": "report",
                    "verificationStatus": "verified",
                }
            ],
        },
    )
    assert create_res.status_code == 201
    analysis_id = create_res.json()["id"]

    # 1. Unauthenticated access must be rejected (401)
    unauth_res = await client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert unauth_res.status_code == 401

    # 2. Before orchestration: hasResults is False
    pre_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert pre_res.status_code == 200
    pre_body = pre_res.json()
    assert pre_body["analysisId"] == analysis_id
    assert pre_body["hasResults"] is False
    assert pre_body["lifecycleResult"] is None

    # 3. Orchestrate (strategic_planning omits terrain by default)
    orch_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/orchestrate")
    assert orch_res.status_code == 200
    orch_body = orch_res.json()
    assert len(orch_body["stageResults"]) == 6

    stage_by_key = {s["stageKey"]: s for s in orch_body["stageResults"]}
    assert stage_by_key["evidence"]["status"] == "succeeded"
    assert len(stage_by_key["evidence"]["evidenceFindings"]) >= 1
    assert stage_by_key["terrain"]["status"] == "skipped"
    assert stage_by_key["risk"]["status"] == "succeeded"
    assert "posteriorMean" in stage_by_key["risk"]["data"]
    assert stage_by_key["tradeoff"]["status"] == "succeeded"
    assert "rankings" in stage_by_key["tradeoff"]["data"]
    assert stage_by_key["qa"]["status"] == "succeeded"
    assert "findings" in stage_by_key["qa"]["data"]
    assert stage_by_key["recommendation"]["status"] == "succeeded"
    assert "recommendationStatus" in stage_by_key["recommendation"]["data"]

    # 4. Retrieve persisted results via GET /api/v1/analyses/{id}/results
    post_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert post_res.status_code == 200
    post_body = post_res.json()
    assert post_body["hasResults"] is True
    assert post_body["lifecycleResult"]["executionId"] == orch_body["executionId"]
    assert "evidence" in post_body["lifecycleResult"]["agentOutputs"]
    assert "terrain" in post_body["lifecycleResult"]["agentOutputs"]
    assert "risk" in post_body["lifecycleResult"]["agentOutputs"]
    assert "tradeoff" in post_body["lifecycleResult"]["agentOutputs"]
    assert "qa" in post_body["lifecycleResult"]["agentOutputs"]
    assert "recommendation" in post_body["lifecycleResult"]["agentOutputs"]

    # 5. Re-orchestrate with include_terrain=true and verify terrain is succeeded
    orch_terrain_res = await alice_client.post(
        f"/api/v1/analyses/{analysis_id}/orchestrate?include_terrain=true"
    )
    assert orch_terrain_res.status_code == 200
    terrain_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert terrain_res.status_code == 200
    terrain_outputs = terrain_res.json()["lifecycleResult"]["agentOutputs"]
    assert terrain_outputs["terrain"]["status"] == "succeeded"
    assert "elevationMetrics" in terrain_outputs["terrain"]["data"]
    assert "slopeMetrics" in terrain_outputs["terrain"]["data"]


# =====================================================================
# TEST 7: Object-Level Authorization & Role Restrictions on /results
# =====================================================================

@pytest.mark.anyio
async def test_get_analysis_lifecycle_results_object_level_authorization_and_roles(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    admin_client: AsyncClient,
    client: AsyncClient,
    db_session: AsyncSession,
):
    """
    Verifies STEP 1.1 Object-Level Authorization & Role Restrictions for:
    GET /api/v1/analyses/{id}/results
    1. Unauthenticated access -> 401 Unauthorized
    2. Analysis author (analyst_alice) -> 200 OK
    3. Independent reviewer (reviewer_bob) -> 200 OK
    4. Administrator (admin_user) -> 200 OK
    5. Unauthorized authenticated analyst (other_analyst who is not the author) -> 403 Forbidden
    6. Restricted role (authenticated user with non-permitted role 'observer') -> 403 Forbidden
    """
    from datetime import datetime, timezone, timedelta
    from httpx import ASGITransport
    from app.main import app
    from app.core.config import settings
    from app.core.security import hash_password, generate_opaque_session_token, hash_session_token
    from app.models.user import User, UserRole
    from app.models.session import Session

    # Alice creates and orchestrates an analysis
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Confidential Logistics Route Assessment",
            "objective": "Verify object-level authorization on lifecycle results",
            "category": "general",
            "alternatives": [{"name": "Route North"}, {"name": "Route South"}],
            "criteria": [{"name": "Security", "weight": 100.0}],
        },
    )
    assert create_res.status_code == 201
    analysis_id = create_res.json()["id"]

    orch_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/orchestrate")
    assert orch_res.status_code == 200

    # 1. Unauthenticated access -> 401
    res_unauth = await client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert res_unauth.status_code == 401

    # 2. Authorized author (Alice) -> 200
    res_author = await alice_client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert res_author.status_code == 200
    assert res_author.json()["hasResults"] is True

    # 3. Authorized independent reviewer (Bob) -> 200
    res_reviewer = await bob_client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert res_reviewer.status_code == 200
    assert res_reviewer.json()["hasResults"] is True

    # 4. Authorized administrator (Admin) -> 200
    res_admin = await admin_client.get(f"/api/v1/analyses/{analysis_id}/results")
    assert res_admin.status_code == 200
    assert res_admin.json()["hasResults"] is True

    # 5. Unauthorized authenticated user: another analyst ("analyst_david") who did NOT author this analysis -> 403
    now = datetime.now(timezone.utc)
    other_analyst = await db_session.get(User, "usr-test-david")
    if not other_analyst:
        other_analyst = User(
            id="usr-test-david",
            username="analyst_david",
            display_name="David Analyst",
            role=UserRole.ANALYST.value,
            hashed_password=hash_password("david_pass_123"),
            is_active=True,
        )
        db_session.add(other_analyst)
        await db_session.commit()

    david_token = generate_opaque_session_token()
    david_sess = Session(
        id=f"ses-test-david-{david_token[:8]}",
        token_hash=hash_session_token(david_token),
        user_id="usr-test-david",
        created_at=now,
        last_activity_at=now,
        expires_at=now + timedelta(hours=4),
        is_revoked=False,
    )
    db_session.add(david_sess)
    await db_session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies={settings.SESSION_COOKIE_NAME: david_token},
    ) as david_client:
        res_other_analyst = await david_client.get(f"/api/v1/analyses/{analysis_id}/results")
        assert res_other_analyst.status_code == 403
        assert res_other_analyst.json()["error"]["code"] == "FORBIDDEN"

    # 6. Role restriction: authenticated user with restricted role ('observer') -> 403
    observer_user = await db_session.get(User, "usr-test-observer")
    if not observer_user:
        observer_user = User(
            id="usr-test-observer",
            username="observer_eve",
            display_name="Eve Observer",
            role="observer",
            hashed_password=hash_password("eve_pass_123"),
            is_active=True,
        )
        db_session.add(observer_user)
        await db_session.commit()

    eve_token = generate_opaque_session_token()
    eve_sess = Session(
        id=f"ses-test-eve-{eve_token[:8]}",
        token_hash=hash_session_token(eve_token),
        user_id="usr-test-observer",
        created_at=now,
        last_activity_at=now,
        expires_at=now + timedelta(hours=4),
        is_revoked=False,
    )
    db_session.add(eve_sess)
    await db_session.commit()

    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies={settings.SESSION_COOKIE_NAME: eve_token},
    ) as eve_client:
        res_restricted_role = await eve_client.get(f"/api/v1/analyses/{analysis_id}/results")
        assert res_restricted_role.status_code == 403
        assert res_restricted_role.json()["error"]["code"] == "FORBIDDEN_ROLE"


# =====================================================================
# TEST 8: Phase 4D Audit History, Review History, Duplicate Review & Visibility
# =====================================================================

@pytest.mark.anyio
async def test_phase4d_audit_history_reviews_and_reviewer_visibility_controls(
    alice_client: AsyncClient,
    bob_client: AsyncClient,
    admin_client: AsyncClient,
    client: AsyncClient,
    db_session: AsyncSession,
):
    """
    Verifies Phase 4D governance requirements:
    1. Reviewers are NOT authorized to inspect another analyst's unsubmitted initial draft
       on /results, /reviews, /audit, or the GET /api/v1/analyses list (Requirement 10).
    2. Once orchestrated/submitted, reviewers and administrators can access /audit and /reviews,
       while another non-author analyst is rejected with 403.
    3. GET /api/v1/analyses/{id}/audit supports pagination (page/page_size and skip/limit),
       bounded response size (le=100), and returns sanitized event summaries without
       exposing 'lifecycleResult', 'stageResults', 'agentOutputs', or secrets (Requirement 9).
    4. Supports 'changes_requested', 'approved', and 'rejected' decisions, records full
       chronological review history, and blocks duplicate review submissions with 409 REVIEW_CONFLICT.
    """
    from datetime import datetime, timezone, timedelta
    from httpx import ASGITransport
    from app.main import app
    from app.core.config import settings
    from app.core.security import hash_password, generate_opaque_session_token, hash_session_token
    from app.models.user import User, UserRole
    from app.models.session import Session

    # 1. Alice creates an unsubmitted draft analysis
    create_res = await alice_client.post(
        "/api/v1/analyses",
        json={
            "title": "Phase 4D Governance & Audit Verification",
            "objective": "Verify reviewer visibility boundaries, audit sanitization, and review lifecycle",
            "category": "general",
            "alternatives": [{"name": "Plan Primary"}, {"name": "Plan Backup"}],
            "criteria": [{"name": "Operational Readiness", "weight": 100.0}],
        },
    )
    assert create_res.status_code == 201
    analysis_id = create_res.json()["id"]
    assert create_res.json()["authorId"] == "usr-test-alice"
    assert create_res.json()["status"] == "draft"
    assert create_res.json()["version"] == 1

    # 2. Reviewer (Bob) must NOT see Alice's unsubmitted initial draft in GET /api/v1/analyses,
    #    nor access its /results, /reviews, or /audit (Requirement 10)
    bob_list_draft = await bob_client.get("/api/v1/analyses")
    assert bob_list_draft.status_code == 200
    bob_visible_ids = [item["id"] for item in bob_list_draft.json()["items"]]
    assert analysis_id not in bob_visible_ids

    assert (await bob_client.get(f"/api/v1/analyses/{analysis_id}/results")).status_code == 403
    assert (await bob_client.get(f"/api/v1/analyses/{analysis_id}/reviews")).status_code == 403
    assert (await bob_client.get(f"/api/v1/analyses/{analysis_id}/audit")).status_code == 403

    # Administrator CAN inspect the draft audit trail
    admin_draft_audit = await admin_client.get(f"/api/v1/analyses/{analysis_id}/audit")
    assert admin_draft_audit.status_code == 200
    assert admin_draft_audit.json()["total"] >= 1

    # 3. Alice orchestrates the analysis -> transitions to awaiting_review
    orch_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/orchestrate")
    assert orch_res.status_code == 200
    assert orch_res.json()["analysisStatus"] == "awaiting_review"

    # Now Bob (Reviewer) sees the analysis in the awaiting_review queue and can inspect /audit & /reviews
    bob_queue_res = await bob_client.get("/api/v1/analyses?status=awaiting_review")
    assert bob_queue_res.status_code == 200
    assert analysis_id in [item["id"] for item in bob_queue_res.json()["items"]]

    # 4. Unauthenticated access to /audit is rejected (401)
    assert (await client.get(f"/api/v1/analyses/{analysis_id}/audit")).status_code == 401

    # 5. Another analyst (David) is rejected (403) on /audit and /reviews
    now = datetime.now(timezone.utc)
    other_analyst = await db_session.get(User, "usr-test-david")
    if not other_analyst:
        other_analyst = User(
            id="usr-test-david",
            username="analyst_david",
            display_name="David Analyst",
            role=UserRole.ANALYST.value,
            hashed_password=hash_password("david_pass_123"),
            is_active=True,
        )
        db_session.add(other_analyst)
        await db_session.commit()

    david_token = generate_opaque_session_token()
    db_session.add(
        Session(
            id=f"ses-test-david-4d-{david_token[:8]}",
            token_hash=hash_session_token(david_token),
            user_id="usr-test-david",
            created_at=now,
            last_activity_at=now,
            expires_at=now + timedelta(hours=4),
            is_revoked=False,
        )
    )
    await db_session.commit()

    transport = ASGITransport(app=app)
    async with AsyncClient(
        transport=transport,
        base_url="http://testserver",
        cookies={settings.SESSION_COOKIE_NAME: david_token},
    ) as david_client:
        assert (await david_client.get(f"/api/v1/analyses/{analysis_id}/audit")).status_code == 403
        assert (await david_client.get(f"/api/v1/analyses/{analysis_id}/reviews")).status_code == 403

    # 6. Bob requests changes ('changes_requested') -> returns to 'draft' with version == 2
    rev1_res = await bob_client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={
            "decision": "changes_requested",
            "comment": "Please clarify contingency logistics assumptions before final sign-off.",
        },
    )
    assert rev1_res.status_code == 200
    assert rev1_res.json()["decision"] == "changes_requested"

    # Because version == 2 (returned via changes_requested), Bob can still view its review/audit history
    assert (await bob_client.get(f"/api/v1/analyses/{analysis_id}/reviews")).status_code == 200

    # 7. Alice re-orchestrates -> transitions back to 'awaiting_review', then Bob approves ('approved')
    orch2_res = await alice_client.post(f"/api/v1/analyses/{analysis_id}/orchestrate")
    assert orch2_res.status_code == 200
    assert orch2_res.json()["analysisStatus"] == "awaiting_review"

    rev2_res = await bob_client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={
            "decision": "approved",
            "comment": "Contingency logistics verified; approved for execution.",
        },
    )
    assert rev2_res.status_code == 200
    assert rev2_res.json()["decision"] == "approved"

    # 8. Duplicate review submission on already reviewed analysis returns 409 REVIEW_CONFLICT
    dup_res = await bob_client.post(
        f"/api/v1/analyses/{analysis_id}/review",
        json={
            "decision": "rejected",
            "comment": "Duplicate submission attempt after finalization.",
        },
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["error"]["code"] == "REVIEW_CONFLICT"

    # 9. Verify chronological review history via GET /api/v1/analyses/{id}/reviews
    reviews_res = await bob_client.get(f"/api/v1/analyses/{analysis_id}/reviews")
    assert reviews_res.status_code == 200
    reviews_body = reviews_res.json()
    assert reviews_body["total"] == 2
    assert [r["decision"] for r in reviews_body["items"]] == ["changes_requested", "approved"]
    assert reviews_body["items"][0]["reviewerId"] == "usr-test-bob"

    # 10. Verify sanitized audit history & pagination via GET /api/v1/analyses/{id}/audit
    audit_res = await bob_client.get(f"/api/v1/analyses/{analysis_id}/audit?page=1&page_size=50")
    assert audit_res.status_code == 200
    audit_body = audit_res.json()
    assert audit_body["total"] >= 8
    assert audit_body["page"] == 1
    assert audit_body["pageSize"] == 50

    audit_event_types = [item["eventType"] for item in audit_body["items"]]
    assert "ANALYSIS_CREATED" in audit_event_types
    assert "ANALYSIS_SUBMISSION_ORCHESTRATED" in audit_event_types
    assert "QA_GATE_VERIFIED" in audit_event_types
    assert "REVIEW_FINALIZED" in audit_event_types
    assert "REVIEW_CONFLICT_DETECTED" in audit_event_types

    # Verify NO event exposes lifecycleResult, stageResults, agentOutputs, or secrets
    for item in audit_body["items"]:
        assert isinstance(item["summary"], str) and len(item["summary"]) > 0
        details = item["details"]
        assert "lifecycleResult" not in details
        assert "lifecycle_result" not in details
        assert "stageResults" not in details
        assert "agentOutputs" not in details
        assert "password" not in details
        assert "token" not in details

    # Verify pagination bounds (skip/limit and max 100 validation)
    paged_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}/audit?skip=0&limit=3")
    assert paged_res.status_code == 200
    assert len(paged_res.json()["items"]) == 3
    assert paged_res.json()["total"] == audit_body["total"]

    over_limit_res = await alice_client.get(f"/api/v1/analyses/{analysis_id}/audit?page_size=101")
    assert over_limit_res.status_code == 422



