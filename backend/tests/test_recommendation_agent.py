import pytest
from app.agents.adapters.recommendation_agent import RecommendationSynthesisAgent
from app.agents.contract import AgentExecutionContext, AgentTaskRequest
from app.agents.dispatcher import AgentDispatcher
from app.agents.registry import AgentRegistry


@pytest.fixture
def rec_agent():
    return RecommendationSynthesisAgent()


@pytest.fixture
def clean_multiagent_outputs():
    """Simulates a fully verified multi-agent upstream pipeline output."""
    return {
        "evidence-retrieval-agent": {
            "findingsCount": 2,
            "findings": [
                {
                    "title": "AESA Radar Operational Range Benchmark",
                    "credibility": "high",
                    "confidenceScore": 0.95,
                    "source": "IEEE Aerospace Transactions 2025",
                },
                {
                    "title": "COTS Radar Field Maintenance Data",
                    "credibility": "medium",
                    "confidenceScore": 0.88,
                    "source": "Defense Avionics Test Wing",
                },
            ],
        },
        "terrain-analysis-agent": {
            "elevationMetrics": {"minM": 120.0, "maxM": 410.0, "verticalReliefM": 290.0},
            "slopeMetrics": {"meanSlopeDeg": 14.2, "slopeThresholdDeg": 15.0},
            "dataQuality": {"validPixelPct": 100.0},
        },
        "bayesian-risk-agent": {
            "model": "pymc-mcmc-bernoulli-beta-v1",
            "priorDistribution": {"alpha": 2.0, "beta": 20.0},
            "posteriorMean": 0.082,
            "credibleInterval": {"lower": 0.035, "upper": 0.138, "mass": 0.95},
            "riskExceedance": {"criticalThreshold": 0.15, "exceedanceProbability": 0.018},
            "mcmcDiagnostics": {"converged": True, "rHatMax": 1.01, "ess": 620.0, "divergences": 0},
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Probabilistic decision support.",
        },
        "tradeoff-analysis-agent": {
            "method": "both",
            "alternativesEvaluated": 3,
            "criteriaEvaluated": 3,
            "criteriaSpecification": [
                {"id": "detection_range", "name": "Range (NM)", "normalizedWeight": 0.40, "direction": "benefit"},
                {"id": "procurement_cost", "name": "Procurement Cost ($M)", "normalizedWeight": 0.30, "direction": "cost"},
                {"id": "failure_rate_pct", "name": "Failure Rate (%)", "normalizedWeight": 0.30, "direction": "cost"},
            ],
            "rankings": [
                {
                    "rank": 1,
                    "alternativeId": "alt-opt-a",
                    "alternativeName": "Option A: Advanced AESA Radar",
                    "score": 0.7850,
                    "criterionContributions": {"detection_range": 0.40, "procurement_cost": 0.18, "failure_rate_pct": 0.205},
                },
                {
                    "rank": 2,
                    "alternativeId": "alt-opt-b",
                    "alternativeName": "Option B: Hybrid SAR/MTI Radar",
                    "score": 0.6120,
                    "criterionContributions": {"detection_range": 0.28, "procurement_cost": 0.21, "failure_rate_pct": 0.122},
                },
                {
                    "rank": 3,
                    "alternativeId": "alt-opt-c",
                    "alternativeName": "Option C: Commercial Off-The-Shelf Radar",
                    "score": 0.3540,
                    "criterionContributions": {"detection_range": 0.10, "procurement_cost": 0.25, "failure_rate_pct": 0.004},
                },
            ],
            "rankStability": {
                "stabilityScore": 1.0,
                "robustTopAlternative": True,
                "totalPerturbationsEvaluated": 6,
            },
            "assumptionsAndLimitations": [
                "Assumes linear compensatory utility across decision criteria.",
            ],
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Mathematical preference rankings.",
        },
        "consistency-qa-agent": {
            "overallStatus": "passed",
            "canProceedToDecision": True,
            "blockingErrorsCount": 0,
            "warningsCount": 0,
            "findings": [],
            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Quality assurance audit.",
        },
    }


# =====================================================================
# 1. Manifest and Contract Tests
# =====================================================================

@pytest.mark.asyncio
async def test_recommendation_agent_manifest(rec_agent):
    manifest = rec_agent.manifest
    assert manifest.id == "recommendation-synthesis-agent"
    assert manifest.category == "report"
    assert manifest.contract_version == "1.0.0"
    assert manifest.implementation_version == "1.0.0"
    assert "synthesize_recommendations" in manifest.supported_task_types
    assert "generate_decision_briefing" in manifest.supported_task_types
    assert "decision_briefing_synthesis" in manifest.capabilities
    assert "qa_gate_enforcement" in manifest.capabilities
    assert await rec_agent.check_readiness() is True


# =====================================================================
# 2. Verified Decision Briefing Synthesis
# =====================================================================

@pytest.mark.asyncio
async def test_clean_pipeline_generates_verified_recommendation(rec_agent, clean_multiagent_outputs):
    request = AgentTaskRequest(
        taskType="generate_decision_briefing",
        context=AgentExecutionContext(
            correlationId="corr-rec-clean",
            taskId="task-rec-1",
            triggeredByUserId="usr-strategic-director",
        ),
        parameters={
            "workflowOutputs": clean_multiagent_outputs,
            "decisionContext": "Maritime Patrol Airborne Radar Architecture Downselect",
        },
    )

    response = await rec_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["recommendationStatus"] == "verified_recommendation"
    assert data["canProceedToAuthorization"] is True
    assert "Option A: Advanced AESA Radar" in data["executiveSummary"]

    rec_alt = data["recommendedAlternative"]
    assert rec_alt is not None
    assert rec_alt["id"] == "alt-opt-a"
    assert rec_alt["score"] == 0.7850
    assert rec_alt["leadMarginPct"] == pytest.approx(17.3, 0.1)  # 0.785 - 0.612 = 0.173
    assert rec_alt["contingencyOption"]["id"] == "alt-opt-b"
    assert len(rec_alt["keyStrengths"]) >= 1

    # Check distinct sections
    assert len(data["facts"]) >= 3
    assert len(data["assumptions"]) >= 2
    assert len(data["uncertainties"]) >= 3

    # Check governance notice
    assert "CONSEQUENTIAL DECISION SAFEGUARD" in data["governanceNotice"]


# =====================================================================
# 3. QA Gate Enforcement: Block Authoritative Recommendation on Failure
# =====================================================================

@pytest.mark.asyncio
async def test_qa_failure_blocks_authoritative_recommendation(rec_agent, clean_multiagent_outputs):
    """
    CRITICAL RULE: If the upstream QA agent reports 'failed' or blocking errors,
    the recommendation agent MUST NOT issue an authoritative recommendation.
    """
    clean_multiagent_outputs["consistency-qa-agent"] = {
        "overallStatus": "failed",
        "canProceedToDecision": False,
        "blockingErrorsCount": 1,
        "warningsCount": 0,
        "findings": [
            {
                "id": "QA-STAT-001",
                "ruleId": "STAT_MCMC_CONVERGENCE",
                "severity": "error",
                "title": "MCMC Sampling Failed to Converge",
            }
        ],
    }

    request = AgentTaskRequest(
        taskType="synthesize_recommendations",
        context=AgentExecutionContext(correlationId="c-block", taskId="t-block", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_multiagent_outputs},
    )

    response = await rec_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["recommendationStatus"] == "blocked_by_qa_gates"
    assert data["canProceedToAuthorization"] is False
    assert data["recommendedAlternative"] is None
    assert "DECISION BRIEFING BLOCKED" in data["executiveSummary"]
    assert "MCMC Sampling Failed to Converge" in data["executiveSummary"]


# =====================================================================
# 4. Conditional Recommendation on QA Warnings
# =====================================================================

@pytest.mark.asyncio
async def test_qa_warnings_issue_conditional_recommendation(rec_agent, clean_multiagent_outputs):
    """If QA reports warnings but no blocking errors, issue conditional recommendation."""
    clean_multiagent_outputs["consistency-qa-agent"] = {
        "overallStatus": "passed_with_warnings",
        "canProceedToDecision": True,
        "blockingErrorsCount": 0,
        "warningsCount": 1,
        "findings": [
            {
                "id": "QA-STAT-002",
                "ruleId": "STAT_FALLBACK_PROVENANCE_DISCLOSED",
                "severity": "warning",
                "title": "Analytical Fallback Executed",
            }
        ],
    }

    request = AgentTaskRequest(
        taskType="synthesize_recommendations",
        context=AgentExecutionContext(correlationId="c-warn", taskId="t-warn", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_multiagent_outputs},
    )

    response = await rec_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["recommendationStatus"] == "conditional_recommendation"
    assert data["canProceedToAuthorization"] is True
    assert data["recommendedAlternative"] is not None


# =====================================================================
# 5. Traceability and Structure Validation
# =====================================================================

@pytest.mark.asyncio
async def test_traceability_of_facts_and_uncertainties(rec_agent, clean_multiagent_outputs):
    request = AgentTaskRequest(
        taskType="generate_decision_briefing",
        context=AgentExecutionContext(correlationId="c-trace", taskId="t-trace", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_multiagent_outputs},
    )

    response = await rec_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    # Every fact must have sourceAgent and credibility
    for fact in data["facts"]:
        assert "sourceAgent" in fact
        assert "statement" in fact
        assert "credibility" in fact

    # Uncertainties must contain Bayesian credible interval and sensitivity stability
    unc_metrics = [u["metric"] for u in data["uncertainties"]]
    assert "Posterior Failure Probability" in unc_metrics
    assert "MCDA Criteria-Weight Sensitivity Stability" in unc_metrics

    # Check evidence finding confidence
    assert len(response.evidence_findings) == 1
    finding = response.evidence_findings[0]
    assert finding.source_type == "briefing"
    assert finding.confidence_score >= 0.90


# =====================================================================
# 6. Central Registry & Dispatcher Integration
# =====================================================================

@pytest.mark.asyncio
async def test_recommendation_agent_registered_in_central_registry(clean_multiagent_outputs):
    registry = AgentRegistry()
    registry.register(RecommendationSynthesisAgent())
    assert registry.is_registered("recommendation-synthesis-agent")

    dispatcher = AgentDispatcher(registry)
    request = AgentTaskRequest(
        taskType="generate_decision_briefing",
        context=AgentExecutionContext(correlationId="c-disp", taskId="t-disp", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_multiagent_outputs},
    )

    response = await dispatcher.dispatch("recommendation-synthesis-agent", request)
    assert response.status == "succeeded"
    assert response.agent_id == "recommendation-synthesis-agent"
    assert response.data["recommendationStatus"] == "verified_recommendation"
