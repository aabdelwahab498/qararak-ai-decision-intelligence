import os
import time
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.models.orchestration import WorkflowExecutionModel, WorkflowTaskModel
from app.orchestration.contract import (
    TaskDependency,
    WorkflowExecution,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter
from app.orchestration.repository import WorkflowExecutionRepository
from app.orchestration.runner import DurableWorkflowRunner
from app.agents.registry import default_agent_registry


# Strict isolated Postgres configuration check
TEST_POSTGRES_ASYNC_URI = os.getenv("TEST_POSTGRES_ASYNC_URI")

if not TEST_POSTGRES_ASYNC_URI:
    pytest.skip(
        "TEST_POSTGRES_ASYNC_URI not configured. Skipping recommendation orchestration pilot test.",
        allow_module_level=True,
    )

assert "5435" in TEST_POSTGRES_ASYNC_URI, "Must target isolated test port 5435"
assert "5433" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch PoC port 5433"
assert "poc_checkpoints_db" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch poc_checkpoints_db"


@pytest.mark.asyncio
async def test_full_pipeline_recommendation_orchestration_pilot():
    """
    PHASE 3C MULTI-AGENT ORCHESTRATION PILOT PROOF:
    Executes a complete 5-stage strategic decision-support pipeline through the
    Central Orchestrator (ADR-009) and validates durable persistence in PostgreSQL on port 5435:

    Stage 1: 'evidence-retrieval-agent' (synthesizes sensor payload technical benchmarks)
    Stage 2: 'bayesian-risk-agent' (computes failure probability & credible bounds)
    Stage 3: 'tradeoff-analysis-agent' (evaluates competing strategic alternatives)
    Stage 4: 'consistency-qa-agent' (audits cross-agent outputs for statistical reliability,
             evidence provenance, and decision consistency).
    Stage 5: 'recommendation-synthesis-agent' (synthesizes facts, assumptions, uncertainties,
             and verified recommendations into an executive decision briefing).
    """
    exec_id = f"exec-rec-{int(time.time() * 1000) % 1000000}"
    corr_id = f"corr-{exec_id}"

    engine = create_async_engine(TEST_POSTGRES_ASYNC_URI, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    repo = WorkflowExecutionRepository()
    dispatch_adapter = OrchestratorDispatchAdapter()
    runner = DurableWorkflowRunner(
        session_factory=factory,
        repository=repo,
        dispatch_adapter=dispatch_adapter,
        max_concurrency=2,
        registry=default_agent_registry,
    )

    # 1. Define 5-Stage Strategic Decision Workflow
    workflow = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=corr_id,
        status=WorkflowExecutionStatus.PENDING,
        tasks=[
            WorkflowTask(
                task_id="s1-evidence",
                agent_id="evidence-retrieval-agent",
                task_type="synthesize_evidence",
                parameters={
                    "query": "Maritime patrol radar sensor reliability and coverage metrics",
                    "maxResults": 2,
                    "minCredibility": "high",
                },
                dependencies=[],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="s2-risk",
                agent_id="bayesian-risk-agent",
                task_type="assess_risk",
                parameters={
                    "priorAlpha": 2.0,
                    "priorBeta": 20.0,
                    "trials": 50,
                    "failures": 5,
                    "criticalRiskThreshold": 0.15,
                    "credibleIntervalMass": 0.95,
                },
                dependencies=[
                    TaskDependency(task_id="s1-evidence", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="s3-tradeoff",
                agent_id="tradeoff-analysis-agent",
                task_type="evaluate_tradeoffs",
                parameters={
                    "alternatives": [
                        {"id": "alt-opt-a", "name": "Option A: Advanced AESA Radar"},
                        {"id": "alt-opt-b", "name": "Option B: Hybrid SAR/MTI Radar"},
                        {"id": "alt-opt-c", "name": "Option C: Commercial Off-The-Shelf Radar"},
                    ],
                    "criteria": [
                        {"id": "detection_range", "name": "Detection Range (NM)", "weight": 0.40, "direction": "benefit"},
                        {"id": "procurement_cost", "name": "Procurement Cost ($M)", "weight": 0.30, "direction": "cost"},
                        {"id": "failure_rate_pct", "name": "Operational Failure Rate (%)", "weight": 0.30, "direction": "cost"},
                    ],
                    "performanceMatrix": {
                        "alt-opt-a": {"detection_range": 220.0, "procurement_cost": 4.5, "failure_rate_pct": 8.0},
                        "alt-opt-b": {"detection_range": 160.0, "procurement_cost": 2.8, "failure_rate_pct": 9.5},
                        "alt-opt-c": {"detection_range": 95.0, "procurement_cost": 1.2, "failure_rate_pct": 14.0},
                    },
                    "method": "both",
                    "perturbationPercent": 0.20,
                },
                dependencies=[
                    TaskDependency(task_id="s2-risk", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="s4-qa",
                agent_id="consistency-qa-agent",
                task_type="audit_workflow_outputs",
                parameters={
                    "workflowOutputs": {
                        "evidence-retrieval-agent": {
                            "findingsCount": 2,
                            "findings": [
                                {
                                    "title": "AESA Radar Performance Benchmark",
                                    "credibility": "high",
                                    "confidenceScore": 0.95,
                                },
                            ],
                        },
                        "bayesian-risk-agent": {
                            "model": "conjugate-beta-binomial-v1",
                            "posteriorMean": 0.097,
                            "credibleInterval": {"lower": 0.04, "upper": 0.16, "mass": 0.95},
                            "riskExceedance": {"criticalThreshold": 0.15, "exceedanceProbability": 0.035},
                            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Probabilistic decision support.",
                        },
                        "tradeoff-analysis-agent": {
                            "alternativesEvaluated": 3,
                            "criteriaEvaluated": 3,
                            "criteriaSpecification": [
                                {"id": "detection_range", "normalizedWeight": 0.40},
                                {"id": "procurement_cost", "normalizedWeight": 0.30},
                                {"id": "failure_rate_pct", "normalizedWeight": 0.30},
                            ],
                            "rankings": [
                                {"rank": 1, "alternativeId": "alt-opt-a", "score": 0.7420},
                                {"rank": 2, "alternativeId": "alt-opt-b", "score": 0.5890},
                                {"rank": 3, "alternativeId": "alt-opt-c", "score": 0.3810},
                            ],
                            "rankStability": {
                                "stabilityScore": 1.0,
                                "robustTopAlternative": True,
                            },
                            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Advisory trade-off preferences.",
                        },
                    },
                },
                dependencies=[
                    TaskDependency(task_id="s3-tradeoff", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="s5-rec",
                agent_id="recommendation-synthesis-agent",
                task_type="generate_decision_briefing",
                parameters={
                    "decisionContext": "Airborne Maritime Patrol Radar Selection",
                    "workflowOutputs": {
                        "evidence-retrieval-agent": {
                            "findingsCount": 2,
                            "findings": [
                                {
                                    "title": "AESA Radar Performance Benchmark",
                                    "credibility": "high",
                                    "confidenceScore": 0.95,
                                    "source": "IEEE Aerospace 2025",
                                },
                            ],
                        },
                        "bayesian-risk-agent": {
                            "model": "conjugate-beta-binomial-v1",
                            "posteriorMean": 0.097,
                            "credibleInterval": {"lower": 0.04, "upper": 0.16, "mass": 0.95},
                            "riskExceedance": {"criticalThreshold": 0.15, "exceedanceProbability": 0.035},
                            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Probabilistic decision support.",
                        },
                        "tradeoff-analysis-agent": {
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
                                    "score": 0.7420,
                                    "criterionContributions": {"detection_range": 0.40, "procurement_cost": 0.18, "failure_rate_pct": 0.162},
                                },
                                {
                                    "rank": 2,
                                    "alternativeId": "alt-opt-b",
                                    "alternativeName": "Option B: Hybrid SAR/MTI Radar",
                                    "score": 0.5890,
                                    "criterionContributions": {"detection_range": 0.28, "procurement_cost": 0.21, "failure_rate_pct": 0.099},
                                },
                                {
                                    "rank": 3,
                                    "alternativeId": "alt-opt-c",
                                    "alternativeName": "Option C: Commercial Off-The-Shelf Radar",
                                    "score": 0.3810,
                                    "criterionContributions": {"detection_range": 0.10, "procurement_cost": 0.25, "failure_rate_pct": 0.031},
                                },
                            ],
                            "rankStability": {
                                "stabilityScore": 1.0,
                                "robustTopAlternative": True,
                            },
                            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Advisory trade-off preferences.",
                        },
                        "consistency-qa-agent": {
                            "overallStatus": "passed",
                            "canProceedToDecision": True,
                            "blockingErrorsCount": 0,
                            "warningsCount": 0,
                            "findings": [],
                            "governanceNotice": "CONSEQUENTIAL DECISION SAFEGUARD: Quality assurance audit.",
                        },
                    },
                },
                dependencies=[
                    TaskDependency(task_id="s4-qa", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
        ],
        metadata={
            "user_id": "usr-program-executive",
            "decision_context": "Airborne Maritime Patrol Radar Selection",
            "governance_classification": "DECISION_SUPPORT_ADVISORY",
        },
    )

    # 2. Execute Workflow via Durable Orchestrator
    completed_workflow = await runner.run(workflow)

    # 3. Verify In-Memory Completion
    assert completed_workflow.status == WorkflowExecutionStatus.COMPLETED
    assert len(completed_workflow.tasks) == 5
    for t in completed_workflow.tasks:
        assert t.status == WorkflowTaskStatus.SUCCEEDED, f"Task {t.task_id} failed: {t.error}"

    rec_task = next(t for t in completed_workflow.tasks if t.task_id == "s5-rec")
    assert rec_task.result is not None
    assert rec_task.result.response is not None
    rec_data = rec_task.result.response.data

    assert rec_data["recommendationStatus"] == "verified_recommendation"
    assert rec_data["canProceedToAuthorization"] is True
    assert rec_data["recommendedAlternative"]["id"] == "alt-opt-a"
    assert "CONSEQUENTIAL DECISION SAFEGUARD" in rec_data["governanceNotice"]

    # 4. Verify PostgreSQL Durable Persistence
    async with factory() as session:
        stmt_exec = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == exec_id)
        exec_row = (await session.execute(stmt_exec)).scalars().one()
        assert exec_row.status == "completed"
        assert exec_row.updated_at is not None

        stmt_tasks = select(WorkflowTaskModel).where(WorkflowTaskModel.execution_id == exec_id)
        task_rows = (await session.execute(stmt_tasks)).scalars().all()
        assert len(task_rows) == 5

        task_map = {row.task_id: row for row in task_rows}
        assert task_map["s1-evidence"].status == "succeeded"
        assert task_map["s2-risk"].status == "succeeded"
        assert task_map["s3-tradeoff"].status == "succeeded"
        assert task_map["s4-qa"].status == "succeeded"
        assert task_map["s5-rec"].status == "succeeded"
        assert task_map["s5-rec"].agent_id == "recommendation-synthesis-agent"

        # Verify persisted Recommendation output in PostgreSQL
        persisted_rec_output = task_map["s5-rec"].result_data
        assert persisted_rec_output["recommendationStatus"] == "verified_recommendation"
        assert persisted_rec_output["canProceedToAuthorization"] is True
        assert len(persisted_rec_output["facts"]) >= 1
        assert len(persisted_rec_output["assumptions"]) >= 1
        assert len(persisted_rec_output["uncertainties"]) >= 1

    await engine.dispose()
