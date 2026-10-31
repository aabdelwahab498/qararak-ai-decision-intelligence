import asyncio
import time
import pytest
from typing import Dict, List, Optional

from app.agents.contract import (
    AgentLimits,
    AgentManifest,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)
from app.agents.dispatcher import AgentDispatcher, default_agent_dispatcher
from app.agents.registry import AgentRegistry, default_agent_registry
from app.orchestration.contract import (
    TaskAssignment,
    TaskDependency,
    TaskResult,
    WorkflowExecution,
    WorkflowExecutionResult,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter
from app.orchestration.exceptions import UnsupportedAgentError
from app.orchestration.runner import InMemoryWorkflowRunner


# =====================================================================
# SYNTHETIC TEST AGENTS
# =====================================================================

class FastResearchAgent(BaseAgent):
    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id="fast-research-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="evidence",
            name="Fast Research Agent",
            description="Synthetic agent returning immediately.",
            supported_task_types=["extract_evidence", "synthesize_evidence"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self.manifest.id,
            agent_version=self.manifest.implementation_version,
            status="succeeded",
            data={"articles_found": 3, "topic": request.parameters.get("topic", "general")},
        )


class DelayedAgent(BaseAgent):
    """Synthetic agent with a controlled async delay for testing concurrency."""
    def __init__(self, delay_seconds: float = 0.1):
        self._delay = delay_seconds

    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id="delayed-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="risk",
            name="Delayed Agent",
            description="Simulates concurrent async latency.",
            supported_task_types=["evaluate_risk"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        await asyncio.sleep(self._delay)
        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self.manifest.id,
            agent_version=self.manifest.implementation_version,
            status="succeeded",
            data={"delayed_risk_score": 0.25},
        )


class FailingAgent(BaseAgent):
    """Synthetic agent simulating an unhandled internal exception."""
    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id="failing-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="risk",
            name="Failing Agent",
            description="Throws internal execution error.",
            supported_task_types=["failing_task"],
            limits=AgentLimits(default_timeout_seconds=5.0, max_timeout_seconds=10.0),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        raise RuntimeError("Simulated compute failure in external model service.")


class TimeoutAgent(BaseAgent):
    """Synthetic agent that sleeps past its strict timeout."""
    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id="timeout-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="risk",
            name="Timeout Agent",
            description="Exceeds timeout limits.",
            supported_task_types=["hung_task"],
            limits=AgentLimits(default_timeout_seconds=0.1, max_timeout_seconds=0.2),
        )

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        await asyncio.sleep(1.0)
        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self.manifest.id,
            agent_version=self.manifest.implementation_version,
            status="succeeded",
        )


@pytest.fixture
def slice2_fixture():
    """Sets up an isolated registry, dispatcher, adapter, and runner for Slice 2."""
    reg = AgentRegistry()
    reg.register(FastResearchAgent())
    reg.register(DelayedAgent(delay_seconds=0.08))
    reg.register(FailingAgent())
    reg.register(TimeoutAgent())

    dispatcher = AgentDispatcher(registry=reg)
    adapter = OrchestratorDispatchAdapter(dispatcher=dispatcher)
    runner = InMemoryWorkflowRunner(dispatch_adapter=adapter, registry=reg, max_concurrency=4)

    return {
        "registry": reg,
        "dispatcher": dispatcher,
        "adapter": adapter,
        "runner": runner,
    }


# =====================================================================
# 1. SUCCESSFUL SINGLE-AGENT DISPATCH
# =====================================================================

@pytest.mark.asyncio
async def test_successful_single_agent_dispatch(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task = WorkflowTask(
        task_id="task-single-01",
        agent_id="fast-research-agent",
        task_type="extract_evidence",
        parameters={"topic": "Macroeconomics"},
    )

    execution = WorkflowExecution(
        execution_id="exec-single-01",
        correlation_id="corr-single-01",
        tasks=[task],
    )

    result: WorkflowExecutionResult = await runner.run(execution)

    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert result.execution_id == "exec-single-01"
    assert result.correlation_id == "corr-single-01"
    assert len(result.tasks) == 1
    assert result.tasks[0].status == WorkflowTaskStatus.SUCCEEDED

    task_res = result.results["task-single-01"]
    assert task_res.status == WorkflowTaskStatus.SUCCEEDED
    assert task_res.response is not None
    assert task_res.response.data["articles_found"] == 3
    assert task_res.response.data["topic"] == "Macroeconomics"
    assert task_res.error is None


# =====================================================================
# 2. TWO INDEPENDENT TASKS EXECUTING CONCURRENTLY
# =====================================================================

@pytest.mark.asyncio
async def test_two_independent_tasks_executing_concurrently(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task_a = WorkflowTask(
        task_id="task-delayed-a",
        agent_id="delayed-agent",
        task_type="evaluate_risk",
    )
    task_b = WorkflowTask(
        task_id="task-delayed-b",
        agent_id="delayed-agent",
        task_type="evaluate_risk",
    )

    execution = WorkflowExecution(
        execution_id="exec-concurrent-01",
        correlation_id="corr-conc-01",
        tasks=[task_a, task_b],
    )

    t0 = time.perf_counter()
    result = await runner.run(execution)
    elapsed = time.perf_counter() - t0

    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert len(result.results) == 2
    assert result.results["task-delayed-a"].status == WorkflowTaskStatus.SUCCEEDED
    assert result.results["task-delayed-b"].status == WorkflowTaskStatus.SUCCEEDED
    # Each task delays 0.08s. If serial, it would take >= 0.16s. Concurrently, it takes < 0.15s.
    assert elapsed < 0.15, f"Expected concurrent execution under 0.15s, got {elapsed:.3f}s"


# =====================================================================
# 3. DEPENDENT TASK EXECUTING ONLY AFTER PREREQUISITE SUCCEEDS
# =====================================================================

@pytest.mark.asyncio
async def test_dependent_task_executes_after_prerequisite(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task_1 = WorkflowTask(
        task_id="task-step-1",
        agent_id="delayed-agent",
        task_type="evaluate_risk",
    )
    task_2 = WorkflowTask(
        task_id="task-step-2",
        agent_id="fast-research-agent",
        task_type="extract_evidence",
        dependencies=["task-step-1"],
    )

    execution = WorkflowExecution(
        execution_id="exec-dep-01",
        correlation_id="corr-dep-01",
        tasks=[task_1, task_2],
    )

    result = await runner.run(execution)

    assert result.status == WorkflowExecutionStatus.COMPLETED
    t1_res = result.results["task-step-1"]
    t2_res = result.results["task-step-2"]

    assert t1_res.status == WorkflowTaskStatus.SUCCEEDED
    assert t2_res.status == WorkflowTaskStatus.SUCCEEDED
    # Completion time of prerequisite must be less than or equal to downstream completion
    assert t1_res.completed_at <= t2_res.completed_at

    # Check execution log for deterministic state sequence
    log_text = " ".join(result.execution_log)
    assert log_text.find("Task 'task-step-1' completed") < log_text.find("Task 'task-step-2' assigned")


# =====================================================================
# 4. FAILURE PREVENTING UNSAFE DOWNSTREAM EXECUTION
# =====================================================================

@pytest.mark.asyncio
async def test_failure_prevents_unsafe_downstream_execution(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task_failing = WorkflowTask(
        task_id="task-will-fail",
        agent_id="failing-agent",
        task_type="failing_task",
    )
    task_downstream = WorkflowTask(
        task_id="task-blocked-downstream",
        agent_id="fast-research-agent",
        task_type="extract_evidence",
        dependencies=["task-will-fail"],
    )

    execution = WorkflowExecution(
        execution_id="exec-fail-01",
        correlation_id="corr-fail-01",
        tasks=[task_failing, task_downstream],
    )

    result = await runner.run(execution)

    assert result.status == WorkflowExecutionStatus.FAILED
    assert result.results["task-will-fail"].status == WorkflowTaskStatus.FAILED
    assert result.results["task-blocked-downstream"].status == WorkflowTaskStatus.CANCELLED
    assert "Prerequisite task 'task-will-fail' failed" in result.results["task-blocked-downstream"].error


# =====================================================================
# 5. MISSING OR UNSUPPORTED AGENT REJECTION
# =====================================================================

@pytest.mark.asyncio
async def test_missing_agent_rejection(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task_bad = WorkflowTask(
        task_id="task-bad-agent",
        agent_id="non-existent-agent",
        task_type="extract_evidence",
    )

    execution = WorkflowExecution(
        execution_id="exec-bad-01",
        correlation_id="corr-bad-01",
        tasks=[task_bad],
    )

    with pytest.raises(UnsupportedAgentError) as exc_info:
        await runner.run(execution)

    assert exc_info.value.code == "UNSUPPORTED_AGENT"
    assert exc_info.value.details["agentId"] == "non-existent-agent"


# =====================================================================
# 6. TIMEOUT HANDLING
# =====================================================================

@pytest.mark.asyncio
async def test_timeout_handling(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task_timeout = WorkflowTask(
        task_id="task-hung",
        agent_id="timeout-agent",
        task_type="hung_task",
    )

    execution = WorkflowExecution(
        execution_id="exec-timeout-01",
        correlation_id="corr-time-01",
        tasks=[task_timeout],
    )

    result = await runner.run(execution)

    assert result.status == WorkflowExecutionStatus.FAILED
    hung_res = result.results["task-hung"]
    assert hung_res.status == WorkflowTaskStatus.FAILED
    assert "AGENT_TIMEOUT" in hung_res.error


# =====================================================================
# 7. CORRECT TASKRESULT CONSTRUCTION
# =====================================================================

@pytest.mark.asyncio
async def test_correct_task_result_construction(slice2_fixture):
    adapter: OrchestratorDispatchAdapter = slice2_fixture["adapter"]

    task = WorkflowTask(
        task_id="task-construct-01",
        agent_id="fast-research-agent",
        task_type="extract_evidence",
        parameters={"topic": "Quantum Computing"},
    )
    assignment = TaskAssignment(
        assignment_id="asg-const-01",
        execution_id="exec-const-01",
        task_id="task-construct-01",
        agent_id="fast-research-agent",
        correlation_id="corr-const-01",
        step_order=1,
        request=AgentTaskRequest(
            task_type="extract_evidence",
            context={
                "correlationId": "corr-const-01",
                "taskId": "task-construct-01",
                "triggeredByUserId": "analyst-alice",
            },
            parameters={"topic": "Quantum Computing"},
        ),
    )

    res: TaskResult = await adapter.dispatch_assignment(assignment)

    assert res.task_id == "task-construct-01"
    assert res.execution_id == "exec-const-01"
    assert res.agent_id == "fast-research-agent"
    assert res.correlation_id == "corr-const-01"
    assert res.status == WorkflowTaskStatus.SUCCEEDED
    assert res.response is not None
    assert res.response.data["topic"] == "Quantum Computing"
    assert res.error is None
    assert res.completed_at is not None


# =====================================================================
# 8. PRESERVATION OF CORRELATION AND EXECUTION IDS
# =====================================================================

@pytest.mark.asyncio
async def test_preservation_of_correlation_and_execution_ids(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task = WorkflowTask(
        task_id="task-id-preservation",
        agent_id="fast-research-agent",
        task_type="extract_evidence",
    )

    execution = WorkflowExecution(
        execution_id="exec-trace-unique-789",
        correlation_id="corr-trace-unique-456",
        tasks=[task],
    )

    res = await runner.run(execution)

    assert res.execution_id == "exec-trace-unique-789"
    assert res.correlation_id == "corr-trace-unique-456"
    assert res.results["task-id-preservation"].execution_id == "exec-trace-unique-789"
    assert res.results["task-id-preservation"].correlation_id == "corr-trace-unique-456"


# =====================================================================
# 9. DETERMINISTIC RESULT ORDERING
# =====================================================================

@pytest.mark.asyncio
async def test_deterministic_result_ordering(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    # task_z finishes faster than task_a, but topological ordering must sort alphabetically at depth 0
    task_z = WorkflowTask(task_id="task-z", agent_id="fast-research-agent", task_type="extract_evidence")
    task_a = WorkflowTask(task_id="task-a", agent_id="delayed-agent", task_type="evaluate_risk")
    task_m = WorkflowTask(task_id="task-m", agent_id="fast-research-agent", task_type="synthesize_evidence", dependencies=["task-z"])

    execution = WorkflowExecution(
        execution_id="exec-order-01",
        correlation_id="corr-order-01",
        tasks=[task_z, task_a, task_m],
    )

    result = await runner.run(execution)

    # Topological order: depth 0 (task-a, task-z), depth 1 (task-m)
    task_order = [t.task_id for t in result.tasks]
    assert task_order == ["task-a", "task-z", "task-m"]


# =====================================================================
# 10. PREVENTION OF DUPLICATE TASK DISPATCH
# =====================================================================

@pytest.mark.asyncio
async def test_prevention_of_duplicate_task_dispatch(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task = WorkflowTask(
        task_id="task-dedup-01",
        agent_id="fast-research-agent",
        task_type="extract_evidence",
    )

    execution = WorkflowExecution(
        execution_id="exec-dedup-01",
        correlation_id="corr-dedup-01",
        tasks=[task],
    )

    result = await runner.run(execution)

    # Check execution log contains only one assignment and one RUNNING entry
    assigned_count = sum(1 for line in result.execution_log if "Task 'task-dedup-01' assigned" in line)
    running_count = sum(1 for line in result.execution_log if "Task 'task-dedup-01' started execution" in line)

    assert assigned_count == 1
    assert running_count == 1


# =====================================================================
# 11. VALID TASK LIFECYCLE TRANSITIONS
# =====================================================================

@pytest.mark.asyncio
async def test_valid_task_lifecycle_transitions(slice2_fixture):
    runner: InMemoryWorkflowRunner = slice2_fixture["runner"]

    task = WorkflowTask(
        task_id="task-lifecycle-trace",
        agent_id="fast-research-agent",
        task_type="extract_evidence",
        status=WorkflowTaskStatus.PENDING,
    )

    execution = WorkflowExecution(
        execution_id="exec-life-01",
        correlation_id="corr-life-01",
        tasks=[task],
    )

    result = await runner.run(execution)

    # In execution log, verify progression
    log_joined = " \n ".join(result.execution_log)
    assert "assigned to agent" in log_joined
    assert "started execution (RUNNING)" in log_joined
    assert "completed with status 'succeeded'" in log_joined
    assert task.status == WorkflowTaskStatus.SUCCEEDED


# =====================================================================
# 12. COMPATIBILITY WITH EXISTING AGENT DISPATCHER & REAL AGENTS
# =====================================================================

@pytest.mark.asyncio
async def test_compatibility_with_default_agent_dispatcher():
    """Verifies that the runner and adapter work directly with default_agent_dispatcher."""
    adapter = OrchestratorDispatchAdapter(dispatcher=default_agent_dispatcher)
    runner = InMemoryWorkflowRunner(
        dispatch_adapter=adapter,
        registry=default_agent_registry,
        max_concurrency=2,
    )

    task = WorkflowTask(
        task_id="task-real-evidence",
        agent_id="evidence-retrieval-agent",
        task_type="extract_evidence",
        parameters={"query": "Autonomous Multi-Agent Architecture"},
    )

    execution = WorkflowExecution(
        execution_id="exec-real-01",
        correlation_id="corr-real-01",
        tasks=[task],
        metadata={"analysis_id": "an-real-101", "triggered_by_user_id": "usr-test-alice"},
    )

    result = await runner.run(execution)

    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert result.results["task-real-evidence"].status == WorkflowTaskStatus.SUCCEEDED
    assert len(result.results["task-real-evidence"].response.evidence_findings) > 0
