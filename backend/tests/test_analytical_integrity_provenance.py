"""
Analytical Integrity & Provenance Safeguard Tests (Step 2 Remediation).

Proves all 6 mandatory analytical integrity safeguards:
1. Fabricated / default evidence is NOT labeled as externally verified (labeled DEMO / SIMULATION).
2. Missing evidence produces incomplete/unverified status or fails closed when requireRealData=True.
3. Synthetic performance matrices cannot produce a 'verified_recommendation'.
4. Canonical demo terrain grids are explicitly labeled as simulation data.
5. Synthetic risk observations are explicitly labeled as simulation data.
6. ConsistencyQAAgent flags any synthetic or unverified analytical inputs (PROV_SIMULATION_DATA_DETECTED).
"""

import pytest
from app.agents.adapters.bayesian_risk_agent import BayesianRiskAssessmentAgent
from app.agents.adapters.evidence_agent import EvidenceRetrievalAgent
from app.agents.adapters.qa_agent import ConsistencyQAAgent
from app.agents.adapters.recommendation_agent import RecommendationSynthesisAgent
from app.agents.adapters.terrain_agent import TerrainAnalysisAgent
from app.agents.adapters.tradeoff_agent import TradeOffAnalysisAgent
from app.agents.contract import AgentExecutionContext, AgentTaskRequest


def _make_context(task_id: str) -> AgentExecutionContext:
    return AgentExecutionContext(
        task_id=task_id,
        correlation_id=f"corr-{task_id}",
        analysis_id="anl-integrity-test",
        triggered_by_user_id="usr-test-alice",
    )


@pytest.mark.asyncio
async def test_1_fabricated_default_evidence_never_labeled_externally_verified():
    """
    1. Default/template evidence output must be explicitly marked as DEMO / SIMULATION
       and never claim externally verified citations (e.g. DTIC / external telemetry).
    """
    agent = EvidenceRetrievalAgent()
    req = AgentTaskRequest(
        task_type="synthesize_evidence",
        context=_make_context("task-ev-1"),
        parameters={"query": "Evaluate tactical communications resilience"},
    )
    resp = await agent.execute(req)
    assert resp.status == "succeeded"
    assert resp.data["dataMode"] == "demo_simulation"
    assert resp.data["isSimulated"] is True
    assert resp.data["verificationStatus"] == "simulated_unverified"
    assert len(resp.evidence_findings) > 0
    for finding in resp.evidence_findings:
        assert "[DEMO / SIMULATION]" in finding.title
        assert "DTIC" not in finding.source


@pytest.mark.asyncio
async def test_2_missing_or_unverified_evidence_produces_unverified_or_fails_closed():
    """
    2. Missing or unverified user evidence produces incomplete_unverified status in default mode,
       and fails closed (status='failed') when requireRealData=True.
    """
    agent = EvidenceRetrievalAgent()

    # Case A: Unverified user evidence -> incomplete_unverified (never verified)
    req_unverified = AgentTaskRequest(
        task_type="synthesize_evidence",
        context=_make_context("task-ev-2a"),
        parameters={
            "query": "Test unverified evidence",
            "evidenceItems": [
                {
                    "id": "ev-u1",
                    "title": "Preliminary analyst note",
                    "source": "Internal Draft",
                    "verificationStatus": "unverified",
                }
            ],
        },
    )
    resp_unv = await agent.execute(req_unverified)
    assert resp_unv.status == "succeeded"
    assert resp_unv.data["dataMode"] == "incomplete_unverified"
    assert resp_unv.data["verificationStatus"] == "incomplete_unverified"
    assert resp_unv.data["findings"][0]["verificationStatus"] == "unverified"
    assert resp_unv.data["findings"][0]["credibility"] == "low"

    # Case B: Missing verified evidence with requireRealData=True -> fails closed
    req_strict = AgentTaskRequest(
        task_type="synthesize_evidence",
        context=_make_context("task-ev-2b"),
        parameters={
            "query": "Strict verified mode without verified evidence",
            "requireRealData": True,
            "evidenceItems": [],
        },
    )
    resp_strict = await agent.execute(req_strict)
    assert resp_strict.status == "failed"
    assert resp_strict.error is not None
    assert resp_strict.error.code == "MISSING_VERIFIED_EVIDENCE"


@pytest.mark.asyncio
async def test_3_synthetic_performance_matrix_cannot_produce_verified_recommendation():
    """
    3. Synthetic performance matrices are tagged as demo_simulation / synthetic_demo_profile
       and RecommendationSynthesisAgent refuses to emit 'verified_recommendation'.
    """
    tradeoff_agent = TradeOffAnalysisAgent()
    rec_agent = RecommendationSynthesisAgent()

    to_req = AgentTaskRequest(
        task_type="evaluate_tradeoffs",
        context=_make_context("task-to-3"),
        parameters={
            "alternatives": [{"id": "alt-1", "name": "Option Alpha"}, {"id": "alt-2", "name": "Option Bravo"}],
            "criteria": [
                {"id": "c-1", "name": "Readiness", "weight": 0.6, "direction": "benefit"},
                {"id": "c-2", "name": "Cost", "weight": 0.4, "direction": "cost"},
            ],
            "performanceMatrix": {
                "alt-1": {"c-1": 85.0, "c-2": 40.0},
                "alt-2": {"c-1": 70.0, "c-2": 30.0},
            },
            "isSimulated": True,
            "dataMode": "demo_simulation",
            "matrixSource": "synthetic_demo_profile",
        },
    )
    to_resp = await tradeoff_agent.execute(to_req)
    assert to_resp.status == "succeeded"
    assert to_resp.data["dataMode"] == "demo_simulation"
    assert to_resp.data["isSimulated"] is True
    assert to_resp.data["matrixSource"] == "synthetic_demo_profile"

    # Even if QA overallStatus is 'passed', RecommendationSynthesisAgent MUST downgrade
    # because the trade-off matrix is synthetic!
    rec_req = AgentTaskRequest(
        task_type="synthesize_recommendations",
        context=_make_context("task-rec-3"),
        parameters={
            "decisionContext": "Synthetic Matrix Gate Test",
            "workflowOutputs": {
                "evidence-retrieval-agent": {
                    "dataMode": "verified_real_data",
                    "isSimulated": False,
                    "verificationStatus": "verified",
                    "findingsCount": 1,
                    "findings": [{"title": "Verified Fact", "source": "Test Lab", "credibility": "high"}],
                },
                "tradeoff-analysis-agent": to_resp.data,
                "consistency-qa-agent": {
                    "overallStatus": "passed",
                    "canProceedToDecision": True,
                    "blockingErrorsCount": 0,
                    "warningsCount": 0,
                    "findings": [],
                },
            },
        },
    )
    rec_resp = await rec_agent.execute(rec_req)
    assert rec_resp.status == "succeeded"
    assert rec_resp.data["recommendationStatus"] != "verified_recommendation"
    assert rec_resp.data["recommendationStatus"] == "conditional_recommendation"
    assert rec_resp.data["dataMode"] == "demo_simulation"
    assert rec_resp.data["isSimulated"] is True
    assert any("synthetic demo performance matrix" in r.lower() for r in rec_resp.data["syntheticInputReasons"])


@pytest.mark.asyncio
async def test_4_canonical_demo_terrain_grid_labeled_as_simulation_data():
    """
    4. Canonical demo terrain grids (when gridData is omitted) are explicitly labeled as
       DEMO / SIMULATION data and fail closed when requireRealData=True.
    """
    terrain_agent = TerrainAnalysisAgent()
    req = AgentTaskRequest(
        task_type="analyze_terrain",
        context=_make_context("task-ter-4a"),
        parameters={"cellSizeM": 30.0, "slopeThresholdDeg": 15.0},
    )
    resp = await terrain_agent.execute(req)
    assert resp.status == "succeeded"
    assert resp.data["dataMode"] == "demo_simulation"
    assert resp.data["isSimulated"] is True
    assert resp.data["terrainSource"] == "canonical_demo_grid_simulation"
    assert "[DEMO / SIMULATION]" in resp.evidence_findings[0].title

    # Fails closed when requireRealData=True and no real gridData is supplied
    req_strict = AgentTaskRequest(
        task_type="analyze_terrain",
        context=_make_context("task-ter-4b"),
        parameters={"cellSizeM": 30.0, "slopeThresholdDeg": 15.0, "requireRealData": True},
    )
    resp_strict = await terrain_agent.execute(req_strict)
    assert resp_strict.status == "failed"
    assert resp_strict.error is not None
    assert resp_strict.error.code == "MISSING_REAL_TERRAIN_DATA"


@pytest.mark.asyncio
async def test_5_synthetic_risk_observations_labeled_as_simulation_data():
    """
    5. Synthetic risk observations are explicitly labeled as DEMO / SIMULATION data
       and fail closed when requireRealData=True.
    """
    risk_agent = BayesianRiskAssessmentAgent()
    req = AgentTaskRequest(
        task_type="assess_risk",
        context=_make_context("task-risk-5a"),
        parameters={
            "priorAlpha": 2.0,
            "priorBeta": 20.0,
            "trials": 50,
            "failures": 5,
            "isSimulated": True,
            "dataMode": "demo_simulation",
        },
    )
    resp = await risk_agent.execute(req)
    assert resp.status == "succeeded"
    assert resp.data["dataMode"] == "demo_simulation"
    assert resp.data["isSimulated"] is True
    assert resp.data["observationSource"] == "synthetic_demo_observations"
    assert "[DEMO / SIMULATION]" in resp.evidence_findings[0].title

    # Fails closed when requireRealData=True and observations are flagged simulated
    req_strict = AgentTaskRequest(
        task_type="assess_risk",
        context=_make_context("task-risk-5b"),
        parameters={
            "priorAlpha": 2.0,
            "priorBeta": 20.0,
            "trials": 50,
            "failures": 5,
            "isSimulated": True,
            "requireRealData": True,
        },
    )
    resp_strict = await risk_agent.execute(req_strict)
    assert resp_strict.status == "failed"
    assert resp_strict.error is not None
    assert resp_strict.error.code == "MISSING_REAL_RISK_OBSERVATIONS"


@pytest.mark.asyncio
async def test_6_qa_agent_flags_synthetic_and_unverified_analytical_inputs():
    """
    6. ConsistencyQAAgent flags any synthetic or unverified analytical inputs with
       PROV_SIMULATION_DATA_DETECTED (warning in demo mode, blocking error in requireRealData mode).
    """
    qa_agent = ConsistencyQAAgent()
    simulated_outputs = {
        "evidence-retrieval-agent": {
            "dataMode": "demo_simulation",
            "isSimulated": True,
            "verificationStatus": "simulated_unverified",
            "findingsCount": 2,
            "findings": [
                {"title": "[DEMO / SIMULATION] Template 1", "credibility": "medium", "confidenceScore": 0.75}
            ],
        },
        "terrain-analysis-agent": {
            "dataMode": "demo_simulation",
            "isSimulated": True,
            "terrainSource": "canonical_demo_grid_simulation",
            "elevationMetrics": {"minM": 410.0, "maxM": 530.0},
            "slopeMetrics": {"meanSlopeDeg": 12.0, "engineUsed": "osgeo.gdal"},
            "dataQuality": {"validPixelPct": 100.0},
        },
        "bayesian-risk-agent": {
            "dataMode": "demo_simulation",
            "isSimulated": True,
            "observationSource": "synthetic_demo_observations",
            "model": "Beta-Binomial",
            "engine": "pymc-container",
            "fallbackUsed": False,
            "posteriorMean": 0.10,
            "posteriorDistribution": {"mean": 0.10},
            "mcmcDiagnostics": {"converged": True, "rHatMax": 1.001, "ess": 1200.0, "divergences": 0},
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Mandatory human review.",
        },
        "tradeoff-analysis-agent": {
            "dataMode": "demo_simulation",
            "isSimulated": True,
            "matrixSource": "synthetic_demo_profile",
            "alternativesEvaluated": 2,
            "rankings": [
                {"rank": 1, "alternativeId": "a1", "alternativeName": "A1", "score": 0.82},
                {"rank": 2, "alternativeId": "a2", "alternativeName": "A2", "score": 0.45},
            ],
            "criteriaSpecification": [
                {"id": "c1", "name": "C1", "normalizedWeight": 1.0, "direction": "benefit"}
            ],
            "rankStability": {"stabilityScore": 1.0},
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Mandatory human review.",
        },
    }

    # Default mode -> emits PROV_SIMULATION_DATA_DETECTED warning (passed_with_warnings)
    req_warn = AgentTaskRequest(
        task_type="audit_workflow_outputs",
        context=_make_context("task-qa-6a"),
        parameters={"workflowOutputs": simulated_outputs},
    )
    resp_warn = await qa_agent.execute(req_warn)
    assert resp_warn.status == "succeeded"
    assert resp_warn.data["overallStatus"] == "passed_with_warnings"
    assert resp_warn.data["dataMode"] == "demo_simulation"
    assert resp_warn.data["isSimulated"] is True
    assert set(resp_warn.data["simulatedStages"]) == {
        "evidence-retrieval-agent",
        "terrain-analysis-agent",
        "bayesian-risk-agent",
        "tradeoff-analysis-agent",
    }
    prov_findings = [
        f for f in resp_warn.data["findings"] if f["ruleId"] == "PROV_SIMULATION_DATA_DETECTED"
    ]
    assert len(prov_findings) == 1
    assert prov_findings[0]["severity"] == "warning"

    # Strict requireRealData=True mode -> emits PROV_SIMULATION_DATA_DETECTED blocking error (failed)
    req_err = AgentTaskRequest(
        task_type="audit_workflow_outputs",
        context=_make_context("task-qa-6b"),
        parameters={
            "workflowOutputs": simulated_outputs,
            "analysisParameters": {"requireRealData": True},
        },
    )
    resp_err = await qa_agent.execute(req_err)
    assert resp_err.status == "succeeded"
    assert resp_err.data["overallStatus"] == "failed"
    assert resp_err.data["canProceedToDecision"] is False
    prov_err_findings = [
        f for f in resp_err.data["findings"] if f["ruleId"] == "PROV_SIMULATION_DATA_DETECTED"
    ]
    assert len(prov_err_findings) == 1
    assert prov_err_findings[0]["severity"] == "error"
