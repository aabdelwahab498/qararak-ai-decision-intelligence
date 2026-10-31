import pytest
from app.agents.adapters.bayesian_risk_agent import BayesianRiskAssessmentAgent
from app.agents.contract import AgentExecutionContext, AgentTaskRequest
from app.agents.dispatcher import AgentDispatcher
from app.agents.registry import AgentRegistry


@pytest.fixture
def risk_agent():
    return BayesianRiskAssessmentAgent()


@pytest.mark.asyncio
async def test_bayesian_agent_manifest(risk_agent):
    manifest = risk_agent.manifest
    assert manifest.id == "bayesian-risk-agent"
    assert manifest.category == "risk"
    assert "assess_risk" in manifest.supported_task_types
    assert "quantify_uncertainty" in manifest.supported_task_types
    assert await risk_agent.check_readiness() is True


@pytest.mark.asyncio
async def test_bayesian_agent_analytical_computation(risk_agent):
    """
    Verifies real mathematical Bayesian posterior inference:
    Base Prior: Beta(2, 18) -> Prior Mean = 2 / 20 = 0.10 (10% failure baseline)
    Observation: 50 trials, 7 failures
    Posterior: Beta(2 + 7, 18 + 43) = Beta(9, 61)
    Posterior Mean = 9 / 70 = ~0.1286
    Threshold = 0.15
    """
    request = AgentTaskRequest(
        taskType="assess_risk",
        context=AgentExecutionContext(
            correlationId="corr-test-bayesian",
            taskId="task-bayesian-1",
            triggeredByUserId="usr-test-analyst",
        ),
        parameters={
            "priorAlpha": 2.0,
            "priorBeta": 18.0,
            "trials": 50,
            "failures": 7,
            "criticalRiskThreshold": 0.15,
            "credibleIntervalMass": 0.95,
        },
    )

    response = await risk_agent.execute(request)
    assert response.status == "succeeded"
    assert response.error is None
    data = response.data

    # Verify exact analytical posterior values
    assert data["model"] == "conjugate-beta-binomial-v1"
    assert data["posteriorDistribution"]["alpha"] == 9.0
    assert data["posteriorDistribution"]["beta"] == 61.0
    assert abs(data["posteriorMean"] - (9.0 / 70.0)) < 0.001

    # Verify credible interval bounds
    ci = data["credibleInterval"]
    assert ci["mass"] == 0.95
    assert ci["lower"] < data["posteriorMean"] < ci["upper"]
    assert 0.04 < ci["lower"] < 0.08
    assert 0.18 < ci["upper"] < 0.23

    # Verify exceedance probability
    exceed = data["riskExceedance"]
    assert exceed["criticalThreshold"] == 0.15
    assert 0.0 < exceed["exceedanceProbability"] < 1.0

    # Verify prior sensitivity stress test across 4 priors
    sensitivity = data["sensitivityAnalysis"]
    assert len(sensitivity) == 4
    prior_names = [s["priorName"] for s in sensitivity]
    assert any("Jeffreys" in n for n in prior_names)
    assert any("Skeptical" in n for n in prior_names)

    # Verify auditability: assumptions, limitations, and governance notice
    assert len(data["assumptionsAndLimitations"]) >= 2
    assert "CONSEQUENTIAL DECISION SAFEGUARD" in data["governanceNotice"]

    # Verify structured evidence finding
    assert len(response.evidence_findings) == 1
    finding = response.evidence_findings[0]
    assert finding.credibility == "high"
    assert "95% CI" in finding.key_findings[0]


@pytest.mark.asyncio
async def test_bayesian_agent_unsupported_task_type(risk_agent):
    request = AgentTaskRequest(
        taskType="unsupported_type",
        context=AgentExecutionContext(
            correlationId="corr-test",
            taskId="task-fail",
            triggeredByUserId="usr-test",
        ),
    )
    response = await risk_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "UNSUPPORTED_TASK_TYPE"


@pytest.mark.asyncio
async def test_bayesian_agent_invalid_parameters(risk_agent):
    request = AgentTaskRequest(
        taskType="assess_risk",
        context=AgentExecutionContext(
            correlationId="corr-test",
            taskId="task-fail",
            triggeredByUserId="usr-test",
        ),
        parameters={"priorAlpha": -1.0},
    )
    response = await risk_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "INVALID_PRIOR_PARAMETERS"


@pytest.mark.asyncio
async def test_bayesian_agent_dispatch_integration():
    registry = AgentRegistry()
    agent = BayesianRiskAssessmentAgent()
    registry.register(agent)
    dispatcher = AgentDispatcher(registry=registry)

    request = AgentTaskRequest(
        taskType="quantify_uncertainty",
        context=AgentExecutionContext(
            correlationId="corr-disp",
            taskId="task-disp-1",
            triggeredByUserId="usr-analyst",
        ),
        parameters={
            "trials": 100,
            "failures": 12,
            "criticalRiskThreshold": 0.10,
        },
    )

    response = await dispatcher.dispatch(agent_id="bayesian-risk-agent", request=request)
    assert response.status == "succeeded"
    assert response.data["posteriorMean"] > 0


@pytest.mark.asyncio
async def test_bayesian_agent_mcmc_reference_backend(risk_agent):
    """Verifies MCMC logistic covariate risk evaluation via reference tier."""
    request = AgentTaskRequest(
        taskType="assess_risk",
        context=AgentExecutionContext(
            correlationId="corr-mcmc-ref",
            taskId="task-mcmc-ref-1",
            triggeredByUserId="usr-risk-analyst",
        ),
        parameters={
            "modelType": "mcmc_logistic_covariate",
            "engineBackend": "reference",
            "covariates": [5.0, 10.0, 15.0, 20.0, 25.0, 30.0],
            "observations": [0, 0, 0, 1, 1, 1],
            "targetCovariate": 22.0,
            "criticalRiskThreshold": 0.20,
            "credibleIntervalMass": 0.95,
        },
    )

    response = await risk_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data
    assert data["model"] == "mcmc_logistic_covariate"
    assert data["engine"] == "bayesian.conjugate-reference-v1"
    assert data["targetCovariate"] == 22.0
    assert 0.0 < data["posteriorMean"] < 1.0
    assert data["credibleInterval"]["lower"] <= data["posteriorMean"] <= data["credibleInterval"]["upper"]
    assert "criticalThreshold" in data["riskExceedance"]
    assert "CONSEQUENTIAL DECISION SAFEGUARD" in data["governanceNotice"]

    # Verify structured evidence finding
    assert len(response.evidence_findings) == 1
    finding = response.evidence_findings[0]
    assert finding.credibility == "high"
    assert "22.0" in finding.title
    assert "Convergence" in finding.key_findings[2]


@pytest.mark.asyncio
async def test_bayesian_agent_mcmc_invalid_covariates(risk_agent):
    """Verifies validation error on mismatched observation data."""
    request = AgentTaskRequest(
        taskType="assess_risk",
        context=AgentExecutionContext(
            correlationId="corr-err",
            taskId="task-err-1",
            triggeredByUserId="usr-test",
        ),
        parameters={
            "modelType": "mcmc_logistic_covariate",
            "covariates": [10.0, 20.0],
            "observations": [0],  # Length mismatch
        },
    )
    response = await risk_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "INVALID_OBSERVATION_DATA"


@pytest.mark.asyncio
async def test_bayesian_agent_mcmc_container_backend(risk_agent):
    """Verifies real containerized PyMC MCMC execution through agent adapter."""
    from app.agents.adapters.pymc_engine import ContainerPyMCBackend
    if not ContainerPyMCBackend().is_available():
        pytest.skip("PyMC container runtime decision-intel-pymc:5.16.2 not available")

    request = AgentTaskRequest(
        taskType="assess_risk",
        context=AgentExecutionContext(
            correlationId="corr-mcmc-cont",
            taskId="task-mcmc-cont-1",
            triggeredByUserId="usr-risk-analyst",
        ),
        parameters={
            "modelType": "mcmc_logistic_covariate",
            "engineBackend": "container",
            "covariates": [4.0, 8.0, 12.0, 16.0, 20.0],
            "observations": [0, 0, 1, 0, 1],
            "targetCovariate": 15.0,
            "criticalRiskThreshold": 0.15,
            "credibleIntervalMass": 0.95,
            "draws": 200,
            "tune": 200,
            "chains": 2,
            "randomSeed": 42,
        },
    )

    response = await risk_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data
    assert data["model"] == "mcmc_logistic_covariate"
    assert "container" in data["engine"]
    assert 0.0 < data["posteriorMean"] < 1.0

    diag = data["diagnostics"]
    assert diag["chains"] == 2
    assert diag["max_r_hat"] <= 1.05
    assert diag["converged"] is True
    assert "parameters" in data
    assert "alpha" in data["parameters"]
    assert "beta" in data["parameters"]


@pytest.mark.asyncio
async def test_bayesian_agent_mcmc_non_converged_flagged_as_unreliable(risk_agent, monkeypatch):
    """
    EVIDENCE REQUIREMENT 2:
    Verifies that non-converged MCMC results (R-hat > 1.05 or divergences > 0)
    are explicitly flagged as UNRELIABLE, with credibility downgraded to 'unreliable',
    confidence score penalized to 0.10, and prominent critical warnings attached.
    """
    from app.agents.adapters.pymc_engine import ConjugateReferenceBackend

    def mock_run_inference(self, spec):
        return {
            "status": "success",
            "model_type": "mcmc_logistic_covariate",
            "engine_id": "mock-non-converged-pymc",
            "target_covariate": 20.0,
            "posterior_mean": 0.65,
            "posterior_std": 0.28,
            "credible_interval": {"mass": 0.95, "lower": 0.10, "upper": 0.95},
            "risk_exceedance": {"threshold": 0.15, "probability": 0.88},
            "parameters": {},
            "diagnostics": {
                "chains": 2,
                "draws": 100,
                "tune": 100,
                "divergences": 18,
                "max_r_hat": 1.24,
                "min_ess_bulk": 45.2,
                "converged": False,  # Non-converged!
            },
        }

    monkeypatch.setattr(ConjugateReferenceBackend, "run_inference", mock_run_inference)

    request = AgentTaskRequest(
        taskType="assess_risk",
        context=AgentExecutionContext(
            correlationId="corr-non-conv",
            taskId="task-non-conv-1",
            triggeredByUserId="usr-risk-analyst",
        ),
        parameters={
            "modelType": "mcmc_logistic_covariate",
            "engineBackend": "reference",
            "covariates": [5.0, 10.0, 15.0],
            "observations": [0, 0, 1],
            "targetCovariate": 20.0,
        },
    )

    response = await risk_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    # 1. Output data must explicitly state reliability and convergence failure
    assert data["reliability"] == "unreliable"
    assert data["convergenceStatus"] == "NON_CONVERGED_UNRELIABLE"
    assert data["riskExceedance"]["riskTier"] == "UNRELIABLE_MCMC_CONVERGENCE_FAILURE"

    # 2. Evidence finding must be downgraded and carry prominent warning
    assert len(response.evidence_findings) == 1
    finding = response.evidence_findings[0]
    assert finding.credibility == "unreliable"
    assert finding.confidence_score == 0.10
    assert "UNRELIABLE MCMC RISK ESTIMATE" in finding.title
    assert "CRITICAL WARNING" in finding.key_findings[0]
    assert "MUST NOT be used for consequential decisions" in finding.key_findings[0]


@pytest.mark.asyncio
async def test_bayesian_agent_mcmc_never_silently_replaces_with_beta_binomial(risk_agent):
    """
    EVIDENCE REQUIREMENT 3:
    Verifies that logistic regression is NEVER silently replaced with Beta-Binomial inference.
    1. If modelType='mcmc_logistic_covariate' is requested, the model in data is strictly 'mcmc_logistic_covariate'.
    2. Even when container fails or reference backend is used, model is NOT changed to 'conjugate-beta-binomial-v1'.
    3. If invalid observation/covariates data is passed, it rejects with INVALID_OBSERVATION_DATA rather than defaulting.
    """
    # Case 1: Valid MCMC request on reference fallback -> model remains mcmc_logistic_covariate
    request_valid = AgentTaskRequest(
        taskType="assess_risk",
        context=AgentExecutionContext(
            correlationId="corr-strict-model",
            taskId="task-strict-1",
            triggeredByUserId="usr-risk-analyst",
        ),
        parameters={
            "modelType": "mcmc_logistic_covariate",
            "engineBackend": "reference",
            "covariates": [10.0, 20.0, 30.0],
            "observations": [0, 1, 1],
            "targetCovariate": 25.0,
            # Even if trials and failures parameters are erroneously provided alongside:
            "trials": 100,
            "failures": 5,
        },
    )

    resp_valid = await risk_agent.execute(request_valid)
    assert resp_valid.status == "succeeded"
    assert resp_valid.data["model"] == "mcmc_logistic_covariate"
    assert resp_valid.data["model"] != "conjugate-beta-binomial-v1"
    assert "posteriorDistribution" not in resp_valid.data  # Beta-Binomial specific field
    assert "targetCovariate" in resp_valid.data

    # Case 2: Missing or empty covariates when modelType is mcmc_logistic_covariate -> explicit error
    request_missing = AgentTaskRequest(
        taskType="assess_risk",
        context=AgentExecutionContext(
            correlationId="corr-strict-err",
            taskId="task-strict-2",
            triggeredByUserId="usr-risk-analyst",
        ),
        parameters={
            "modelType": "mcmc_logistic_covariate",
            "covariates": [],
            "observations": [],
            # If default Beta-Binomial trials exist in params:
            "trials": 50,
            "failures": 5,
        },
    )

    resp_missing = await risk_agent.execute(request_missing)
    # Must FAIL with explicit error, NEVER silently default to Beta-Binomial
    assert resp_missing.status == "failed"
    assert resp_missing.error.code == "INVALID_OBSERVATION_DATA"
    assert "must be non-empty" in resp_missing.error.message
