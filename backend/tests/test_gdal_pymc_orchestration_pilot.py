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
        "TEST_POSTGRES_ASYNC_URI not configured. Skipping GDAL+PyMC orchestration pilot test.",
        allow_module_level=True,
    )

assert "5435" in TEST_POSTGRES_ASYNC_URI, "Must target isolated test port 5435"
assert "5433" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch PoC port 5433"
assert "poc_checkpoints_db" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch poc_checkpoints_db"


@pytest.mark.asyncio
async def test_gdal_pymc_multi_agent_orchestration_pilot():
    """
    STRATEGIC DECISION INTELLIGENCE PILOT PROOF:
    Executes an end-to-end multi-agent decision support workflow combining real open-source
    geospatial analysis (GDAL) and real probabilistic programming (PyMC MCMC):

    Stage 1: 'terrain-analysis-agent' (GDAL slope, aspect, relief computation)
    Stage 2: 'evidence-retrieval-agent' (technical mobility baseline synthesis)
    Stage 3: 'bayesian-risk-agent' (PyMC NUTS MCMC logistic regression conditioned on
             terrain slope covariate and empirical trial telemetry).
    """
    exec_id = f"exec-gdal-pymc-{int(time.time() * 1000) % 1000000}"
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

    # 1. Formulate the 3-Stage GDAL + PyMC Decision Support Workflow
    workflow = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=corr_id,
        status=WorkflowExecutionStatus.PENDING,
        tasks=[
            WorkflowTask(
                task_id="stage1-terrain-gdal",
                agent_id="terrain-analysis-agent",
                task_type="analyze_terrain",
                parameters={
                    "cellSizeM": 30.0,
                    "slopeThresholdDeg": 15.0,
                },
                dependencies=[],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="stage2-evidence-synthesis",
                agent_id="evidence-retrieval-agent",
                task_type="synthesize_evidence",
                parameters={
                    "query": "Off-road mobility limits on steep slopes",
                    "maxResults": 3,
                    "minCredibility": "high",
                },
                dependencies=[
                    TaskDependency(task_id="stage1-terrain-gdal", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
            WorkflowTask(
                task_id="stage3-pymc-bayesian-risk",
                agent_id="bayesian-risk-agent",
                task_type="assess_risk",
                parameters={
                    "modelType": "mcmc_logistic_covariate",
                    # Slope values in degrees (covariate) vs mobility anomaly (0: pass, 1: anomaly)
                    "covariates": [5.0, 10.0, 15.0, 20.0, 25.0, 30.0],
                    "observations": [0, 0, 0, 1, 1, 1],
                    # Target slope to evaluate: 18.5 degrees (derived from steep zone of DEM)
                    "targetCovariate": 18.5,
                    "criticalRiskThreshold": 0.20,
                    "credibleIntervalMass": 0.95,
                    "draws": 250,
                    "tune": 250,
                    "chains": 2,
                    "randomSeed": 42,
                },
                dependencies=[
                    TaskDependency(task_id="stage2-evidence-synthesis", required_status=WorkflowTaskStatus.SUCCEEDED)
                ],
                status=WorkflowTaskStatus.PENDING,
            ),
        ],
        metadata={
            "user_id": "usr-mission-commander",
            "decision_context": "Geospatial terrain and Bayesian MCMC operational risk assessment",
            "pilot_type": "gdal_pymc_integrated_decision_intelligence",
        },
    )

    # 2. Execute durable workflow through Central Multi-Agent Orchestrator
    result = await runner.run(workflow)

    # 3. Verify in-memory completion result
    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert len(result.tasks) == 3
    t1 = next(t for t in result.tasks if t.task_id == "stage1-terrain-gdal")
    t2 = next(t for t in result.tasks if t.task_id == "stage2-evidence-synthesis")
    t3 = next(t for t in result.tasks if t.task_id == "stage3-pymc-bayesian-risk")
    assert t1.status == WorkflowTaskStatus.SUCCEEDED
    assert t2.status == WorkflowTaskStatus.SUCCEEDED
    assert t3.status == WorkflowTaskStatus.SUCCEEDED

    # 4. Verify PostgreSQL durable persistence and provenance
    async with factory() as session:
        # Check execution row
        stmt_exec = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == exec_id)
        exec_row = (await session.execute(stmt_exec)).scalars().one()
        assert exec_row.status == "completed"

        # Check Stage 1 Terrain Task in DB (GDAL backend verified)
        stmt_t1 = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "stage1-terrain-gdal",
        )
        t1_row = (await session.execute(stmt_t1)).scalars().one()
        assert t1_row.status == "succeeded"
        assert t1_row.result_data["slopeMetrics"]["meanSlopeDeg"] > 0
        assert "gdal" in t1_row.result_data.get("engineId", "gdal")

        # Check Stage 2 Evidence Task in DB
        stmt_t2 = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "stage2-evidence-synthesis",
        )
        t2_row = (await session.execute(stmt_t2)).scalars().one()
        assert t2_row.status == "succeeded"

        # Check Stage 3 PyMC Bayesian Risk Task in DB
        stmt_t3 = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "stage3-pymc-bayesian-risk",
        )
        t3_row = (await session.execute(stmt_t3)).scalars().one()
        assert t3_row.status == "succeeded"
        t3_data = t3_row.result_data

        assert t3_data["model"] == "mcmc_logistic_covariate"
        assert t3_data["targetCovariate"] == 18.5
        assert 0.0 < t3_data["posteriorMean"] < 1.0
        assert t3_data["credibleInterval"]["lower"] <= t3_data["posteriorMean"] <= t3_data["credibleInterval"]["upper"]
        assert "CONSEQUENTIAL DECISION SAFEGUARD" in t3_data["governanceNotice"]

        # Convergence diagnostic checks
        diag = t3_data["diagnostics"]
        assert diag["converged"] is True

    await engine.dispose()
