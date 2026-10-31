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
        "TEST_POSTGRES_ASYNC_URI not configured. Skipping analytical orchestration pilot test.",
        allow_module_level=True,
    )

assert "5435" in TEST_POSTGRES_ASYNC_URI, "Must target isolated test port 5435"
assert "5433" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch PoC port 5433"
assert "poc_checkpoints_db" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch poc_checkpoints_db"


@pytest.mark.asyncio
async def test_analytical_decision_support_orchestration_pilot():
    """
    ANALYTICAL INTEGRATION PILOT PROOF:
    Executes a real, two-stage analytical decision-support workflow through the
    Central Multi-Agent Orchestrator and verifies durable persistence in PostgreSQL:

    Stage 1: 'evidence-retrieval-agent' (evidence synthesis from technical data)
    Stage 2: 'bayesian-risk-agent' (Bayesian uncertainty quantification, credible intervals,
             and risk exceedance probability) conditioned on Stage 1.
    """
    exec_id = f"exec-pilot-{int(time.time() * 1000) % 1000000}"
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

    # 1. Define the 2-Stage Analytical Decision-Support Workflow
    workflow = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=corr_id,
        status=WorkflowExecutionStatus.PENDING,
        tasks=[
            WorkflowTask(
                task_id="stage1-evidence-synthesis",
                agent_id="evidence-retrieval-agent",
                task_type="synthesize_evidence",
                parameters={
                    "query": "Autonomous sensor-fusion hardware operational anomaly rates",
                    "maxResults": 3,
                    "minCredibility": "high",
                },
                dependencies=[],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="stage2-bayesian-uncertainty",
                agent_id="bayesian-risk-agent",
                task_type="assess_risk",
                parameters={
                    "priorAlpha": 2.0,
                    "priorBeta": 25.0,  # Prior baseline: ~7.4% expected failure rate
                    "trials": 60,
                    "failures": 8,
                    "criticalRiskThreshold": 0.12,  # Maximum tolerable risk: 12%
                    "credibleIntervalMass": 0.95,
                },
                dependencies=[
                    TaskDependency(task_id="stage1-evidence-synthesis", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
        ],
        metadata={
            "user_id": "usr-strategic-analyst",
            "decision_context": "Contested autonomous system component deployment",
            "pilot_type": "analytical_decision_support",
        },
    )

    # 2. Execute durable workflow through Central Multi-Agent Orchestrator (handles creation and execution)
    result = await runner.run(workflow)

    # 3. Verify in-memory completion result
    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert len(result.tasks) == 2
    task1 = next(t for t in result.tasks if t.task_id == "stage1-evidence-synthesis")
    task2 = next(t for t in result.tasks if t.task_id == "stage2-bayesian-uncertainty")
    assert task1.status == WorkflowTaskStatus.SUCCEEDED
    assert task2.status == WorkflowTaskStatus.SUCCEEDED

    # 5. Verify PostgreSQL durable persistence
    async with factory() as session:
        # Check execution row
        stmt_exec = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == exec_id)
        exec_row = (await session.execute(stmt_exec)).scalars().one()
        assert exec_row.status == "completed"
        assert exec_row.updated_at is not None

        # Check Stage 1 Task
        stmt_t1 = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "stage1-evidence-synthesis",
        )
        t1_row = (await session.execute(stmt_t1)).scalars().one()
        assert t1_row.status == "succeeded"
        assert t1_row.result_data["findingsCount"] > 0

        # Check Stage 2 Analytical Task
        stmt_t2 = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "stage2-bayesian-uncertainty",
        )
        t2_row = (await session.execute(stmt_t2)).scalars().one()
        assert t2_row.status == "succeeded"
        
        # Verify real mathematical Bayesian computation in PostgreSQL
        res_data = t2_row.result_data
        assert res_data["model"] == "conjugate-beta-binomial-v1"
        assert res_data["posteriorDistribution"]["alpha"] == 10.0  # 2 + 8
        assert res_data["posteriorDistribution"]["beta"] == 77.0   # 25 + (60 - 8)
        
        # Exact posterior mean: 10 / 87 = ~0.1149
        assert abs(res_data["posteriorMean"] - (10.0 / 87.0)) < 0.001
        
        # Credible Interval bounds
        ci = res_data["credibleInterval"]
        assert ci["lower"] < res_data["posteriorMean"] < ci["upper"]
        assert ci["mass"] == 0.95

        # Risk Exceedance
        risk = res_data["riskExceedance"]
        assert risk["criticalThreshold"] == 0.12
        assert 0.0 <= risk["exceedanceProbability"] <= 1.0

        # Prior sensitivity stress tests
        assert len(res_data["sensitivityAnalysis"]) == 4

        # Governance safeguard
        assert "CONSEQUENTIAL DECISION SAFEGUARD" in res_data["governanceNotice"]

    await engine.dispose()
