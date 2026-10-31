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
        "TEST_POSTGRES_ASYNC_URI not configured. Skipping trade-off orchestration pilot test.",
        allow_module_level=True,
    )

assert "5435" in TEST_POSTGRES_ASYNC_URI, "Must target isolated test port 5435"
assert "5433" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch PoC port 5433"
assert "poc_checkpoints_db" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch poc_checkpoints_db"


@pytest.mark.asyncio
async def test_tradeoff_decision_support_orchestration_pilot():
    """
    PHASE 3A MULTI-AGENT ORCHESTRATION PILOT PROOF:
    Executes a real 3-stage decision-support pipeline through the Central Orchestrator
    (ADR-009) and verifies durable persistence in PostgreSQL on port 5435:

    Stage 1: 'evidence-retrieval-agent' (synthesizes sensor payload technical benchmarks)
    Stage 2: 'bayesian-risk-agent' (computes failure probability & credible bounds)
    Stage 3: 'tradeoff-analysis-agent' (evaluates competing strategic alternatives across
             cost and benefit criteria using TOPSIS/WSM and sensitivity bounds).
    """
    exec_id = f"exec-to-{int(time.time() * 1000) % 1000000}"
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

    # 1. Define 3-Stage Strategic Decision Workflow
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
        ],
        metadata={
            "user_id": "usr-tradeoff-analyst",
            "decision_context": "Maritime Surveillance Radar Trade-Off Analysis",
            "governance_classification": "DECISION_SUPPORT_ADVISORY",
        },
    )

    # 2. Execute Workflow via Durable Orchestrator
    completed_workflow = await runner.run(workflow)

    # 3. Verify In-Memory Completion
    assert completed_workflow.status == WorkflowExecutionStatus.COMPLETED
    assert len(completed_workflow.tasks) == 3
    for t in completed_workflow.tasks:
        assert t.status == WorkflowTaskStatus.SUCCEEDED, f"Task {t.task_id} failed: {t.error}"

    tradeoff_task = next(t for t in completed_workflow.tasks if t.task_id == "s3-tradeoff")
    assert tradeoff_task.result is not None
    assert tradeoff_task.result.response is not None
    tradeoff_data = tradeoff_task.result.response.data
    assert tradeoff_data["alternativesEvaluated"] == 3
    assert tradeoff_data["criteriaEvaluated"] == 3
    assert len(tradeoff_data["rankings"]) == 3
    assert "topRecommendedAlternative" in tradeoff_data
    assert "CONSEQUENTIAL DECISION SAFEGUARD" in tradeoff_data["governanceNotice"]

    # 4. Verify PostgreSQL Durable Persistence
    async with factory() as session:
        stmt_exec = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == exec_id)
        exec_row = (await session.execute(stmt_exec)).scalars().one()
        assert exec_row.status == "completed"
        assert exec_row.updated_at is not None

        stmt_tasks = select(WorkflowTaskModel).where(WorkflowTaskModel.execution_id == exec_id)
        task_rows = (await session.execute(stmt_tasks)).scalars().all()
        assert len(task_rows) == 3

        task_map = {row.task_id: row for row in task_rows}
        assert task_map["s1-evidence"].status == "succeeded"
        assert task_map["s2-risk"].status == "succeeded"
        assert task_map["s3-tradeoff"].status == "succeeded"
        assert task_map["s3-tradeoff"].agent_id == "tradeoff-analysis-agent"

        # Verify persisted task outputs
        persisted_tradeoff_output = task_map["s3-tradeoff"].result_data
        assert persisted_tradeoff_output["alternativesEvaluated"] == 3
        assert "rankStability" in persisted_tradeoff_output
        assert persisted_tradeoff_output["rankStability"]["totalPerturbationsEvaluated"] == 6



    await engine.dispose()
