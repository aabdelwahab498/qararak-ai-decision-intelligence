import asyncio
import os
import time
from datetime import datetime, timezone
from typing import AsyncGenerator, Dict, List, Optional
import pytest
import pytest_asyncio  # type: ignore # pyright: ignore[reportMissingImports]
from sqlalchemy import text, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.models.base import Base
from app.models.orchestration import (
    WorkflowExecutionModel,
    WorkflowTaskModel,
    WorkflowTaskDependencyModel,
    WorkflowTaskTransitionModel,
)
from app.agents.adapters.evidence_agent import EvidenceRetrievalAgent
from app.agents.contract import (
    AgentLimits,
    AgentManifest,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)
from app.agents.dispatcher import AgentDispatcher
from app.agents.registry import AgentRegistry
from app.orchestration.contract import (
    TaskDependency,
    TaskResult,
    WorkflowExecution,
    WorkflowExecutionResult,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter
from app.orchestration.repository import WorkflowExecutionRepository
from app.orchestration.runner import DurableWorkflowRunner


# =====================================================================
# DETERMINISTIC TEST AGENTS WITH TIME & CONCURRENCY TRACKING
# =====================================================================

class ConcurrentTimingAgent(BaseAgent):
    """
    Synthetic agent that records execution start and completion times,
    allowing strict deterministic verification of concurrent overlap.
    """
    def __init__(self, agent_id: str, delay_seconds: float = 0.08):
        self._id = agent_id
        self._delay = delay_seconds
        self.call_count = 0
        self.start_times: List[float] = []
        self.end_times: List[float] = []

    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id=self._id,
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="timing",
            name=f"Timing Agent {self._id}",
            description="Agent with controlled async delay for concurrency verification.",
            supported_task_types=["timing_task", "compute_metrics"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        t_start = time.perf_counter()
        self.start_times.append(t_start)
        self.call_count += 1

        if self._delay > 0:
            await asyncio.sleep(self._delay)

        t_end = time.perf_counter()
        self.end_times.append(t_end)

        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._id,
            agent_version=self.manifest.implementation_version,
            status="succeeded",
            data={
                "agent_id": self._id,
                "start_time": t_start,
                "end_time": t_end,
                "payload": request.parameters.get("input_data", "default"),
            },
        )


class DeterministicFailingAgent(BaseAgent):
    """Synthetic agent that always raises an unhandled error."""
    def __init__(self, agent_id: str = "failing-agent"):
        self._id = agent_id
        self.call_count = 0

    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id=self._id,
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="testing",
            name="Deterministic Failing Agent",
            description="Always fails to test error propagation and downstream cancellation.",
            supported_task_types=["fail_task"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        self.call_count += 1
        raise RuntimeError("Simulated external agent service failure.")


class DeterministicTimeoutAgent(BaseAgent):
    """Synthetic agent that sleeps longer than its timeout limit."""
    def __init__(self, agent_id: str = "timeout-agent", sleep_seconds: float = 1.0):
        self._id = agent_id
        self._sleep = sleep_seconds
        self.call_count = 0

    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id=self._id,
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="testing",
            name="Deterministic Timeout Agent",
            description="Exceeds timeout limits.",
            supported_task_types=["timeout_task"],
            limits=AgentLimits(default_timeout_seconds=0.1, max_timeout_seconds=0.2),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        self.call_count += 1
        await asyncio.sleep(self._sleep)
        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._id,
            agent_version=self.manifest.implementation_version,
            status="succeeded",
        )


# =====================================================================
# IN-MEMORY SQLITE FIXTURES FOR DURABLE RUNNER UNIT TESTING
# =====================================================================

@pytest_asyncio.fixture
async def sqlite_session_factory() -> AsyncGenerator[async_sessionmaker[AsyncSession], None]:
    """
    Creates an isolated in-memory SQLite engine with StaticPool.
    Ensures separate sessions opened by DurableWorkflowRunner share the
    same in-memory database across short, isolated transactions.
    """
    engine: AsyncEngine = create_async_engine(
        "sqlite+aiosqlite://",
        poolclass=StaticPool,
        echo=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    yield session_maker
    await engine.dispose()


@pytest.fixture
def durable_test_env(sqlite_session_factory: async_sessionmaker[AsyncSession]):
    """Sets up an isolated registry, dispatcher, adapter, and DurableWorkflowRunner."""
    registry = AgentRegistry()
    timing_agent_a = ConcurrentTimingAgent("timing-agent-a", delay_seconds=0.08)
    timing_agent_b = ConcurrentTimingAgent("timing-agent-b", delay_seconds=0.08)
    timing_agent_c = ConcurrentTimingAgent("timing-agent-c", delay_seconds=0.04)
    timing_agent_d = ConcurrentTimingAgent("timing-agent-d", delay_seconds=0.04)
    failing_agent = DeterministicFailingAgent("failing-agent")
    timeout_agent = DeterministicTimeoutAgent("timeout-agent", sleep_seconds=0.5)
    evidence_agent = EvidenceRetrievalAgent()

    registry.register(timing_agent_a)
    registry.register(timing_agent_b)
    registry.register(timing_agent_c)
    registry.register(timing_agent_d)
    registry.register(failing_agent)
    registry.register(timeout_agent)
    registry.register(evidence_agent)

    dispatcher = AgentDispatcher(registry=registry)
    adapter = OrchestratorDispatchAdapter(dispatcher=dispatcher)
    repository = WorkflowExecutionRepository()
    runner = DurableWorkflowRunner(
        session_factory=sqlite_session_factory,
        repository=repository,
        dispatch_adapter=adapter,
        registry=registry,
        max_concurrency=4,
    )

    return {
        "registry": registry,
        "dispatcher": dispatcher,
        "adapter": adapter,
        "repository": repository,
        "runner": runner,
        "session_factory": sqlite_session_factory,
        "agent_a": timing_agent_a,
        "agent_b": timing_agent_b,
        "agent_c": timing_agent_c,
        "agent_d": timing_agent_d,
        "failing_agent": failing_agent,
        "timeout_agent": timeout_agent,
        "evidence_agent": evidence_agent,
    }


# =====================================================================
# MANDATORY DEMONSTRATION 1: CONCURRENT FAN-IN WORKFLOW (A + B -> C)
# =====================================================================

@pytest.mark.asyncio
async def test_durable_runner_concurrent_fan_in_workflow(durable_test_env):
    """
    Mandatory Demonstration Scenario 1:
    - Two independent tasks (Task A and Task B) dispatched concurrently.
    - A third task (Task C) dependent on successful completion of both.
    - Persisted task transitions and final results in the authoritative repository.
    """
    runner: DurableWorkflowRunner = durable_test_env["runner"]
    agent_a: ConcurrentTimingAgent = durable_test_env["agent_a"]
    agent_b: ConcurrentTimingAgent = durable_test_env["agent_b"]
    agent_c: ConcurrentTimingAgent = durable_test_env["agent_c"]
    session_factory = durable_test_env["session_factory"]

    # Define Workflow DAG: A and B independent; C depends on [A, B]
    task_a = WorkflowTask(
        task_id="task-a",
        agent_id=agent_a.manifest.id,
        task_type="timing_task",
        parameters={"input_data": "data-a"},
        dependencies=[],
    )
    task_b = WorkflowTask(
        task_id="task-b",
        agent_id=agent_b.manifest.id,
        task_type="timing_task",
        parameters={"input_data": "data-b"},
        dependencies=[],
    )
    task_c = WorkflowTask(
        task_id="task-c",
        agent_id=agent_c.manifest.id,
        task_type="timing_task",
        parameters={"input_data": "data-c"},
        dependencies=[
            TaskDependency(task_id="task-a", required_status=WorkflowTaskStatus.SUCCEEDED),
            TaskDependency(task_id="task-b", required_status=WorkflowTaskStatus.SUCCEEDED),
        ],
    )

    execution = WorkflowExecution(
        execution_id="exec-fanin-01",
        workflow_version="1.0.0",
        correlation_id="corr-fanin-01",
        tasks=[task_a, task_b, task_c],
        metadata={"scenario": "fan_in_concurrency_test"},
    )

    t0 = time.perf_counter()
    result: WorkflowExecutionResult = await runner.run(execution)
    total_elapsed = time.perf_counter() - t0

    # 1. Assert Workflow Level Status
    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert result.execution_id == "exec-fanin-01"
    assert len(result.tasks) == 3
    assert all(t.status == WorkflowTaskStatus.SUCCEEDED for t in result.tasks)

    # 2. Concurrency Evidence: Task A and Task B must overlap in time
    assert agent_a.call_count == 1
    assert agent_b.call_count == 1
    assert agent_c.call_count == 1

    start_a, end_a = agent_a.start_times[0], agent_a.end_times[0]
    start_b, end_b = agent_b.start_times[0], agent_b.end_times[0]
    start_c, end_c = agent_c.start_times[0], agent_c.end_times[0]

    # Verify Tasks A and B ran concurrently (temporal overlap)
    is_overlapping = (start_a < end_b) and (start_b < end_a)
    assert is_overlapping, f"Tasks A and B did not overlap: A=[{start_a:.3f}, {end_a:.3f}], B=[{start_b:.3f}, {end_b:.3f}]"

    # Verify concurrency: tasks overlap and total span is significantly less than sequential sum
    concurrent_span = max(end_a, end_b) - min(start_a, start_b)
    sum_individual_durations = (end_a - start_a) + (end_b - start_b)
    assert concurrent_span < sum_individual_durations * 0.85, (
        f"Tasks ran sequentially: concurrent_span={concurrent_span:.3f}s, sum={sum_individual_durations:.3f}s"
    )

    # 3. Dependency Evidence: Task C strictly began AFTER both A and B finished
    assert start_c >= end_a - 0.005, f"Task C began before Task A finished: start_c={start_c}, end_a={end_a}"
    assert start_c >= end_b - 0.005, f"Task C began before Task B finished: start_c={start_c}, end_b={end_b}"

    # 4. Persistence Evidence: Verify database state
    async with session_factory() as session:
        # Check execution root
        exec_model = await session.get(WorkflowExecutionModel, "exec-fanin-01")
        assert exec_model is not None
        assert exec_model.status == "completed"
        assert exec_model.version == 2

        # Check all tasks
        stmt_tasks = select(WorkflowTaskModel).where(WorkflowTaskModel.execution_id == "exec-fanin-01").order_by(WorkflowTaskModel.task_id)
        tasks_in_db = (await session.execute(stmt_tasks)).scalars().all()
        assert len(tasks_in_db) == 3
        for tm in tasks_in_db:
            assert tm.status == "succeeded"
            assert tm.result_status == "succeeded"
            assert tm.version >= 4  # Went through PENDING -> READY -> ASSIGNED -> RUNNING -> SUCCEEDED

        # Check immutable transitions journal
        stmt_transitions = (
            select(WorkflowTaskTransitionModel)
            .where(WorkflowTaskTransitionModel.execution_id == "exec-fanin-01")
            .order_by(WorkflowTaskTransitionModel.id)
        )
        transitions = (await session.execute(stmt_transitions)).scalars().all()
        # Each task progresses through:
        # 1. none -> pending (initial recorded at creation)
        # 2. pending -> ready
        # 3. ready -> assigned
        # 4. assigned -> running
        # 5. running -> succeeded
        # Total = 3 tasks * 5 transitions = 15 transitions
        assert len(transitions) == 15

        # Verify operations are unique and non-empty
        op_ids = [t.operation_id for t in transitions]
        assert len(op_ids) == len(set(op_ids))
        for op in op_ids:
            assert op.startswith("op-")


# =====================================================================
# MANDATORY DEMONSTRATION 2: PREREQUISITE FAILURE BLOCKS DOWNSTREAM
# =====================================================================

@pytest.mark.asyncio
async def test_durable_runner_prerequisite_failure_blocks_downstream(durable_test_env):
    """
    Mandatory Demonstration Scenario 2:
    - Task A fails during execution.
    - Task B depends on Task A.
    - Proves failed prerequisite blocks downstream dispatch (Task B is CANCELLED).
    - Task B's agent is NEVER called.
    - Persisted state in repository confirms Task A FAILED, Task B CANCELLED, Workflow FAILED.
    """
    runner: DurableWorkflowRunner = durable_test_env["runner"]
    failing_agent: DeterministicFailingAgent = durable_test_env["failing_agent"]
    timing_agent_b: ConcurrentTimingAgent = durable_test_env["agent_b"]
    session_factory = durable_test_env["session_factory"]

    task_a = WorkflowTask(
        task_id="task-fail-prereq",
        agent_id=failing_agent.manifest.id,
        task_type="fail_task",
        parameters={},
        dependencies=[],
    )
    task_b = WorkflowTask(
        task_id="task-blocked-downstream",
        agent_id=timing_agent_b.manifest.id,
        task_type="timing_task",
        parameters={"input_data": "must-never-run"},
        dependencies=[
            TaskDependency(task_id="task-fail-prereq", required_status=WorkflowTaskStatus.SUCCEEDED),
        ],
    )

    execution = WorkflowExecution(
        execution_id="exec-fail-block-01",
        workflow_version="1.0.0",
        correlation_id="corr-fail-block-01",
        tasks=[task_a, task_b],
    )

    result: WorkflowExecutionResult = await runner.run(execution)

    # 1. Assert Workflow Level Status
    assert result.status == WorkflowExecutionStatus.FAILED
    assert result.execution_id == "exec-fail-block-01"

    # 2. Assert Task Outcomes
    task_a_res = result.results["task-fail-prereq"]
    task_b_res = result.results["task-blocked-downstream"]

    assert task_a_res.status == WorkflowTaskStatus.FAILED
    assert "AGENT_EXECUTION_ERROR" in (task_a_res.error or "") or "execution failed" in (task_a_res.error or "").lower()

    assert task_b_res.status == WorkflowTaskStatus.CANCELLED
    assert "Prerequisite task 'task-fail-prereq' failed" in (task_b_res.error or "")

    # 3. CRITICAL INVARIANT: The downstream agent was NEVER called
    assert failing_agent.call_count == 1
    assert timing_agent_b.call_count == 0, "Downstream agent was dispatched despite failed prerequisite!"

    # 4. Persistence Evidence
    async with session_factory() as session:
        # Check execution root
        exec_model = await session.get(WorkflowExecutionModel, "exec-fail-block-01")
        assert exec_model is not None
        assert exec_model.status == "failed"

        # Check tasks
        task_a_db = await session.get(WorkflowTaskModel, ("exec-fail-block-01", "task-fail-prereq"))
        task_b_db = await session.get(WorkflowTaskModel, ("exec-fail-block-01", "task-blocked-downstream"))

        assert task_a_db is not None and task_a_db.status == "failed"
        assert task_b_db is not None and task_b_db.status == "cancelled"

        # Check transitions: Task B must have ONLY initial creation (none -> pending)
        # and cancellation (pending -> cancelled); never ASSIGNED, never RUNNING.
        stmt_t_b = (
            select(WorkflowTaskTransitionModel)
            .where(
                WorkflowTaskTransitionModel.execution_id == "exec-fail-block-01",
                WorkflowTaskTransitionModel.task_id == "task-blocked-downstream",
            )
            .order_by(WorkflowTaskTransitionModel.id)
        )
        transitions_b = (await session.execute(stmt_t_b)).scalars().all()
        assert len(transitions_b) == 2
        assert transitions_b[0].from_status == "none"
        assert transitions_b[0].to_status == "pending"
        assert transitions_b[1].from_status == "pending"
        assert transitions_b[1].to_status == "cancelled"


# =====================================================================
# ADDITIONAL DURABILITY & SAFETY TESTS
# =====================================================================

@pytest.mark.asyncio
async def test_durable_runner_diamond_dag_execution(durable_test_env):
    """
    Verifies Diamond DAG execution:
    Root (Task 1) -> [Branch A (Task 2), Branch B (Task 3)] -> Join (Task 4)
    Tasks 2 and 3 must execute concurrently only after Task 1 completes.
    Task 4 executes only after both Tasks 2 and 3 complete.
    """
    runner: DurableWorkflowRunner = durable_test_env["runner"]
    agent_1: ConcurrentTimingAgent = durable_test_env["agent_a"]
    agent_2: ConcurrentTimingAgent = durable_test_env["agent_b"]
    agent_3: ConcurrentTimingAgent = durable_test_env["agent_c"]
    agent_4: ConcurrentTimingAgent = durable_test_env["agent_d"]

    task_1 = WorkflowTask(task_id="t1", agent_id=agent_1.manifest.id, task_type="timing_task", dependencies=[])
    task_2 = WorkflowTask(
        task_id="t2", agent_id=agent_2.manifest.id, task_type="timing_task",
        dependencies=[TaskDependency(task_id="t1", required_status=WorkflowTaskStatus.SUCCEEDED)],
    )
    task_3 = WorkflowTask(
        task_id="t3", agent_id=agent_3.manifest.id, task_type="timing_task",
        dependencies=[TaskDependency(task_id="t1", required_status=WorkflowTaskStatus.SUCCEEDED)],
    )
    task_4 = WorkflowTask(
        task_id="t4", agent_id=agent_4.manifest.id, task_type="timing_task",
        dependencies=[
            TaskDependency(task_id="t2", required_status=WorkflowTaskStatus.SUCCEEDED),
            TaskDependency(task_id="t3", required_status=WorkflowTaskStatus.SUCCEEDED),
        ],
    )

    execution = WorkflowExecution(
        execution_id="exec-diamond-01",
        workflow_version="1.0.0",
        correlation_id="corr-diamond-01",
        tasks=[task_1, task_2, task_3, task_4],
    )

    result = await runner.run(execution)
    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert len(result.tasks) == 4
    assert all(t.status == WorkflowTaskStatus.SUCCEEDED for t in result.tasks)

    # Verify order: t1 finished before t2 and t3 started
    assert agent_2.start_times[0] >= agent_1.end_times[0] - 0.005
    assert agent_3.start_times[0] >= agent_1.end_times[0] - 0.005

    # Verify t2 and t3 overlapped
    assert agent_2.start_times[0] < agent_3.end_times[0]
    assert agent_3.start_times[0] < agent_2.end_times[0]

    # Verify t4 started after t2 and t3 finished
    assert agent_4.start_times[0] >= agent_2.end_times[0] - 0.005
    assert agent_4.start_times[0] >= agent_3.end_times[0] - 0.005


@pytest.mark.asyncio
async def test_durable_runner_bounded_concurrency(durable_test_env):
    """
    Verifies that runner strictly respects max_concurrency limit.
    With 4 independent tasks and max_concurrency=2, at most 2 agents run simultaneously.
    """
    registry: AgentRegistry = durable_test_env["registry"]
    adapter = durable_test_env["adapter"]
    repository = durable_test_env["repository"]
    session_factory = durable_test_env["session_factory"]

    # Concurrency tracker
    active_count = 0
    max_active_observed = 0
    active_lock = asyncio.Lock()

    class ConcurrencyTrackingAgent(BaseAgent):
        def __init__(self, agent_id: str):
            self._id = agent_id

        @property
        def manifest(self) -> AgentManifest:
            return AgentManifest(
                id=self._id,
                contract_version="1.0.0",
                implementation_version="1.0.0",
                category="testing",
                name=self._id,
                description="Tracks concurrency.",
                supported_task_types=["track_concurrency"],
                limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
            )

        async def check_readiness(self) -> bool:
            return True

        async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
            nonlocal active_count, max_active_observed
            async with active_lock:
                active_count += 1
                if active_count > max_active_observed:
                    max_active_observed = active_count
            await asyncio.sleep(0.06)
            async with active_lock:
                active_count -= 1
            return AgentTaskResponse(
                task_id=request.context.task_id,
                agent_id=self._id,
                agent_version="1.0.0",
                status="succeeded",
            )

    track_agents = [ConcurrencyTrackingAgent(f"track-agent-{i}") for i in range(4)]
    for a in track_agents:
        registry.register(a)

    bounded_runner = DurableWorkflowRunner(
        session_factory=session_factory,
        repository=repository,
        dispatch_adapter=adapter,
        registry=registry,
        max_concurrency=2,  # BOUNDED TO 2
    )

    tasks = [
        WorkflowTask(task_id=f"t-bound-{i}", agent_id=f"track-agent-{i}", task_type="track_concurrency")
        for i in range(4)
    ]
    execution = WorkflowExecution(
        execution_id="exec-bounded-01",
        workflow_version="1.0.0",
        correlation_id="corr-bounded-01",
        tasks=tasks,
    )

    result = await bounded_runner.run(execution)
    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert max_active_observed <= 2, f"Observed {max_active_observed} concurrent tasks, exceeding max_concurrency=2!"


@pytest.mark.asyncio
async def test_durable_runner_timeout_and_ambiguity_handling(durable_test_env):
    """
    Verifies timeout handling:
    - Agent exceeding timeout is marked as FAILED with is_ambiguous=True in transition journal.
    - Transaction is never held open during timeout.
    """
    runner: DurableWorkflowRunner = durable_test_env["runner"]
    timeout_agent: DeterministicTimeoutAgent = durable_test_env["timeout_agent"]
    session_factory = durable_test_env["session_factory"]

    task = WorkflowTask(
        task_id="t-timeout",
        agent_id=timeout_agent.manifest.id,
        task_type="timeout_task",
    )
    execution = WorkflowExecution(
        execution_id="exec-timeout-01",
        workflow_version="1.0.0",
        correlation_id="corr-timeout-01",
        tasks=[task],
    )

    # Run with short timeout override (0.05s)
    result = await runner.run(execution, timeout_override=0.05)
    assert result.status == WorkflowExecutionStatus.FAILED

    task_res = result.results["t-timeout"]
    assert task_res.status == WorkflowTaskStatus.FAILED
    assert "timeout" in (task_res.error or "").lower()

    # Verify is_ambiguous recorded in persistence
    async with session_factory() as session:
        stmt = select(WorkflowTaskTransitionModel).where(
            WorkflowTaskTransitionModel.execution_id == "exec-timeout-01",
            WorkflowTaskTransitionModel.task_id == "t-timeout",
            WorkflowTaskTransitionModel.to_status == "failed",
        )
        transition = (await session.execute(stmt)).scalars().first()
        assert transition is not None
        assert transition.metadata_.get("is_ambiguous") is True


@pytest.mark.asyncio
async def test_durable_runner_with_evidence_retrieval_agent(durable_test_env):
    """
    Verifies interoperability with the actual registered EvidenceRetrievalAgent.
    """
    runner: DurableWorkflowRunner = durable_test_env["runner"]
    evidence_agent: EvidenceRetrievalAgent = durable_test_env["evidence_agent"]
    session_factory = durable_test_env["session_factory"]

    task1 = WorkflowTask(
        task_id="t-evid-1",
        agent_id=evidence_agent.manifest.id,
        task_type="extract_evidence",
        parameters={"query": "hypersonic radar cross-section", "maxResults": 3},
    )
    task2 = WorkflowTask(
        task_id="t-evid-2",
        agent_id=evidence_agent.manifest.id,
        task_type="synthesize_evidence",
        parameters={"query": "synthesize threat profile"},
        dependencies=[TaskDependency(task_id="t-evid-1", required_status=WorkflowTaskStatus.SUCCEEDED)],
    )

    execution = WorkflowExecution(
        execution_id="exec-evid-01",
        workflow_version="1.0.0",
        correlation_id="corr-evid-01",
        tasks=[task1, task2],
    )

    result = await runner.run(execution)
    assert result.status == WorkflowExecutionStatus.COMPLETED

    res1 = result.results["t-evid-1"]
    res2 = result.results["t-evid-2"]
    assert res1.status == WorkflowTaskStatus.SUCCEEDED
    assert res2.status == WorkflowTaskStatus.SUCCEEDED
    assert res1.response is not None and "findingsCount" in res1.response.data
    assert res2.response is not None and "summary" in res2.response.data

    # Verify data stored in DB
    async with session_factory() as session:
        task1_db = await session.get(WorkflowTaskModel, ("exec-evid-01", "t-evid-1"))
        assert task1_db is not None
        assert task1_db.status == "succeeded"
        assert task1_db.result_data is not None


# =====================================================================
# LIVE POSTGRESQL INTEGRATION TESTS (ISOLATED TEST CONTAINER ON PORT 5435)
# =====================================================================

APPROVED_DB_NAME = "orchestrator_disposable_test_db"
APPROVED_HOST = "127.0.0.1"
APPROVED_PORT = int(os.getenv("TEST_POSTGRES_PORT", "5435"))
FORBIDDEN_PORTS = {5433}
FORBIDDEN_DATABASES = {"poc_checkpoints_db", "postgres", "template0", "template1"}
FORBIDDEN_USERS = {"postgres", "poc_tester"}

TEST_POSTGRES_ASYNC_URI = os.getenv("TEST_POSTGRES_ASYNC_URI")


def _is_pg_configured() -> bool:
    if not TEST_POSTGRES_ASYNC_URI:
        return False
    try:
        url = make_url(TEST_POSTGRES_ASYNC_URI)
        if url.port in FORBIDDEN_PORTS or url.database in FORBIDDEN_DATABASES:
            return False
        if url.username and url.username.lower() in FORBIDDEN_USERS:
            return False
        if url.host not in (APPROVED_HOST, "localhost") or url.port != APPROVED_PORT:
            return False
        if url.database != APPROVED_DB_NAME:
            return False
        return True
    except Exception:
        return False


pg_integration_mark = pytest.mark.skipif(
    not _is_pg_configured(),
    reason="TEST_POSTGRES_ASYNC_URI not configured or failed isolation security checks. Skipping live PostgreSQL verification.",
)


@pytest_asyncio.fixture(scope="module")
async def pg_test_engine() -> AsyncGenerator[Optional[AsyncEngine], None]:
    if not _is_pg_configured():
        yield None
        return
    engine = create_async_engine(TEST_POSTGRES_ASYNC_URI, echo=False, pool_pre_ping=True)  # type: ignore
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def pg_test_session_factory(pg_test_engine: Optional[AsyncEngine]) -> Optional[async_sessionmaker[AsyncSession]]:
    if pg_test_engine is None:
        return None
    return async_sessionmaker(
        bind=pg_test_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )


@pytest.mark.asyncio
@pg_integration_mark
async def test_pg_durable_runner_concurrent_fan_in(pg_test_session_factory: async_sessionmaker[AsyncSession]):
    """
    Live PostgreSQL Demonstration:
    Runs concurrent fan-in (A + B -> C) workflow directly on isolated PostgreSQL container.
    Verifies that transactions commit properly, OCC versions increment in PostgreSQL,
    and the immutable trigger trg_workflow_task_transitions_immutable allows inserts.
    """
    registry = AgentRegistry()
    agent_a = ConcurrentTimingAgent("pg-agent-a", delay_seconds=0.06)
    agent_b = ConcurrentTimingAgent("pg-agent-b", delay_seconds=0.06)
    agent_c = ConcurrentTimingAgent("pg-agent-c", delay_seconds=0.03)
    registry.register(agent_a)
    registry.register(agent_b)
    registry.register(agent_c)

    dispatcher = AgentDispatcher(registry=registry)
    adapter = OrchestratorDispatchAdapter(dispatcher=dispatcher)
    repository = WorkflowExecutionRepository()

    runner = DurableWorkflowRunner(
        session_factory=pg_test_session_factory,
        repository=repository,
        dispatch_adapter=adapter,
        registry=registry,
        max_concurrency=4,
    )

    unique_suffix = int(time.time() * 1000) % 1000000
    exec_id = f"pg-exec-fanin-{unique_suffix}"

    task_a = WorkflowTask(task_id="task-a", agent_id=agent_a.manifest.id, task_type="timing_task")
    task_b = WorkflowTask(task_id="task-b", agent_id=agent_b.manifest.id, task_type="timing_task")
    task_c = WorkflowTask(
        task_id="task-c",
        agent_id=agent_c.manifest.id,
        task_type="timing_task",
        dependencies=[
            TaskDependency(task_id="task-a", required_status=WorkflowTaskStatus.SUCCEEDED),
            TaskDependency(task_id="task-b", required_status=WorkflowTaskStatus.SUCCEEDED),
        ],
    )

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{unique_suffix}",
        tasks=[task_a, task_b, task_c],
    )

    result = await runner.run(execution)
    assert result.status == WorkflowExecutionStatus.COMPLETED

    # Raw SQL verification directly on PostgreSQL
    async with pg_test_session_factory() as session:
        # Check execution status
        exec_row = (await session.execute(
            text("SELECT status, version FROM workflow_executions WHERE id = :id"),
            {"id": exec_id},
        )).first()
        assert exec_row is not None
        assert exec_row.status == "completed"
        assert exec_row.version == 2

        # Check tasks
        task_rows = (await session.execute(
            text("SELECT task_id, status, version, result_status FROM workflow_tasks WHERE execution_id = :id ORDER BY task_id"),
            {"id": exec_id},
        )).fetchall()
        assert len(task_rows) == 3
        for tr in task_rows:
            assert tr.status == "succeeded"
            assert tr.result_status == "succeeded"

        # Check immutable transitions
        trans_rows = (await session.execute(
            text("SELECT task_id, from_status, to_status, operation_id FROM workflow_task_transitions WHERE execution_id = :id ORDER BY id"),
            {"id": exec_id},
        )).fetchall()
        assert len(trans_rows) == 15


@pytest.mark.asyncio
@pg_integration_mark
async def test_pg_durable_runner_prerequisite_failure_blocks_downstream(pg_test_session_factory: async_sessionmaker[AsyncSession]):
    """
    Live PostgreSQL Demonstration:
    Runs failing prerequisite workflow on PostgreSQL.
    Verifies downstream task is cancelled and never dispatched.
    """
    registry = AgentRegistry()
    failing_agent = DeterministicFailingAgent("pg-fail-agent")
    timing_agent = ConcurrentTimingAgent("pg-timing-blocked", delay_seconds=0.05)
    registry.register(failing_agent)
    registry.register(timing_agent)

    dispatcher = AgentDispatcher(registry=registry)
    adapter = OrchestratorDispatchAdapter(dispatcher=dispatcher)
    repository = WorkflowExecutionRepository()

    runner = DurableWorkflowRunner(
        session_factory=pg_test_session_factory,
        repository=repository,
        dispatch_adapter=adapter,
        registry=registry,
    )

    unique_suffix = int(time.time() * 1000) % 1000000
    exec_id = f"pg-exec-fail-{unique_suffix}"

    task_a = WorkflowTask(task_id="t-fail", agent_id=failing_agent.manifest.id, task_type="fail_task")
    task_b = WorkflowTask(
        task_id="t-blocked",
        agent_id=timing_agent.manifest.id,
        task_type="timing_task",
        dependencies=[TaskDependency(task_id="t-fail", required_status=WorkflowTaskStatus.SUCCEEDED)],
    )

    execution = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{unique_suffix}",
        tasks=[task_a, task_b],
    )

    result = await runner.run(execution)
    assert result.status == WorkflowExecutionStatus.FAILED
    assert timing_agent.call_count == 0

    # Raw SQL verification on PostgreSQL
    async with pg_test_session_factory() as session:
        exec_row = (await session.execute(
            text("SELECT status FROM workflow_executions WHERE id = :id"),
            {"id": exec_id},
        )).first()
        assert exec_row is not None and exec_row.status == "failed"

        task_rows = dict((await session.execute(
            text("SELECT task_id, status FROM workflow_tasks WHERE execution_id = :id"),
            {"id": exec_id},
        )).fetchall())
        assert task_rows["t-fail"] == "failed"
        assert task_rows["t-blocked"] == "cancelled"
