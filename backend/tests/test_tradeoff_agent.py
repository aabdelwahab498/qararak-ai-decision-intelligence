import math
import pytest
from app.agents.adapters.tradeoff_agent import TradeOffAnalysisAgent
from app.agents.contract import AgentExecutionContext, AgentTaskRequest
from app.agents.dispatcher import AgentDispatcher
from app.agents.registry import AgentRegistry


@pytest.fixture
def tradeoff_agent():
    return TradeOffAnalysisAgent()


@pytest.fixture
def sample_payload():
    """
    Standard decision scenario: 3 autonomous aerial sensor platforms evaluated
    across 4 criteria:
    - range_km: Benefit (higher is better, weight 0.35)
    - resolution_cm: Cost (lower number = finer resolution = better, weight 0.25)
    - unit_cost_k_usd: Cost (lower is better, weight 0.25)
    - payload_capacity_kg: Benefit (higher is better, weight 0.15)
    """
    return {
        "alternatives": [
            {"id": "alt-alpha", "name": "Platform Alpha (Long Range)", "description": "High-altitude reconnaissance"},
            {"id": "alt-bravo", "name": "Platform Bravo (High Resolution)", "description": "Tactical precision mapping"},
            {"id": "alt-charlie", "name": "Platform Charlie (Low Cost)", "description": "Budget swarm platform"},
        ],
        "criteria": [
            {"id": "range_km", "name": "Operational Range (km)", "weight": 0.35, "direction": "benefit"},
            {"id": "resolution_cm", "name": "Ground Resolution (cm)", "weight": 0.25, "direction": "cost"},
            {"id": "unit_cost_k_usd", "name": "Unit Cost ($k)", "weight": 0.25, "direction": "cost"},
            {"id": "payload_capacity_kg", "name": "Payload Capacity (kg)", "weight": 0.15, "direction": "benefit"},
        ],
        "performanceMatrix": {
            "alt-alpha": {
                "range_km": 1200.0,
                "resolution_cm": 25.0,
                "unit_cost_k_usd": 450.0,
                "payload_capacity_kg": 80.0,
            },
            "alt-bravo": {
                "range_km": 750.0,
                "resolution_cm": 5.0,
                "unit_cost_k_usd": 380.0,
                "payload_capacity_kg": 40.0,
            },
            "alt-charlie": {
                "range_km": 400.0,
                "resolution_cm": 40.0,
                "unit_cost_k_usd": 120.0,
                "payload_capacity_kg": 20.0,
            },
        },
        "method": "both",
        "perturbationPercent": 0.20,
    }


# =====================================================================
# 1. Manifest and Contract Tests
# =====================================================================

@pytest.mark.asyncio
async def test_tradeoff_agent_manifest(tradeoff_agent):
    manifest = tradeoff_agent.manifest
    assert manifest.id == "tradeoff-analysis-agent"
    assert manifest.category == "decision"
    assert manifest.contract_version == "1.0.0"
    assert manifest.implementation_version == "1.0.0"
    assert "evaluate_tradeoffs" in manifest.supported_task_types
    assert "rank_alternatives" in manifest.supported_task_types
    assert "multi_criteria_decision_analysis" in manifest.capabilities
    assert "topsis_ranking" in manifest.capabilities
    assert "weighted_sum_model" in manifest.capabilities
    assert "criteria_sensitivity_analysis" in manifest.capabilities
    assert await tradeoff_agent.check_readiness() is True


# =====================================================================
# 2. Mathematical Algorithm Tests: WSM and TOPSIS
# =====================================================================

@pytest.mark.asyncio
async def test_tradeoff_agent_wsm_and_topsis_execution(tradeoff_agent, sample_payload):
    """Verifies dual MCDA execution (WSM + TOPSIS) and ranking transparency."""
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(
            correlationId="corr-test-tradeoff",
            taskId="task-tradeoff-1",
            triggeredByUserId="usr-test-analyst",
        ),
        parameters=sample_payload,
    )

    response = await tradeoff_agent.execute(request)
    assert response.status == "succeeded"
    assert response.error is None
    data = response.data

    assert data["alternativesEvaluated"] == 3
    assert data["criteriaEvaluated"] == 4
    assert "topRecommendedAlternative" in data
    assert "rankings" in data

    rankings = data["rankings"]
    assert len(rankings) == 3

    # Check rank order consistency
    ranks = [r["rank"] for r in rankings]
    assert ranks == [1, 2, 3]

    for r in rankings:
        assert "alternativeId" in r
        assert "alternativeName" in r
        assert "score" in r
        assert "wsmScore" in r
        assert "topsisCloseness" in r
        assert "distanceToIdeal" in r
        assert "distanceToAntiIdeal" in r
        assert "criterionContributions" in r
        # Scores and distances must be finite and within plausible bounds
        assert 0.0 <= r["score"] <= 1.0
        assert 0.0 <= r["wsmScore"] <= 1.0
        assert 0.0 <= r["topsisCloseness"] <= 1.0
        assert r["distanceToIdeal"] >= 0.0
        assert r["distanceToAntiIdeal"] >= 0.0

    # Criterion contributions in WSM must sum exactly to the WSM score
    for r in rankings:
        contrib_sum = sum(r["criterionContributions"].values())
        assert abs(contrib_sum - r["wsmScore"]) < 1e-3

    # Verify Ideal and Anti-Ideal solutions are reported
    ideals = data["idealSolutions"]
    assert "idealPositiveSolution" in ideals
    assert "idealNegativeSolution" in ideals
    for c in sample_payload["criteria"]:
        cid = c["id"]
        assert cid in ideals["idealPositiveSolution"]
        assert cid in ideals["idealNegativeSolution"]


@pytest.mark.asyncio
async def test_tradeoff_wsm_hand_calculated_verification(tradeoff_agent):
    """
    Mathematical proof with hand-calculated benchmark:
    2 alternatives, 2 criteria:
    - Criterion A: Benefit, weight 0.6. Alt1=10, Alt2=20 -> min=10, max=20
      Alt1 norm = (10-10)/(20-10) = 0.0 -> contrib = 0.6 * 0.0 = 0.0
      Alt2 norm = (20-10)/(20-10) = 1.0 -> contrib = 0.6 * 1.0 = 0.6
    - Criterion B: Cost, weight 0.4. Alt1=5, Alt2=15 -> min=5, max=15
      Alt1 norm = (15-5)/(15-5) = 1.0 -> contrib = 0.4 * 1.0 = 0.4
      Alt2 norm = (15-15)/(15-5) = 0.0 -> contrib = 0.4 * 0.0 = 0.0
    WSM Score:
      Alt1 = 0.0 + 0.4 = 0.4000
      Alt2 = 0.6 + 0.0 = 0.6000
    Rank: Alt2 (1), Alt1 (2)
    """
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(
            correlationId="corr-wsm-hand-calc",
            taskId="task-wsm-1",
            triggeredByUserId="usr-test",
        ),
        parameters={
            "alternatives": [
                {"id": "alt-1", "name": "Option 1"},
                {"id": "alt-2", "name": "Option 2"},
            ],
            "criteria": [
                {"id": "crit-a", "name": "Criterion A (Benefit)", "weight": 0.6, "direction": "benefit"},
                {"id": "crit-b", "name": "Criterion B (Cost)", "weight": 0.4, "direction": "cost"},
            ],
            "performanceMatrix": {
                "alt-1": {"crit-a": 10.0, "crit-b": 5.0},
                "alt-2": {"crit-a": 20.0, "crit-b": 15.0},
            },
            "method": "wsm",
        },
    )

    response = await tradeoff_agent.execute(request)
    assert response.status == "succeeded"
    rankings = response.data["rankings"]

    alt2 = next(r for r in rankings if r["alternativeId"] == "alt-2")
    alt1 = next(r for r in rankings if r["alternativeId"] == "alt-1")

    assert alt2["rank"] == 1
    assert alt2["wsmScore"] == 0.6000
    assert alt2["criterionContributions"]["crit-a"] == 0.6000
    assert alt2["criterionContributions"]["crit-b"] == 0.0000

    assert alt1["rank"] == 2
    assert alt1["wsmScore"] == 0.4000
    assert alt1["criterionContributions"]["crit-a"] == 0.0000
    assert alt1["criterionContributions"]["crit-b"] == 0.4000


@pytest.mark.asyncio
async def test_tradeoff_topsis_direction_inversion(tradeoff_agent):
    """
    Verifies that changing a criterion from 'benefit' to 'cost' explicitly inverts
    the preference order for that dimension.
    """
    base_matrix = {
        "alt-fast": {"speed_knots": 45.0},
        "alt-slow": {"speed_knots": 15.0},
    }

    # Case 1: Speed is a BENEFIT (higher is better) -> alt-fast must win
    req_benefit = AgentTaskRequest(
        taskType="rank_alternatives",
        context=AgentExecutionContext(correlationId="c1", taskId="t1", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "alt-fast", "name": "Fast Vessel"},
                {"id": "alt-slow", "name": "Slow Vessel"},
            ],
            "criteria": [
                {"id": "speed_knots", "name": "Speed", "weight": 1.0, "direction": "benefit"},
            ],
            "performanceMatrix": base_matrix,
            "method": "topsis",
        },
    )
    res_benefit = await tradeoff_agent.execute(req_benefit)
    assert res_benefit.status == "succeeded"
    assert res_benefit.data["rankings"][0]["alternativeId"] == "alt-fast"
    assert res_benefit.data["rankings"][0]["score"] > res_benefit.data["rankings"][1]["score"]

    # Case 2: Speed is redefined as a COST (e.g. acoustic noise proxy where lower is better) -> alt-slow must win
    req_cost = AgentTaskRequest(
        taskType="rank_alternatives",
        context=AgentExecutionContext(correlationId="c2", taskId="t2", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "alt-fast", "name": "Fast Vessel"},
                {"id": "alt-slow", "name": "Slow Vessel"},
            ],
            "criteria": [
                {"id": "speed_knots", "name": "Speed", "weight": 1.0, "direction": "cost"},
            ],
            "performanceMatrix": base_matrix,
            "method": "topsis",
        },
    )
    res_cost = await tradeoff_agent.execute(req_cost)
    assert res_cost.status == "succeeded"
    assert res_cost.data["rankings"][0]["alternativeId"] == "alt-slow"
    assert res_cost.data["rankings"][0]["score"] > res_cost.data["rankings"][1]["score"]


# =====================================================================
# 3. Criteria Sensitivity Analysis Tests
# =====================================================================

@pytest.mark.asyncio
async def test_tradeoff_sensitivity_analysis(tradeoff_agent, sample_payload):
    """Verifies criteria-weight perturbation and rank stability reporting."""
    request = AgentTaskRequest(
        taskType="analyze_criteria_sensitivity",
        context=AgentExecutionContext(
            correlationId="corr-sensitivity",
            taskId="task-sens-1",
            triggeredByUserId="usr-test",
        ),
        parameters=sample_payload,
    )

    response = await tradeoff_agent.execute(request)
    assert response.status == "succeeded"
    data = response.data

    sens = data["rankStability"]
    assert "stabilityScore" in sens
    assert "totalPerturbationsEvaluated" in sens
    assert "rankReversalsObserved" in sens
    assert "robustTopAlternative" in sens
    assert "sensitivityDetails" in sens

    # 4 criteria * 2 directions (+20%, -20%) = 8 perturbations
    assert sens["totalPerturbationsEvaluated"] == 8
    assert 0.0 <= sens["stabilityScore"] <= 1.0
    assert sens["rankReversalsObserved"] + (sens["stabilityScore"] * 8) == pytest.approx(8, 0.01)

    for item in sens["sensitivityDetails"]:
        assert "criterionId" in item
        assert "criterionName" in item
        assert "perturbation" in item
        assert "topAlternativeAfterPerturbation" in item
        assert isinstance(item["rankReversed"], bool)


# =====================================================================
# 4. Zero-Variance & Degenerate Cases
# =====================================================================

@pytest.mark.asyncio
async def test_tradeoff_zero_variance_criterion(tradeoff_agent):
    """
    When all alternatives have the exact same score for a criterion (zero variance,
    max == min), the agent must not crash with division by zero and must treat
    the criterion stably.
    """
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-zero-var", taskId="t-zero-var", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "alt-1", "name": "Option 1"},
                {"id": "alt-2", "name": "Option 2"},
            ],
            "criteria": [
                {"id": "constant-crit", "name": "Constant Metric", "weight": 0.5, "direction": "benefit"},
                {"id": "varying-crit", "name": "Varying Metric", "weight": 0.5, "direction": "benefit"},
            ],
            "performanceMatrix": {
                "alt-1": {"constant-crit": 100.0, "varying-crit": 20.0},
                "alt-2": {"constant-crit": 100.0, "varying-crit": 80.0},
            },
            "method": "both",
        },
    )

    response = await tradeoff_agent.execute(request)
    assert response.status == "succeeded"
    rankings = response.data["rankings"]
    # alt-2 has higher varying-crit, so it should rank 1st
    assert rankings[0]["alternativeId"] == "alt-2"
    assert rankings[1]["alternativeId"] == "alt-1"


@pytest.mark.asyncio
async def test_tradeoff_identical_alternatives_degenerate_case(tradeoff_agent):
    """
    When all alternatives have identical performance across all criteria,
    TOPSIS separation distances are 0 (d+ = d- = 0). Closeness must return 0.50
    and tie-breaking must sort deterministically by alternative ID.
    """
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-ident", taskId="t-ident", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "alt-zebra", "name": "Zebra Option"},
                {"id": "alt-ant", "name": "Ant Option"},
            ],
            "criteria": [
                {"id": "speed", "name": "Speed", "weight": 1.0, "direction": "benefit"},
            ],
            "performanceMatrix": {
                "alt-zebra": {"speed": 50.0},
                "alt-ant": {"speed": 50.0},
            },
            "method": "topsis",
        },
    )

    response = await tradeoff_agent.execute(request)
    assert response.status == "succeeded"
    rankings = response.data["rankings"]
    assert len(rankings) == 2
    assert rankings[0]["topsisCloseness"] == 0.50
    assert rankings[1]["topsisCloseness"] == 0.50
    # Stable alphabetical tie-breaking: 'alt-ant' before 'alt-zebra'
    assert rankings[0]["alternativeId"] == "alt-ant"
    assert rankings[1]["alternativeId"] == "alt-zebra"
    assert rankings[0]["rank"] == 1
    assert rankings[1]["rank"] == 2


# =====================================================================
# 5. Input Validation Error Handling
# =====================================================================

@pytest.mark.asyncio
async def test_tradeoff_validation_under_two_alternatives(tradeoff_agent):
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-err", taskId="t-err", triggeredByUserId="u1"),
        parameters={
            "alternatives": [{"id": "single-alt", "name": "Solo"}],
            "criteria": [{"id": "c1", "name": "C1", "weight": 1.0}],
            "performanceMatrix": {"single-alt": {"c1": 10.0}},
        },
    )
    response = await tradeoff_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "INVALID_ALTERNATIVES_COUNT"


@pytest.mark.asyncio
async def test_tradeoff_validation_zero_criteria(tradeoff_agent):
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-err", taskId="t-err", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "a1", "name": "A1"},
                {"id": "a2", "name": "A2"},
            ],
            "criteria": [],
            "performanceMatrix": {"a1": {}, "a2": {}},
        },
    )
    response = await tradeoff_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "INVALID_CRITERIA_COUNT"


@pytest.mark.asyncio
async def test_tradeoff_validation_negative_weight(tradeoff_agent):
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-err", taskId="t-err", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "a1", "name": "A1"},
                {"id": "a2", "name": "A2"},
            ],
            "criteria": [
                {"id": "c1", "name": "C1", "weight": -0.5},
            ],
            "performanceMatrix": {"a1": {"c1": 1.0}, "a2": {"c1": 2.0}},
        },
    )
    response = await tradeoff_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "INVALID_CRITERIA_WEIGHT"


@pytest.mark.asyncio
async def test_tradeoff_validation_zero_total_weight(tradeoff_agent):
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-err", taskId="t-err", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "a1", "name": "A1"},
                {"id": "a2", "name": "A2"},
            ],
            "criteria": [
                {"id": "c1", "name": "C1", "weight": 0.0},
            ],
            "performanceMatrix": {"a1": {"c1": 1.0}, "a2": {"c1": 2.0}},
        },
    )
    response = await tradeoff_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "ZERO_TOTAL_WEIGHT"


@pytest.mark.asyncio
async def test_tradeoff_validation_missing_matrix_value(tradeoff_agent):
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-err", taskId="t-err", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "a1", "name": "A1"},
                {"id": "a2", "name": "A2"},
            ],
            "criteria": [
                {"id": "c1", "name": "C1", "weight": 0.5},
                {"id": "c2", "name": "C2", "weight": 0.5},
            ],
            "performanceMatrix": {
                "a1": {"c1": 10.0, "c2": 20.0},
                "a2": {"c1": 15.0},  # missing c2
            },
        },
    )
    response = await tradeoff_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "MISSING_MATRIX_VALUE"


@pytest.mark.asyncio
async def test_tradeoff_validation_nan_matrix_value(tradeoff_agent):
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-err", taskId="t-err", triggeredByUserId="u1"),
        parameters={
            "alternatives": [
                {"id": "a1", "name": "A1"},
                {"id": "a2", "name": "A2"},
            ],
            "criteria": [
                {"id": "c1", "name": "C1", "weight": 1.0},
            ],
            "performanceMatrix": {
                "a1": {"c1": float("nan")},
                "a2": {"c1": 15.0},
            },
        },
    )
    response = await tradeoff_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "NON_NUMERIC_MATRIX_VALUE"


@pytest.mark.asyncio
async def test_tradeoff_unsupported_task_type(tradeoff_agent):
    request = AgentTaskRequest(
        taskType="arbitrary_unsupported_task",
        context=AgentExecutionContext(correlationId="c-err", taskId="t-err", triggeredByUserId="u1"),
        parameters={},
    )
    response = await tradeoff_agent.execute(request)
    assert response.status == "failed"
    assert response.error.code == "UNSUPPORTED_TASK_TYPE"


# =====================================================================
# 6. Human Oversight Safeguard and Evidence Governance
# =====================================================================

@pytest.mark.asyncio
async def test_tradeoff_governance_notice_and_evidence(tradeoff_agent, sample_payload):
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-gov", taskId="t-gov", triggeredByUserId="u1"),
        parameters=sample_payload,
    )
    response = await tradeoff_agent.execute(request)
    assert response.status == "succeeded"

    # 1. Governance Notice in Output
    notice = response.data["governanceNotice"]
    assert "CONSEQUENTIAL DECISION SAFEGUARD" in notice
    assert "advisory" in notice.lower() or "human authority" in notice.lower()

    # 2. Evidence Finding Provenance
    assert len(response.evidence_findings) == 1
    finding = response.evidence_findings[0]
    assert finding.source_type == "analysis"
    assert finding.credibility == "high"
    assert 0.0 <= finding.confidence_score <= 1.0
    assert len(finding.key_findings) >= 2


# =====================================================================
# 7. Dispatcher & Central Registry Integration
# =====================================================================

@pytest.mark.asyncio
async def test_tradeoff_agent_registered_in_central_registry(sample_payload):
    """Verifies that TradeOffAnalysisAgent is discoverable and executable via registry and dispatcher."""
    registry = AgentRegistry()
    registry.register(TradeOffAnalysisAgent())
    assert registry.is_registered("tradeoff-analysis-agent")

    dispatcher = AgentDispatcher(registry)
    request = AgentTaskRequest(
        taskType="evaluate_tradeoffs",
        context=AgentExecutionContext(correlationId="c-disp", taskId="t-disp", triggeredByUserId="u1"),
        parameters=sample_payload,
    )

    response = await dispatcher.dispatch("tradeoff-analysis-agent", request)
    assert response.status == "succeeded"
    assert response.agent_id == "tradeoff-analysis-agent"
    assert response.data["alternativesEvaluated"] == 3
