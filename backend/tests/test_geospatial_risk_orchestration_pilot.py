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
        "TEST_POSTGRES_ASYNC_URI not configured. Skipping geospatial risk orchestration pilot test.",
        allow_module_level=True,
    )

assert "5435" in TEST_POSTGRES_ASYNC_URI, "Must target isolated test port 5435"
assert "5433" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch PoC port 5433"
assert "poc_checkpoints_db" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch poc_checkpoints_db"


@pytest.mark.asyncio
async def test_geospatial_terrain_and_risk_orchestration_pilot():
    """
    STRATEGIC DECISION INTELLIGENCE PILOT PROOF:
    Executes a multi-agent decision support workflow coordinating geospatial terrain
    analysis, technical evidence synthesis, and Bayesian uncertainty quantification:

    Stage 1: 'terrain-analysis-agent' (elevation profile, Horn's slope, land-cover statistics)
    Stage 2: 'evidence-retrieval-agent' (technical mobility baseline synthesis)
    Stage 3: 'bayesian-risk-agent' (Bayesian uncertainty & risk exceedance probability)
             conditioned on terrain and empirical trials.
    """
    exec_id = f"exec-geo-pilot-{int(time.time() * 1000) % 1000000}"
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

    # 1. Formulate the 3-Stage Strategic Decision Workflow
    workflow = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=corr_id,
        status=WorkflowExecutionStatus.PENDING,
        tasks=[
            WorkflowTask(
                task_id="stage1-terrain-analysis",
                agent_id="terrain-analysis-agent",
                task_type="analyze_terrain",
                parameters={
                    "cellSizeM": 30.0,
                    "slopeThresholdDeg": 15.0,
                    "boundingBox": {
                        "west": 14.250,
                        "south": 49.850,
                        "east": 14.350,
                        "north": 49.950,
                    },
                },
                dependencies=[],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="stage2-evidence-synthesis",
                agent_id="evidence-retrieval-agent",
                task_type="synthesize_evidence",
                parameters={
                    "query": "Off-road mobility and sensor stability envelopes on rolling terrain",
                    "maxResults": 3,
                    "minCredibility": "high",
                },
                dependencies=[
                    TaskDependency(task_id="stage1-terrain-analysis", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="stage3-bayesian-risk",
                agent_id="bayesian-risk-agent",
                task_type="assess_risk",
                parameters={
                    "priorAlpha": 2.0,
                    "priorBeta": 20.0,  # Prior baseline: ~9.1% expected mobility failure rate
                    "trials": 50,
                    "failures": 6,      # Empirical field trials under the terrain profile
                    "criticalRiskThreshold": 0.15,  # Maximum tolerable risk threshold: 15%
                    "credibleIntervalMass": 0.95,
                },
                dependencies=[
                    TaskDependency(task_id="stage2-evidence-synthesis", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
        ],
        metadata={
            "user_id": "usr-strategic-decision-maker",
            "decision_context": "Strategic logistics and sensor site feasibility evaluation",
            "pilot_type": "terrain_and_risk_decision_intelligence",
        },
    )

    # 2. Execute durable workflow through Central Multi-Agent Orchestrator
    result = await runner.run(workflow)

    # 3. Verify in-memory completion result
    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert len(result.tasks) == 3
    t1 = next(t for t in result.tasks if t.task_id == "stage1-terrain-analysis")
    t2 = next(t for t in result.tasks if t.task_id == "stage2-evidence-synthesis")
    t3 = next(t for t in result.tasks if t.task_id == "stage3-bayesian-risk")
    assert t1.status == WorkflowTaskStatus.SUCCEEDED
    assert t2.status == WorkflowTaskStatus.SUCCEEDED
    assert t3.status == WorkflowTaskStatus.SUCCEEDED

    # 4. Verify PostgreSQL durable persistence
    async with factory() as session:
        # Check execution row
        stmt_exec = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == exec_id)
        exec_row = (await session.execute(stmt_exec)).scalars().one()
        assert exec_row.status == "completed"
        assert exec_row.updated_at is not None

        # Check Stage 1 Terrain Task in DB
        stmt_t1 = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "stage1-terrain-analysis",
        )
        t1_row = (await session.execute(stmt_t1)).scalars().one()
        assert t1_row.status == "succeeded"
        t1_data = t1_row.result_data
        assert t1_data["elevationMetrics"]["verticalReliefM"] == 90.0
        assert t1_data["slopeMetrics"]["algorithm"] == "Horn's 3x3 finite-difference gradient"
        assert t1_data["landCoverMetrics"]["shannonDiversityIndex"] > 0.5
        assert "CONSEQUENTIAL DECISION SAFEGUARD" in t1_data["governanceNotice"]

        # Check Stage 2 Evidence Task in DB
        stmt_t2 = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "stage2-evidence-synthesis",
        )
        t2_row = (await session.execute(stmt_t2)).scalars().one()
        assert t2_row.status == "succeeded"
        assert t2_row.result_data["findingsCount"] > 0

        # Check Stage 3 Bayesian Risk Task in DB
        stmt_t3 = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "stage3-bayesian-risk",
        )
        t3_row = (await session.execute(stmt_t3)).scalars().one()
        assert t3_row.status == "succeeded"
        t3_data = t3_row.result_data
        assert t3_data["model"] == "conjugate-beta-binomial-v1"
        assert t3_data["posteriorDistribution"]["alpha"] == 8.0  # 2 + 6
        assert t3_data["posteriorDistribution"]["beta"] == 64.0  # 20 + (50 - 6)
        
        # Exact posterior mean: 8 / 72 = ~0.1111
        assert abs(t3_data["posteriorMean"] - (8.0 / 72.0)) < 0.001
        
        # 95% Credible Interval and risk exceedance
        ci = t3_data["credibleInterval"]
        assert ci["lower"] < t3_data["posteriorMean"] < ci["upper"]
        assert 0.0 <= t3_data["riskExceedance"]["exceedanceProbability"] <= 1.0

    await engine.dispose()
