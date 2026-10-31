import asyncio
import os
import subprocess
import sys
import time
import pytest
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.models.orchestration import WorkflowExecutionModel, WorkflowTaskModel
from app.orchestration.contract import (
    WorkflowExecution,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.repository import WorkflowExecutionRepository


# =====================================================================
# MANDATORY SAFETY FENCE & ISOLATED POSTGRES ENVIRONMENT CHECK
# =====================================================================

TEST_POSTGRES_ASYNC_URI = os.getenv("TEST_POSTGRES_ASYNC_URI")

if not TEST_POSTGRES_ASYNC_URI:
    pytest.skip(
        "TEST_POSTGRES_ASYNC_URI not configured. Skipping OS worker process test.",
        allow_module_level=True,
    )

# Strict isolation checks
assert "5435" in TEST_POSTGRES_ASYNC_URI, "Must target isolated test port 5435"
assert "5433" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch PoC port 5433"
assert "poc_checkpoints_db" not in TEST_POSTGRES_ASYNC_URI, "Forbidden: Must not touch poc_checkpoints_db"


# =====================================================================
# TEST: Real Operating-System Process Test of python -m app.orchestration.worker
# =====================================================================

@pytest.mark.asyncio
async def test_real_os_worker_process_execution():
    """
    REQUIREMENT 9 PROOF:
    Performs a real operating-system process test of:
        python -m app.orchestration.worker
    against the isolated PostgreSQL test container on port 5435.
    Verifies that:
    1. A pending workflow committed to isolated PostgreSQL is claimed by an external OS process.
    2. The OS process executes the workflow tasks with registered agents.
    3. The workflow and task results are durably persisted to PostgreSQL.
    4. The OS process completes and exits cleanly without touching the PoC DB.
    """
    repo = WorkflowExecutionRepository()
    exec_id = f"os-proc-{int(time.time() * 1000) % 1000000}"

    engine = create_async_engine(TEST_POSTGRES_ASYNC_URI, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    # 1. Commit a real pending workflow into isolated PostgreSQL
    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.PENDING,
        tasks=[
            WorkflowTask(
                task_id="os-evidence-task",
                agent_id="evidence-retrieval-agent",
                task_type="synthesize_evidence",
                parameters={
                    "query": "Autonomous defense system sensor fusion capabilities and telemetry",
                    "sources": ["source-alpha", "source-beta"],
                    "max_results": 5,
                },
                status=WorkflowTaskStatus.PENDING,
            ),
        ],
        metadata={
            "user_id": "usr-test-os-proc",
            "triggered_by_user_id": "usr-test-os-proc",
            "test_run": "os_process_worker_proof",
        },
    )

    async with factory() as pg_session:
        await repo.create_execution(execution, pg_session)
        await pg_session.commit()

        # Verify initial status is PENDING
        stmt_initial = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == exec_id)
        initial_row = (await pg_session.execute(stmt_initial)).scalars().one()
        assert initial_row.status == "pending"

    # 2. Launch real OS process: python -m app.orchestration.worker
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    worker_env = os.environ.copy()
    worker_env["POSTGRES_ASYNC_URI"] = TEST_POSTGRES_ASYNC_URI
    worker_env["WORKER_MAX_POLLS"] = "8"  # Poll up to 8 times then exit
    worker_env["PYTHONPATH"] = backend_dir

    cmd = [sys.executable, "-m", "app.orchestration.worker"]

    proc = subprocess.Popen(
        cmd,
        cwd=backend_dir,
        env=worker_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    # 3. Wait for the OS process to execute and finish
    try:
        stdout, stderr = proc.communicate(timeout=25)
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout, stderr = proc.communicate()
        pytest.fail(f"OS worker process timed out after 25s.\nStdout: {stdout}\nStderr: {stderr}")

    assert proc.returncode == 0, f"OS worker process exited with code {proc.returncode}.\nStdout: {stdout}\nStderr: {stderr}"
    assert "Starting Central Orchestrator background worker process" in stdout or "Starting Central Orchestrator" in stderr

    # 4. Verify durable persistence in PostgreSQL on port 5435
    async with factory() as session:
        stmt_final = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == exec_id)
        final_row = (await session.execute(stmt_final)).scalars().one()

        assert final_row.status == "completed", f"Expected execution status 'completed', got '{final_row.status}'"
        assert final_row.metadata_ is not None
        assert "claimed_by" in final_row.metadata_

        stmt_task = select(WorkflowTaskModel).where(
            WorkflowTaskModel.execution_id == exec_id,
            WorkflowTaskModel.task_id == "os-evidence-task",
        )
        task_row = (await session.execute(stmt_task)).scalars().one()

        assert task_row.status == "succeeded", f"Expected task status 'succeeded', got '{task_row.status}'"
        assert task_row.result_status == "succeeded"
        assert "summary" in task_row.result_data or "findingsCount" in task_row.result_data
        assert task_row.completed_at is not None

    await engine.dispose()
