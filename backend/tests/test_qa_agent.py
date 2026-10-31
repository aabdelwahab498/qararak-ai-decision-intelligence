import pytest
from app.agents.adapters.qa_agent import ConsistencyQAAgent, QACategory, QASeverity
from app.agents.contract import AgentExecutionContext, AgentTaskRequest
from app.agents.dispatcher import AgentDispatcher
from app.agents.registry import AgentRegistry


@pytest.fixture
def qa_agent():
    return ConsistencyQAAgent()


@pytest.fixture
def clean_workflow_outputs():
    """
    Simulates a fully consistent, reliable multi-agent decision support pipeline output:
    1. Evidence Retrieval: 2 high-credibility findings
    2. Bayesian Risk: Converged PyMC MCMC model (rHat 1.01, 0 divergences)
    3. Terrain Analysis: Valid GDAL native calculation (100% valid pixels)
    4. Trade-Off Analysis: Stable TOPSIS/WSM ranking with 100% rank stability
    """
    return {
        "evidence-retrieval-agent": {
            "findingsCount": 2,
            "findings": [
                {
                    "title": "AESA Radar Performance Benchmark",
                    "credibility": "high",
                    "confidenceScore": 0.95,
                    "source": "IEEE Aerospace Transactions",
                },
                {
                    "title": "COTS Surveillance Radar Flight Trials",
                    "credibility": "medium",
                    "confidenceScore": 0.88,
                    "source": "Aviation Week Test Data",
                },
            ],
        },
        "bayesian-risk-agent": {
            "model": "pymc-mcmc-bernoulli-beta-v1",
            "posteriorMean": 0.085,
            "credibleInterval": {"lower": 0.03, "upper": 0.14, "mass": 0.95},
            "riskExceedance": {"criticalThreshold": 0.15, "exceedanceProbability": 0.021},
            "mcmcDiagnostics": {
                "converged": True,
                "rHatMax": 1.01,
                "ess": 550.0,
                "divergences": 0,
                "engine": "pymc-docker-container",
            },

            "governanceNotice": (
                "CONSEQUENTIAL DECISION SAFEGUARD: Risk estimates are probabilistic decision support. "
                "Final decisions require human authority."
            ),
        },
        "terrain-analysis-agent": {
            "elevationMetrics": {"minM": 100.0, "maxM": 350.0},
            "slopeMetrics": {
                "meanSlopeDeg": 12.5,
                "engineUsed": "osgeo.gdal-container",
            },
            "dataQuality": {"validPixelPct": 100.0, "gridRows": 10, "gridCols": 10},
        },
        "tradeoff-analysis-agent": {
            "method": "both",
            "alternativesEvaluated": 3,
            "criteriaEvaluated": 3,
            "criteriaSpecification": [
                {"id": "range", "name": "Range (NM)", "normalizedWeight": 0.40, "direction": "benefit"},
                {"id": "cost", "name": "Cost ($M)", "normalizedWeight": 0.30, "direction": "cost"},
                {"id": "failure", "name": "Failure Rate (%)", "normalizedWeight": 0.30, "direction": "cost"},
            ],
            "rankings": [
                {"rank": 1, "alternativeId": "alt-opt-a", "score": 0.7850},
                {"rank": 2, "alternativeId": "alt-opt-b", "score": 0.6120},
                {"rank": 3, "alternativeId": "alt-opt-c", "score": 0.3540},
            ],
            "rankStability": {
                "stabilityScore": 1.0,
                "robustTopAlternative": True,
                "totalPerturbationsEvaluated": 6,
            },
            "governanceNotice": (
                "CONSEQUENTIAL DECISION SAFEGUARD: Rankings are advisory mathematical preference models. "
                "Autonomous decisions are strictly prohibited."
            ),
        },
    }


# =====================================================================
# 1. Manifest and Contract Tests
# =====================================================================

@pytest.mark.asyncio
async def test_qa_agent_manifest(qa_agent):
    manifest = qa_agent.manifest
    assert manifest.id == "consistency-qa-agent"
    assert manifest.category == "qa"
    assert manifest.contract_version == "1.0.0"
    assert manifest.implementation_version == "1.0.0"
    assert "audit_workflow_outputs" in manifest.supported_task_types
    assert "validate_consistency" in manifest.supported_task_types
    assert "verify_statistical_reliability" in manifest.supported_task_types
    assert "multi_agent_output_validation" in manifest.capabilities
    assert "consistency_auditing" in manifest.capabilities
    assert "statistical_reliability_verification" in manifest.capabilities
    assert await qa_agent.check_readiness() is True


# =====================================================================
# 2. Clean Passing Multi-Agent Pipeline Test
# =====================================================================

@pytest.mark.asyncio
async def test_clean_pipeline_audit_passes(qa_agent, clean_workflow_outputs):
    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(
            correlationId="corr-clean",
            taskId="task-qa-clean",
            triggeredByUserId="usr-qa-analyst",
        ),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "passed"
    assert data["canProceedToDecision"] is True
    assert data["blockingErrorsCount"] == 0
    assert data["warningsCount"] == 0
    assert len(data["findings"]) == 0
    assert "CONSEQUENTIAL DECISION SAFEGUARD" in data["governanceNotice"]


# =====================================================================
# 3. Statistical Reliability Rules (PyMC / MCMC)
# =====================================================================

@pytest.mark.asyncio
async def test_mcmc_non_convergence_blocks_decision(qa_agent, clean_workflow_outputs):
    """
    CRITICAL RULE: If PyMC MCMC converged is False, the QA agent must flag a BLOCKING ERROR
    and set canProceedToDecision = False.
    """
    clean_workflow_outputs["bayesian-risk-agent"]["mcmcDiagnostics"]["converged"] = False

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-stat", taskId="t-stat", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "failed"
    assert data["canProceedToDecision"] is False
    assert data["blockingErrorsCount"] >= 1

    finding = next(f for f in data["findings"] if f["ruleId"] == "STAT_MCMC_CONVERGENCE")
    assert finding["severity"] == "error"
    assert finding["category"] == "statistical_reliability"
    assert finding["observedValue"] is False
    assert "Increase sample draws" in finding["remediation"]


@pytest.mark.asyncio
async def test_mcmc_excessive_rhat_blocks_decision(qa_agent, clean_workflow_outputs):
    """If R-hat exceeds 1.05, it must be flagged as a blocking error."""
    clean_workflow_outputs["bayesian-risk-agent"]["mcmcDiagnostics"]["rHatMax"] = 1.15

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-stat", taskId="t-stat", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "failed"
    assert data["canProceedToDecision"] is False

    finding = next(f for f in data["findings"] if f["ruleId"] == "STAT_RHAT_EXCEEDED")
    assert finding["severity"] == "error"
    assert finding["observedValue"] == 1.15


@pytest.mark.asyncio
async def test_mcmc_divergences_blocks_decision(qa_agent, clean_workflow_outputs):
    """Approved PyMC gate: zero divergences. Any divergence is a blocking error."""
    clean_workflow_outputs["bayesian-risk-agent"]["mcmcDiagnostics"]["divergences"] = 1

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-stat", taskId="t-stat", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "failed"
    assert data["canProceedToDecision"] is False
    finding = next(f for f in data["findings"] if f["ruleId"] == "STAT_DIVERGENCES_DETECTED")
    assert finding["severity"] == "error"
    assert finding["observedValue"] == 1


@pytest.mark.asyncio
async def test_mcmc_insufficient_ess_blocks_decision(qa_agent, clean_workflow_outputs):
    """Approved PyMC gate: ESS > 300. Lower ESS is a blocking error."""
    clean_workflow_outputs["bayesian-risk-agent"]["mcmcDiagnostics"]["ess"] = 240.0

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-stat", taskId="t-stat", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "failed"
    assert data["canProceedToDecision"] is False
    finding = next(f for f in data["findings"] if f["ruleId"] == "STAT_ESS_INSUFFICIENT")
    assert finding["severity"] == "error"
    assert finding["observedValue"] == 240.0


@pytest.mark.asyncio
async def test_mcmc_missing_diagnostics_blocks_decision(qa_agent, clean_workflow_outputs):
    """Missing diagnostics must not be interpreted as successful convergence."""
    del clean_workflow_outputs["bayesian-risk-agent"]["mcmcDiagnostics"]

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-stat", taskId="t-stat", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "failed"
    assert data["canProceedToDecision"] is False
    finding = next(f for f in data["findings"] if f["ruleId"] == "STAT_MISSING_DIAGNOSTICS")
    assert finding["severity"] == "error"


@pytest.mark.asyncio
async def test_mcmc_fallback_warning_when_diagnostics_clean(qa_agent, clean_workflow_outputs):
    """Fallback engine with clean diagnostics issues a transparent warning."""
    clean_workflow_outputs["bayesian-risk-agent"]["engine"] = "fallback-scipy-beta-binomial"
    clean_workflow_outputs["bayesian-risk-agent"]["fallbackUsed"] = True

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-stat", taskId="t-stat", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "passed_with_warnings"
    assert data["canProceedToDecision"] is True
    finding = next(f for f in data["findings"] if f["ruleId"] == "STAT_FALLBACK_PROVENANCE_DISCLOSED")
    assert finding["severity"] == "warning"


# =====================================================================
# 4. Evidence Provenance Rules
# =====================================================================

@pytest.mark.asyncio
async def test_missing_evidence_stage_blocks_decision(qa_agent, clean_workflow_outputs):
    """Missing essential evidence prevents a verified recommendation (blocking error)."""
    del clean_workflow_outputs["evidence-retrieval-agent"]

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-evid", taskId="t-evid", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "failed"
    assert data["canProceedToDecision"] is False
    assert data["blockingErrorsCount"] >= 1
    finding = next(f for f in data["findings"] if f["ruleId"] == "EVID_MISSING_CROSS_REFERENCE")
    assert finding["severity"] == "error"



@pytest.mark.asyncio
async def test_low_credibility_evidence_warning(qa_agent, clean_workflow_outputs):
    """Low credibility sources trigger actionable QA warnings."""
    clean_workflow_outputs["evidence-retrieval-agent"]["findings"].append({
        "title": "Unverified Blog Post on Sensor Lifespans",
        "credibility": "low",
        "confidenceScore": 0.40,
    })

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-evid", taskId="t-evid", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    finding = next(f for f in data["findings"] if f["ruleId"] == "EVID_LOW_CREDIBILITY_SOURCE")
    assert finding["severity"] == "warning"
    assert "Unverified Blog Post" in finding["title"]


# =====================================================================
# 5. MCDA / Trade-Off Decision Consistency Rules
# =====================================================================

@pytest.mark.asyncio
async def test_non_monotonic_ranking_blocks_decision(qa_agent, clean_workflow_outputs):
    """If rank 1 has a lower score than rank 2, flag a blocking error."""
    clean_workflow_outputs["tradeoff-analysis-agent"]["rankings"] = [
        {"rank": 1, "alternativeId": "alt-flawed-1", "score": 0.4500},
        {"rank": 2, "alternativeId": "alt-flawed-2", "score": 0.8200},  # Rank 2 higher than Rank 1!
    ]

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-mcda", taskId="t-mcda", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "failed"
    assert data["canProceedToDecision"] is False
    finding = next(f for f in data["findings"] if f["ruleId"] == "MCDA_NON_MONOTONIC_RANKING")
    assert finding["severity"] == "error"


@pytest.mark.asyncio
async def test_unstable_rankings_triggers_warning(qa_agent, clean_workflow_outputs):
    """Sensitivity stability score < 70% must trigger a warning."""
    clean_workflow_outputs["tradeoff-analysis-agent"]["rankStability"] = {
        "stabilityScore": 0.50,  # 50% stability under +-20% weights
        "robustTopAlternative": False,
        "totalPerturbationsEvaluated": 6,
    }

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-mcda", taskId="t-mcda", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "passed_with_warnings"
    finding = next(f for f in data["findings"] if f["ruleId"] == "MCDA_UNSTABLE_TOP_ALTERNATIVE")
    assert finding["severity"] == "warning"
    assert "Conduct sensitivity workshop" in finding["remediation"]


# =====================================================================
# 6. Geospatial Quality & Provenance Rules (GDAL)
# =====================================================================

@pytest.mark.asyncio
async def test_gdal_fallback_and_nodata_detection(qa_agent, clean_workflow_outputs):
    clean_workflow_outputs["terrain-analysis-agent"]["slopeMetrics"]["engineUsed"] = "pure-python-fallback"
    clean_workflow_outputs["terrain-analysis-agent"]["dataQuality"]["validPixelPct"] = 92.0

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-geo", taskId="t-geo", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    rule_ids = [f["ruleId"] for f in data["findings"]]
    assert "GEO_FALLBACK_ENGINE_USED" in rule_ids
    assert "GEO_NODATA_CONTAMINATION" in rule_ids


# =====================================================================
# 7. Governance Safeguard Rule
# =====================================================================

@pytest.mark.asyncio
async def test_missing_governance_safeguard_blocks_decision(qa_agent, clean_workflow_outputs):
    """Consequential analytical agents lacking the safeguard notice trigger blocking errors."""
    clean_workflow_outputs["tradeoff-analysis-agent"]["governanceNotice"] = "Automated system decision choice."

    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-gov", taskId="t-gov", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await qa_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    assert data["overallStatus"] == "failed"
    assert data["canProceedToDecision"] is False
    finding = next(f for f in data["findings"] if f["ruleId"] == "GOV_MISSING_CONSEQUENTIAL_SAFEGUARD")
    assert finding["severity"] == "error"


# =====================================================================
# 8. Central Registry & Dispatcher Integration
# =====================================================================

@pytest.mark.asyncio
async def test_qa_agent_registered_in_central_registry(clean_workflow_outputs):
    registry = AgentRegistry()
    registry.register(ConsistencyQAAgent())
    assert registry.is_registered("consistency-qa-agent")

    dispatcher = AgentDispatcher(registry)
    request = AgentTaskRequest(
        taskType="audit_workflow_outputs",
        context=AgentExecutionContext(correlationId="c-disp", taskId="t-disp", triggeredByUserId="u1"),
        parameters={"workflowOutputs": clean_workflow_outputs},
    )

    response = await dispatcher.dispatch("consistency-qa-agent", request)
    assert response.status == "succeeded"
    assert response.agent_id == "consistency-qa-agent"
    assert response.data["overallStatus"] == "passed"
