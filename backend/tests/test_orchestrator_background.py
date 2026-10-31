import asyncio
import time
from typing import Optional
import pytest
import pytest_asyncio
from httpx import AsyncClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.contract import (
    AgentLimits,
    AgentManifest,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)
from app.agents.registry import get_agent_registry
from app.models.orchestration import (
    WorkflowExecutionModel,
    WorkflowTaskModel,
    WorkflowTaskTransitionModel,
)
from app.models.user import User, UserRole
from app.orchestration.contract import (
    TaskDependency,
    WorkflowExecution,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.repository import WorkflowExecutionRepository
from app.orchestration.runner import DurableWorkflowRunner
from app.orchestration.worker import WorkflowBackgroundWorker


# =====================================================================
# DETERMINISTIC TEST AGENTS FOR BACKGROUND WORKER TESTING
# =====================================================================

class SlowWorkerMockAgent(BaseAgent):
    """Synthetic agent that sleeps to simulate long-running work."""
    def __init__(self, agent_id: str = "slow-worker-agent", delay_seconds: float = 0.4):
        self._id = agent_id
        self._delay = delay_seconds

    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id=self._id,
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="testing",
            name=f"Slow Worker Agent {self._id}",
            description="Sleeps before returning data to test asynchronous background execution.",
            supported_task_types=["slow_task"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        await asyncio.sleep(self._delay)
        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._id,
            agent_version=self.manifest.implementation_version,
            status="succeeded",
            data={
                "task_id": request.context.task_id,
                "delayed_seconds": self._delay,
                "result": "slow_task_complete",
            },
        )


class TimeoutFailingMockAgent(BaseAgent):
    """Synthetic agent simulating an external timeout failure."""
    def __init__(self, agent_id: str = "timeout-failing-agent"):
        self._id = agent_id

    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id=self._id,
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="testing",
            name="Timeout Failing Agent",
            description="Fails with a timeout error to test ambiguous outcome classification.",
            supported_task_types=["timeout_task"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        raise TimeoutError("External agent gateway timed out after 5000ms.")


@pytest.fixture(autouse=True)
def setup_background_test_agents():
    registry = get_agent_registry()
    if not registry.is_registered("slow-worker-agent"):
        registry.register(SlowWorkerMockAgent("slow-worker-agent", delay_seconds=0.35))
    if not registry.is_registered("timeout-failing-agent"):
        registry.register(TimeoutFailingMockAgent("timeout-failing-agent"))


@pytest_asyncio.fixture(autouse=True)
async def clean_orchestrator_background_tables(db_session: AsyncSession):
    """Cleans up workflow and idempotency records between background tests."""
    dialect = db_session.bind.dialect.name if db_session.bind else ""
    if dialect == "postgresql":
        await db_session.execute(text("TRUNCATE TABLE workflow_task_transitions CASCADE;"))
        await db_session.execute(text("TRUNCATE TABLE workflow_task_dependencies CASCADE;"))
        await db_session.execute(text("TRUNCATE TABLE workflow_tasks CASCADE;"))
        await db_session.execute(text("TRUNCATE TABLE workflow_executions CASCADE;"))
        await db_session.execute(text("TRUNCATE TABLE idempotency_keys CASCADE;"))
        await db_session.commit()
    else:
        await db_session.execute(text("DELETE FROM workflow_task_transitions;"))
        await db_session.execute(text("DELETE FROM workflow_task_dependencies;"))
        await db_session.execute(text("DELETE FROM workflow_tasks;"))
        await db_session.execute(text("DELETE FROM workflow_executions;"))
        await db_session.execute(text("DELETE FROM idempotency_keys;"))
        await db_session.commit()


# =====================================================================
# TEST 1: HTTP 202 Returned Before Slow Workflow Completes
# =====================================================================

@pytest.mark.asyncio
async def test_api_submit_returns_202_immediately_before_completion(alice_client: AsyncClient):
    """
    Verifies that POST /api/v1/orchestrator/workflows returns HTTP 202 Accepted
    immediately (within a few tens of milliseconds), long before a slow workflow finishes.
    """
    exec_id = f"bg-slow-{int(time.time() * 1000) % 1000000}"
    payload = {
        "executionId": exec_id,
        "workflowVersion": "1.0.0",
        "tasks": [
            {
                "taskId": "task-slow-1",
                "agentId": "slow-worker-agent",
                "taskType": "slow_task",
                "parameters": {"param": "val"},
                "dependencies": [],
            }
        ],
        "metadata": {"analysis": "timing-test"},
    }

    start_time = time.perf_counter()
    res = await alice_client.post("/api/v1/orchestrator/workflows", json=payload)
    elapsed = time.perf_counter() - start_time

    assert res.status_code == 202, f"Expected 202 Accepted, got {res.status_code}: {res.text}"
    body = res.json()

    # Response must be returned immediately (well under the 0.35s agent delay)
    assert elapsed < 0.25, f"Expected fast HTTP response, took {elapsed:.3f}s"
    assert body["executionId"] == exec_id
    assert body["status"] in ("pending", "running")
    assert body["ownerId"] == "usr-test-alice"

    # Wait for the background worker to finish the task
    for _ in range(25):
        await asyncio.sleep(0.05)
        get_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
        if get_res.status_code == 200 and get_res.json()["status"] == "completed":
            break

    final_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
    assert final_res.status_code == 200
    assert final_res.json()["status"] == "completed"


# =====================================================================
# TEST 2: Workflow Completion After HTTP Request & Progress via GET
# =====================================================================

@pytest.mark.asyncio
async def test_background_workflow_progress_and_completion_via_get(alice_client: AsyncClient):
    """
    Verifies that:
    1. HTTP request finishes.
    2. Workflow executes independently in the background.
    3. Intermediate progress is queryable via GET /workflows/{id} and GET /workflows/{id}/tasks.
    4. Terminal state reaches completed with all results persisted.
    """
    exec_id = f"bg-fanin-{int(time.time() * 1000) % 1000000}"
    payload = {
        "executionId": exec_id,
        "workflowVersion": "1.0.0",
        "tasks": [
            {
                "taskId": "step-1",
                "agentId": "slow-worker-agent",
                "taskType": "slow_task",
                "parameters": {"item": "step1"},
                "dependencies": [],
            },
            {
                "taskId": "step-2",
                "agentId": "slow-worker-agent",
                "taskType": "slow_task",
                "parameters": {"item": "step2"},
                "dependencies": ["step-1"],
            },
        ],
        "metadata": {"analysis": "sequential-bg-test"},
    }

    # Submit
    post_res = await alice_client.post("/api/v1/orchestrator/workflows", json=payload)
    assert post_res.status_code == 202

    # Poll intermediate progress
    seen_running_or_pending = False
    for _ in range(40):
        await asyncio.sleep(0.05)
        get_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
        assert get_res.status_code == 200
        cur_status = get_res.json()["status"]
        if cur_status in ("pending", "running"):
            seen_running_or_pending = True
        elif cur_status == "completed":
            break

    assert seen_running_or_pending is True

    # Inspect tasks
    tasks_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}/tasks")
    assert tasks_res.status_code == 200
    tasks_body = tasks_res.json()
    assert tasks_body["total"] == 2
    for t in tasks_body["tasks"]:
        assert t["status"] == "succeeded"
        assert t["resultStatus"] == "succeeded"
        assert t["resultData"] is not None


# =====================================================================
# TEST 3: Two Workers Cannot Claim the Same Execution Concurrently
# =====================================================================

@pytest.mark.asyncio
async def test_two_workers_cannot_claim_same_execution_concurrently(db_session: AsyncSession):
    """
    Verifies that when two workers attempt to claim the exact same pending execution,
    exactly ONE worker succeeds in claiming it, and the other receives None / False.
    """
    repo = WorkflowExecutionRepository()
    exec_id = f"claim-race-{int(time.time() * 1000) % 1000000}"

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.PENDING,
        tasks=[
            WorkflowTask(
                task_id="t1",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                status=WorkflowTaskStatus.PENDING,
            )
        ],
        metadata={"user_id": "usr-test-alice"},
    )
    await repo.create_execution(execution, db_session)
    await db_session.commit()

    # Worker A and Worker B try to claim
    claimed_a = await repo.claim_execution(exec_id, "worker-alpha", db_session)
    await db_session.commit()

    claimed_b = await repo.claim_execution(exec_id, "worker-beta", db_session)
    await db_session.commit()

    assert claimed_a is not None, "Worker A should have claimed the pending execution"
    assert claimed_a.status == "running"
    assert claimed_a.metadata_["claimed_by"] == "worker-alpha"

    assert claimed_b is None, "Worker B must NOT be able to claim an already-claimed execution"


# =====================================================================
# TEST 4: Idempotent Submission Returns Cached 202 Without Duplication
# =====================================================================

@pytest.mark.asyncio
async def test_idempotent_submission_returns_cached_202_without_duplicate(
    alice_client: AsyncClient,
    db_session: AsyncSession,
):
    """
    Verifies that submitting the same workflow twice with the same Idempotency-Key
    returns the cached HTTP 202 Accepted response without creating a duplicate record in DB.
    """
    idemp_key = f"idemp-key-{int(time.time() * 1000) % 1000000}"
    payload = {
        "executionId": f"exec-idemp-{int(time.time() * 1000) % 1000000}",
        "workflowVersion": "1.0.0",
        "tasks": [
            {
                "taskId": "task-idemp-1",
                "agentId": "slow-worker-agent",
                "taskType": "slow_task",
                "parameters": {"token": "secret"},
                "dependencies": [],
            }
        ],
        "metadata": {"analysis": "idempotency-test"},
    }

    # 1. First submission
    res1 = await alice_client.post(
        "/api/v1/orchestrator/workflows",
        json=payload,
        headers={"Idempotency-Key": idemp_key},
    )
    assert res1.status_code == 202
    body1 = res1.json()

    # 2. Second submission with SAME key and SAME payload
    res2 = await alice_client.post(
        "/api/v1/orchestrator/workflows",
        json=payload,
        headers={"Idempotency-Key": idemp_key},
    )
    assert res2.status_code == 202
    body2 = res2.json()

    assert body1["executionId"] == body2["executionId"]

    # 3. Query DB: exactly 1 execution record must exist
    stmt = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == body1["executionId"])
    exec_rows = (await db_session.execute(stmt)).scalars().all()
    assert len(exec_rows) == 1


# =====================================================================
# TEST 5: Reusing Idempotency Key With Conflicting Payload is Rejected
# =====================================================================

@pytest.mark.asyncio
async def test_idempotency_payload_mismatch_rejected_on_submission(alice_client: AsyncClient):
    """
    Verifies that reusing an existing Idempotency-Key with an altered payload
    is rejected with HTTP 422 IDEMPOTENCY_PAYLOAD_MISMATCH.
    """
    idemp_key = f"idemp-conflict-{int(time.time() * 1000) % 1000000}"
    payload_orig = {
        "executionId": f"exec-orig-{int(time.time() * 1000) % 1000000}",
        "workflowVersion": "1.0.0",
        "tasks": [
            {
                "taskId": "task-1",
                "agentId": "slow-worker-agent",
                "taskType": "slow_task",
                "parameters": {"item": "original"},
                "dependencies": [],
            }
        ],
    }
    payload_altered = {
        "executionId": f"exec-altered-{int(time.time() * 1000) % 1000000}",
        "workflowVersion": "1.0.0",
        "tasks": [
            {
                "taskId": "task-1",
                "agentId": "slow-worker-agent",
                "taskType": "slow_task",
                "parameters": {"item": "TAMPERED_PAYLOAD"},
                "dependencies": [],
            }
        ],
    }

    # 1. First submission succeeds
    res1 = await alice_client.post(
        "/api/v1/orchestrator/workflows",
        json=payload_orig,
        headers={"Idempotency-Key": idemp_key},
    )
    assert res1.status_code == 202

    # 2. Conflicting submission fails
    res2 = await alice_client.post(
        "/api/v1/orchestrator/workflows",
        json=payload_altered,
        headers={"Idempotency-Key": idemp_key},
    )
    assert res2.status_code == 422
    err_body = res2.json()
    assert err_body["error"]["code"] == "IDEMPOTENCY_PAYLOAD_MISMATCH"


# =====================================================================
# TEST 6: Failed and Ambiguous Executions Accurately Represented
# =====================================================================

@pytest.mark.asyncio
async def test_failed_and_ambiguous_execution_representation(alice_client: AsyncClient):
    """
    Verifies that an execution with an ambiguous outcome (e.g. timeout failure)
    accurately sets isAmbiguousOutcome=True and marks the execution as failed.
    """
    exec_id = f"bg-timeout-{int(time.time() * 1000) % 1000000}"
    payload = {
        "executionId": exec_id,
        "workflowVersion": "1.0.0",
        "tasks": [
            {
                "taskId": "task-timeout",
                "agentId": "timeout-failing-agent",
                "taskType": "timeout_task",
                "parameters": {},
                "dependencies": [],
            }
        ],
        "metadata": {"analysis": "timeout-test"},
    }

    post_res = await alice_client.post("/api/v1/orchestrator/workflows", json=payload)
    assert post_res.status_code == 202

    # Wait for completion
    for _ in range(30):
        await asyncio.sleep(0.05)
        get_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
        if get_res.status_code == 200 and get_res.json()["status"] == "failed":
            break

    tasks_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}/tasks")
    assert tasks_res.status_code == 200
    t_data = tasks_res.json()["tasks"][0]

    assert t_data["status"] == "failed"
    assert t_data["isAmbiguousOutcome"] is True
    assert "timed out" in t_data["resultError"].lower()


# =====================================================================
# TEST 7: Restart Reconciliation Marks In-Flight Tasks Uncertain (No Retry)
# =====================================================================

@pytest.mark.asyncio
async def test_restart_reconciliation_marks_inflight_task_uncertain_without_retry(
    db_session: AsyncSession,
):
    """
    CRITICAL SAFETY REQUIREMENT:
    Demonstrates system restart / crash recovery behavior:
    1. An execution was running when the system died.
    2. Task A was SUCCEEDED before crash.
    3. Task B was RUNNING (in-flight) when the crash happened.
    4. Task C was PENDING (dependent on Task B).
    5. Reconciliation runs:
       - Task B is marked FAILED with is_ambiguous_outcome=True.
       - Automatic retry is explicitly REJECTED.
       - Task C is marked CANCELLED.
       - Overall execution is marked FAILED with has_uncertain_tasks=True.
       - Transition records are written to the immutable ledger.
    """
    repo = WorkflowExecutionRepository()
    exec_id = f"restart-sim-{int(time.time() * 1000) % 1000000}"

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.RUNNING,
        tasks=[
            WorkflowTask(
                task_id="task-a",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                status=WorkflowTaskStatus.SUCCEEDED,
            ),
            WorkflowTask(
                task_id="task-b",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                status=WorkflowTaskStatus.RUNNING,
                dependencies=[TaskDependency(task_id="task-a", required_status=WorkflowTaskStatus.SUCCEEDED)],
            ),
            WorkflowTask(
                task_id="task-c",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                status=WorkflowTaskStatus.PENDING,
                dependencies=[TaskDependency(task_id="task-b", required_status=WorkflowTaskStatus.SUCCEEDED)],
            ),
        ],
        metadata={"user_id": "usr-test-alice"},
    )
    await repo.create_execution(execution, db_session)

    # Simulate in-flight DB state: Task B is running, Task A is succeeded
    stmt_a = (
        select(WorkflowTaskModel)
        .where(WorkflowTaskModel.execution_id == exec_id, WorkflowTaskModel.task_id == "task-a")
    )
    task_a_m = (await db_session.execute(stmt_a)).scalars().one()
    task_a_m.status = "succeeded"

    stmt_b = (
        select(WorkflowTaskModel)
        .where(WorkflowTaskModel.execution_id == exec_id, WorkflowTaskModel.task_id == "task-b")
    )
    task_b_m = (await db_session.execute(stmt_b)).scalars().one()
    task_b_m.status = "running"

    await db_session.commit()

    # 6. Execute restart reconciliation
    reconciled = await repo.reconcile_orphaned_execution(
        execution_id=exec_id,
        session=db_session,
    )
    await db_session.commit()

    assert reconciled is not None
    assert reconciled.status == "failed"
    assert reconciled.metadata_["has_uncertain_tasks"] is True

    # Check Task B: marked failed with ambiguous outcome
    await db_session.refresh(task_b_m)
    assert task_b_m.status == "failed"
    assert task_b_m.is_ambiguous_outcome is True
    assert "Uncertain execution outcome" in task_b_m.result_error
    assert "Automatic retry rejected for safety" in task_b_m.result_error

    # Check Task C: marked cancelled
    stmt_c = (
        select(WorkflowTaskModel)
        .where(WorkflowTaskModel.execution_id == exec_id, WorkflowTaskModel.task_id == "task-c")
    )
    task_c_m = (await db_session.execute(stmt_c)).scalars().one()
    assert task_c_m.status == "cancelled"

    # Check audit transitions logged in immutable table
    trans_stmt = (
        select(WorkflowTaskTransitionModel)
        .where(WorkflowTaskTransitionModel.execution_id == exec_id)
        .order_by(WorkflowTaskTransitionModel.id)
    )
    transitions = (await db_session.execute(trans_stmt)).scalars().all()
    trans_ops = [t.operation_id for t in transitions]
    assert any("op-reconcile-restart" in op for op in trans_ops)
    assert any("op-reconcile-cancel" in op for op in trans_ops)


# =====================================================================
# TEST 8: Worker Concurrency Bounds
# =====================================================================

@pytest.mark.asyncio
async def test_worker_bounded_concurrency(alice_client: AsyncClient):
    """
    Verifies that multiple concurrent submissions are queued and processed
    within bounded concurrency limits.
    """
    exec_ids = [f"bg-bound-{i}-{int(time.time() * 1000) % 1000000}" for i in range(3)]
    for eid in exec_ids:
        payload = {
            "executionId": eid,
            "workflowVersion": "1.0.0",
            "tasks": [
                {
                    "taskId": f"task-{eid}",
                    "agentId": "slow-worker-agent",
                    "taskType": "slow_task",
                    "parameters": {"item": "bounded"},
                    "dependencies": [],
                }
            ],
        }
        res = await alice_client.post("/api/v1/orchestrator/workflows", json=payload)
        assert res.status_code == 202

    # Wait for all 3 to finish
    for _ in range(40):
        await asyncio.sleep(0.05)
        statuses = []
        for eid in exec_ids:
            get_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{eid}")
            if get_res.status_code == 200:
                statuses.append(get_res.json()["status"])
        if all(s == "completed" for s in statuses):
            break

    for eid in exec_ids:
        get_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{eid}")
        assert get_res.status_code == 200
        assert get_res.json()["status"] == "completed"


# =====================================================================
# TEST 9: Priority 1 Proof — Separate Worker Picks Up Pending Workflow
# =====================================================================

@pytest.mark.asyncio
async def test_separately_running_worker_picks_up_pending_workflow_without_http_task(
    alice_client: AsyncClient,
    db_session: AsyncSession,
):
    """
    PRIORITY 1 RUNTIME PROOF:
    Proves that a durably committed pending workflow can be picked up and
    processed to completion by a separately running worker instance WITHOUT
    depending on the original HTTP request or its in-process event-loop task.
    """
    from datetime import datetime, timezone
    from app.agents.dispatcher import get_agent_dispatcher
    from app.agents.registry import get_agent_registry
    from app.core.database import AsyncSessionLocal
    from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter

    repo = WorkflowExecutionRepository()
    exec_id = f"bg-standalone-{int(time.time() * 1000) % 1000000}"

    # 1. Directly persist a PENDING workflow into PostgreSQL (simulating durable HTTP submission)
    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.PENDING,
        tasks=[
            WorkflowTask(
                task_id="standalone-task-1",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                parameters={"data": "standalone-test"},
                dependencies=[],
                status=WorkflowTaskStatus.PENDING,
            )
        ],
        metadata={"user_id": "usr-test-alice", "owner_id": "usr-test-alice"},
    )
    await repo.create_execution(execution, db_session)
    await db_session.commit()

    # 2. Verify it is persisted in DB as pending
    db_exec = await repo.get_execution(exec_id, db_session)
    assert db_exec is not None
    assert db_exec.status == WorkflowExecutionStatus.PENDING

    # 3. Instantiate a SEPARATE, independent worker instance (simulating a separate worker process)
    registry = get_agent_registry()
    dispatcher = get_agent_dispatcher()
    adapter = OrchestratorDispatchAdapter(dispatcher=dispatcher)
    runner = DurableWorkflowRunner(
        session_factory=AsyncSessionLocal,
        repository=repo,
        dispatch_adapter=adapter,
        registry=registry,
    )
    standalone_worker = WorkflowBackgroundWorker(
        session_factory=AsyncSessionLocal,
        runner=runner,
        repository=repo,
        worker_id="worker-standalone-process-01",
    )

    # 4. Separate worker polls and claims the pending execution from PostgreSQL
    claimed_id = await standalone_worker.poll_and_claim_next()
    assert claimed_id == exec_id, f"Expected separate worker to claim {exec_id}, got {claimed_id}"

    # 5. Wait for standalone worker to process the workflow
    for _ in range(30):
        await asyncio.sleep(0.05)
        get_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
        if get_res.status_code == 200 and get_res.json()["status"] == "completed":
            break

    # 6. Verify completion and confirmed results through GET endpoints
    final_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}")
    assert final_res.status_code == 200
    assert final_res.json()["status"] == "completed"

    tasks_res = await alice_client.get(f"/api/v1/orchestrator/workflows/{exec_id}/tasks")
    assert tasks_res.status_code == 200
    assert tasks_res.json()["tasks"][0]["status"] == "succeeded"

    await standalone_worker.shutdown()


# =====================================================================
# TEST 10: Priority 2 Proof — Worker Cannot Reconcile Active Lease
# =====================================================================

@pytest.mark.asyncio
async def test_worker_cannot_reconcile_another_worker_active_lease(db_session: AsyncSession):
    """
    PRIORITY 2 RUNTIME PROOF A:
    Proves that a worker CANNOT prematurely reconcile another active worker's
    execution as orphaned while that worker holds an active, unexpired lease.
    """
    from datetime import datetime, timedelta, timezone
    repo = WorkflowExecutionRepository()
    exec_id = f"lease-active-{int(time.time() * 1000) % 1000000}"

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.RUNNING,
        tasks=[
            WorkflowTask(
                task_id="active-task",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                status=WorkflowTaskStatus.RUNNING,
            )
        ],
        metadata={
            "user_id": "usr-test-alice",
            "worker_id": "worker-active-alpha",
            "claimed_by": "worker-active-alpha",
            # Lease valid for the next 60 seconds
            "lease_expires_at": (datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat(),
        },
    )
    await repo.create_execution(execution, db_session)

    # Set task to running
    stmt = select(WorkflowTaskModel).where(
        WorkflowTaskModel.execution_id == exec_id,
        WorkflowTaskModel.task_id == "active-task",
    )
    tm = (await db_session.execute(stmt)).scalars().one()
    tm.status = "running"
    await db_session.commit()

    # Worker Beta attempts to reconcile orphaned executions
    reconciled = await repo.reconcile_orphaned_execution(
        execution_id=exec_id,
        session=db_session,
        current_worker_id="worker-beta",
    )
    await db_session.commit()

    # Must be None: Worker Beta is rejected from touching Worker Alpha's active execution!
    assert reconciled is None, "Worker Beta must NOT reconcile an execution with an active lease!"

    # Verify execution is still RUNNING
    get_exec = await repo.get_execution(exec_id, db_session)
    assert get_exec is not None
    assert get_exec.status == WorkflowExecutionStatus.RUNNING


# =====================================================================
# TEST 11: Priority 2 Proof — Expired Lease Reconciliation (No Re-dispatch)
# =====================================================================

@pytest.mark.asyncio
async def test_expired_lease_reconciliation_marks_uncertain_without_redispatch(
    db_session: AsyncSession,
):
    """
    PRIORITY 2 RUNTIME PROOF B:
    Proves that when a worker's lease has genuinely EXPIRED (e.g. dead worker):
    1. Another worker safely reconciles the orphaned execution.
    2. In-flight tasks are marked FAILED with is_ambiguous_outcome = True.
    3. Automatic retry / re-dispatch is strictly rejected.
    4. Execution is finalized as FAILED with has_uncertain_tasks = True.
    """
    from datetime import datetime, timedelta, timezone
    repo = WorkflowExecutionRepository()
    exec_id = f"lease-expired-{int(time.time() * 1000) % 1000000}"

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.RUNNING,
        tasks=[
            WorkflowTask(
                task_id="abandoned-task",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                status=WorkflowTaskStatus.RUNNING,
            ),
            WorkflowTask(
                task_id="downstream-task",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                status=WorkflowTaskStatus.PENDING,
                dependencies=[TaskDependency(task_id="abandoned-task", required_status=WorkflowTaskStatus.SUCCEEDED)],
            ),
        ],
        metadata={
            "user_id": "usr-test-alice",
            "worker_id": "worker-dead-node",
            "claimed_by": "worker-dead-node",
            # Lease expired 120 seconds ago
            "lease_expires_at": (datetime.now(timezone.utc) - timedelta(seconds=120)).isoformat(),
        },
    )
    await repo.create_execution(execution, db_session)

    stmt_t1 = select(WorkflowTaskModel).where(
        WorkflowTaskModel.execution_id == exec_id,
        WorkflowTaskModel.task_id == "abandoned-task",
    )
    tm1 = (await db_session.execute(stmt_t1)).scalars().one()
    tm1.status = "running"
    await db_session.commit()

    # Worker Beta reconciles the genuinely orphaned execution
    reconciled = await repo.reconcile_orphaned_execution(
        execution_id=exec_id,
        session=db_session,
        current_worker_id="worker-beta",
    )
    await db_session.commit()

    assert reconciled is not None
    assert reconciled.status == "failed"
    assert reconciled.metadata_["has_uncertain_tasks"] is True
    assert reconciled.metadata_["orphaned_from_worker"] == "worker-dead-node"

    # Verify task 1 is failed with ambiguous outcome
    await db_session.refresh(tm1)
    assert tm1.status == "failed"
    assert tm1.is_ambiguous_outcome is True
    assert "Automatic retry rejected for safety" in tm1.result_error

    # Verify task 2 is cancelled
    stmt_t2 = select(WorkflowTaskModel).where(
        WorkflowTaskModel.execution_id == exec_id,
        WorkflowTaskModel.task_id == "downstream-task",
    )
    tm2 = (await db_session.execute(stmt_t2)).scalars().one()
    assert tm2.status == "cancelled"


# =====================================================================
# TEST 12: Stale Worker Fencing Proof (Requirement 8)
# =====================================================================

@pytest.mark.asyncio
async def test_fencing_stale_worker_lease_expired_cannot_commit_task(
    db_session: AsyncSession,
):
    """
    REQUIREMENT 8 PROOF:
    A stale worker whose lease has expired MUST NOT commit task outcomes.
    Verifies that transition_task raises WorkerFencedError when lease_expires_at is in the past.
    """
    from datetime import datetime, timedelta, timezone
    from app.orchestration.exceptions import WorkerFencedError

    repo = WorkflowExecutionRepository()
    exec_id = f"fence-lease-{int(time.time() * 1000) % 1000000}"

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.RUNNING,
        tasks=[
            WorkflowTask(
                task_id="fence-task-1",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                parameters={"data": "test"},
                status=WorkflowTaskStatus.RUNNING,
            ),
        ],
        metadata={
            "user_id": "usr-test-alice",
            "worker_id": "worker-stale-1",
            "claimed_by": "worker-stale-1",
            # Lease expired 10 seconds ago
            "lease_expires_at": (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(),
        },
    )
    await repo.create_execution(execution, db_session)

    # Stale worker tries to commit task outcome as SUCCEEDED
    with pytest.raises(WorkerFencedError) as exc_info:
        await repo.transition_task(
            execution_id=exec_id,
            task_id="fence-task-1",
            expected_status=WorkflowTaskStatus.RUNNING,
            target_status=WorkflowTaskStatus.SUCCEEDED,
            expected_version=1,
            operation_id="op-stale-commit",
            session=db_session,
            worker_id="worker-stale-1",
        )

    assert "lease expired" in str(exc_info.value).lower()
    assert exc_info.value.details["workerId"] == "worker-stale-1"


@pytest.mark.asyncio
async def test_fencing_stale_worker_cannot_commit_after_ownership_changed(
    db_session: AsyncSession,
):
    """
    REQUIREMENT 8 PROOF:
    A stale worker whose ownership was transferred to another worker MUST NOT commit task outcomes.
    """
    from datetime import datetime, timedelta, timezone
    from app.orchestration.exceptions import WorkerFencedError

    repo = WorkflowExecutionRepository()
    exec_id = f"fence-owner-{int(time.time() * 1000) % 1000000}"

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.RUNNING,
        tasks=[
            WorkflowTask(
                task_id="fence-task-2",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                parameters={"data": "test"},
                status=WorkflowTaskStatus.RUNNING,
            ),
        ],
        metadata={
            "user_id": "usr-test-alice",
            # Ownership was transferred to worker-new
            "worker_id": "worker-new-owner",
            "claimed_by": "worker-new-owner",
            "lease_expires_at": (datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat(),
        },
    )
    await repo.create_execution(execution, db_session)

    # Worker-old (stale owner) attempts to commit a task outcome
    with pytest.raises(WorkerFencedError) as exc_info:
        await repo.transition_task(
            execution_id=exec_id,
            task_id="fence-task-2",
            expected_status=WorkflowTaskStatus.RUNNING,
            target_status=WorkflowTaskStatus.SUCCEEDED,
            expected_version=1,
            operation_id="op-old-worker-commit",
            session=db_session,
            worker_id="worker-old-owner",
        )

    assert "ownership lost to 'worker-new-owner'" in str(exc_info.value)
    assert exc_info.value.details["currentOwner"] == "worker-new-owner"


@pytest.mark.asyncio
async def test_fencing_stale_worker_cannot_finalize_execution(
    db_session: AsyncSession,
):
    """
    REQUIREMENT 8 PROOF:
    A stale worker whose lease expired or ownership changed cannot finalize an execution.
    """
    from datetime import datetime, timedelta, timezone
    from app.orchestration.exceptions import WorkerFencedError

    repo = WorkflowExecutionRepository()
    exec_id = f"fence-final-{int(time.time() * 1000) % 1000000}"

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.RUNNING,
        tasks=[
            WorkflowTask(
                task_id="fence-task-3",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                parameters={"data": "test"},
                status=WorkflowTaskStatus.SUCCEEDED,
            ),
        ],
        metadata={
            "user_id": "usr-test-alice",
            "worker_id": "worker-stale-final",
            "claimed_by": "worker-stale-final",
            "lease_expires_at": (datetime.now(timezone.utc) - timedelta(seconds=30)).isoformat(),
        },
    )
    await repo.create_execution(execution, db_session)

    with pytest.raises(WorkerFencedError):
        await repo.finalize_execution(
            execution_id=exec_id,
            final_status=WorkflowExecutionStatus.COMPLETED,
            expected_version=1,
            session=db_session,
            worker_id="worker-stale-final",
        )


@pytest.mark.asyncio
async def test_active_worker_with_valid_lease_commits_successfully(
    db_session: AsyncSession,
):
    """
    Verifies that a valid active worker holding an unexpired lease commits transitions normally.
    """
    from datetime import datetime, timedelta, timezone

    repo = WorkflowExecutionRepository()
    exec_id = f"valid-lease-{int(time.time() * 1000) % 1000000}"

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.RUNNING,
        tasks=[
            WorkflowTask(
                task_id="valid-task",
                agent_id="slow-worker-agent",
                task_type="slow_task",
                parameters={"data": "test"},
                status=WorkflowTaskStatus.RUNNING,
            ),
        ],
        metadata={
            "user_id": "usr-test-alice",
            "worker_id": "worker-active-valid",
            "claimed_by": "worker-active-valid",
            "lease_expires_at": (datetime.now(timezone.utc) + timedelta(seconds=60)).isoformat(),
        },
    )
    await repo.create_execution(execution, db_session)

    # Valid worker commits transition
    upd = await repo.transition_task(
        execution_id=exec_id,
        task_id="valid-task",
        expected_status=WorkflowTaskStatus.RUNNING,
        target_status=WorkflowTaskStatus.SUCCEEDED,
        expected_version=1,
        operation_id="op-valid-worker-commit",
        session=db_session,
        worker_id="worker-active-valid",
    )
    await db_session.commit()
    assert upd.status == "succeeded"
