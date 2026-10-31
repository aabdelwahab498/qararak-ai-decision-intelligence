import pytest
from datetime import datetime, timezone
from typing import List

from app.agents.contract import (
    AgentLimits,
    AgentManifest,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)
from app.agents.registry import AgentRegistry
from app.orchestration.contract import (
    TaskAssignment,
    TaskDependency,
    TaskResult,
    VALID_TASK_TRANSITIONS,
    WorkflowExecution,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.exceptions import (
    CircularDependencyError,
    DuplicateTaskIdError,
    InvalidTaskTransitionError,
    MissingDependencyError,
    SelfDependencyError,
    UnsupportedAgentError,
)
from app.orchestration.planner import (
    build_assignment_plan,
    compute_task_depths,
    get_eligible_tasks,
    get_parallel_ready_tasks,
    topological_sort_tasks,
    transition_task_status,
    validate_task_dependencies,
    validate_task_transition,
)


# =====================================================================
# SYNTHETIC TEST AGENTS
# =====================================================================

class MockResearchAgent(BaseAgent):
    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id="mock-research-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="evidence",
            name="Mock Research Agent",
            description="Extracts mock evidence.",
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
            data={"summary": "Mock findings gathered."},
        )


class MockRiskAgent(BaseAgent):
    @property
    def manifest(self) -> AgentManifest:
        return AgentManifest(
            id="mock-risk-agent",
            contract_version="1.0.0",
            implementation_version="1.0.0",
            category="risk",
            name="Mock Risk Agent",
            description="Evaluates decision risks.",
            supported_task_types=["evaluate_risk", "calculate_exposure"],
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
            data={"risk_score": 0.42},
        )


@pytest.fixture
def isolated_registry() -> AgentRegistry:
    """Provides a fresh, isolated AgentRegistry populated with synthetic test agents."""
    reg = AgentRegistry()
    reg.register(MockResearchAgent())
    reg.register(MockRiskAgent())
    return reg


# =====================================================================
# 1. VALID WORKFLOW GRAPH & ASSIGNMENT PLANNING
# =====================================================================

def test_valid_workflow_linear_plan(isolated_registry: AgentRegistry):
    """Verifies that a valid linear DAG generates a deterministic assignment plan for root tasks."""
    tasks = [
        WorkflowTask(
            task_id="task-1-evidence",
            agent_id="mock-research-agent",
            task_type="extract_evidence",
            parameters={"query": "Fintech regulations"},
        ),
        WorkflowTask(
            task_id="task-2-risk",
            agent_id="mock-risk-agent",
            task_type="evaluate_risk",
            dependencies=[TaskDependency(task_id="task-1-evidence")],
        ),
    ]

    execution = WorkflowExecution(
        execution_id="wf-exec-001",
        workflow_version="1.0.0",
        correlation_id="corr-trace-123",
        status=WorkflowExecutionStatus.PENDING,
        tasks=tasks,
        metadata={"analysis_id": "an-4001", "triggered_by_user_id": "analyst-alice"},
    )

    assignments = build_assignment_plan(execution, isolated_registry)

    # Only task-1-evidence should be assigned initially since task-2-risk depends on it
    assert len(assignments) == 1
    asg = assignments[0]
    assert asg.assignment_id == "asg-wf-exec-001-task-1-evidence"
    assert asg.execution_id == "wf-exec-001"
    assert asg.task_id == "task-1-evidence"
    assert asg.agent_id == "mock-research-agent"
    assert asg.correlation_id == "corr-trace-123"
    assert asg.step_order == 1
    assert asg.request.task_type == "extract_evidence"
    assert asg.request.context.task_id == "task-1-evidence"
    assert asg.request.context.analysis_id == "an-4001"
    assert asg.request.context.triggered_by_user_id == "analyst-alice"


# =====================================================================
# 2. PARALLEL-READY TASK DETECTION
# =====================================================================

def test_parallel_ready_multiple_roots(isolated_registry: AgentRegistry):
    """Verifies detection of multiple parallel-ready tasks with zero dependencies."""
    tasks = [
        WorkflowTask(
            task_id="task-b-risk",
            agent_id="mock-risk-agent",
            task_type="evaluate_risk",
        ),
        WorkflowTask(
            task_id="task-a-research",
            agent_id="mock-research-agent",
            task_type="extract_evidence",
        ),
    ]

    execution = WorkflowExecution(
        execution_id="wf-exec-parallel",
        correlation_id="corr-par-01",
        tasks=tasks,
    )

    ready_tasks = get_parallel_ready_tasks(tasks)
    assert len(ready_tasks) == 2
    # Deterministic alphabetical ordering by task_id
    assert ready_tasks[0].task_id == "task-a-research"
    assert ready_tasks[1].task_id == "task-b-risk"

    assignments = build_assignment_plan(execution, isolated_registry)
    assert len(assignments) == 2
    assert assignments[0].task_id == "task-a-research"
    assert assignments[0].step_order == 1
    assert assignments[1].task_id == "task-b-risk"
    assert assignments[1].step_order == 2


def test_parallel_ready_after_dependency_completion(isolated_registry: AgentRegistry):
    """Verifies fan-out: child tasks become parallel-ready once parent succeeds."""
    tasks = [
        WorkflowTask(
            task_id="task-root",
            agent_id="mock-research-agent",
            task_type="extract_evidence",
            status=WorkflowTaskStatus.SUCCEEDED,
        ),
        WorkflowTask(
            task_id="task-child-1",
            agent_id="mock-research-agent",
            task_type="synthesize_evidence",
            dependencies=["task-root"],
            status=WorkflowTaskStatus.PENDING,
        ),
        WorkflowTask(
            task_id="task-child-2",
            agent_id="mock-risk-agent",
            task_type="evaluate_risk",
            dependencies=["task-root"],
            status=WorkflowTaskStatus.PENDING,
        ),
    ]

    ready = get_parallel_ready_tasks(tasks)
    assert len(ready) == 2
    ready_ids = [t.task_id for t in ready]
    assert ready_ids == ["task-child-1", "task-child-2"]


def test_dependency_failed_blocks_downstream():
    """Verifies that if a prerequisite task failed, dependent tasks are not eligible."""
    tasks = [
        WorkflowTask(
            task_id="task-root",
            agent_id="mock-research-agent",
            task_type="extract_evidence",
            status=WorkflowTaskStatus.FAILED,
        ),
        WorkflowTask(
            task_id="task-child",
            agent_id="mock-risk-agent",
            task_type="evaluate_risk",
            dependencies=["task-root"],
            status=WorkflowTaskStatus.PENDING,
        ),
    ]

    ready = get_eligible_tasks(tasks)
    assert len(ready) == 0


# =====================================================================
# 3. DETERMINISTIC TOPOLOGICAL SORTING
# =====================================================================

def test_deterministic_topological_sorting():
    """Verifies that arbitrary task input order produces the exact same deterministic sort."""
    t1 = WorkflowTask(task_id="step-1-fetch", agent_id="mock-research-agent", task_type="extract_evidence")
    t2 = WorkflowTask(task_id="step-2a-risk", agent_id="mock-risk-agent", task_type="evaluate_risk", dependencies=["step-1-fetch"])
    t3 = WorkflowTask(task_id="step-2b-synth", agent_id="mock-research-agent", task_type="synthesize_evidence", dependencies=["step-1-fetch"])
    t4 = WorkflowTask(task_id="step-3-finalize", agent_id="mock-risk-agent", task_type="calculate_exposure", dependencies=["step-2a-risk", "step-2b-synth"])

    # Permutation 1
    sorted_1 = topological_sort_tasks([t4, t2, t1, t3])
    # Permutation 2
    sorted_2 = topological_sort_tasks([t1, t3, t4, t2])

    order_1 = [t.task_id for t in sorted_1]
    order_2 = [t.task_id for t in sorted_2]

    assert order_1 == order_2
    assert order_1 == ["step-1-fetch", "step-2a-risk", "step-2b-synth", "step-3-finalize"]


# =====================================================================
# 4. VALIDATION: DUPLICATE TASK IDS
# =====================================================================

def test_duplicate_task_id_validation():
    """Verifies that duplicate task IDs raise DuplicateTaskIdError."""
    tasks = [
        WorkflowTask(task_id="dup-task", agent_id="mock-research-agent", task_type="extract_evidence"),
        WorkflowTask(task_id="dup-task", agent_id="mock-risk-agent", task_type="evaluate_risk"),
    ]

    with pytest.raises(DuplicateTaskIdError) as exc_info:
        validate_task_dependencies(tasks)

    assert exc_info.value.code == "DUPLICATE_TASK_ID"
    assert exc_info.value.details["taskId"] == "dup-task"


# =====================================================================
# 5. VALIDATION: MISSING DEPENDENCIES
# =====================================================================

def test_missing_dependency_validation():
    """Verifies that referencing a non-existent task raises MissingDependencyError."""
    tasks = [
        WorkflowTask(
            task_id="task-child",
            agent_id="mock-risk-agent",
            task_type="evaluate_risk",
            dependencies=["non-existent-task"],
        )
    ]

    with pytest.raises(MissingDependencyError) as exc_info:
        validate_task_dependencies(tasks)

    assert exc_info.value.code == "MISSING_DEPENDENCY"
    assert exc_info.value.details["taskId"] == "task-child"
    assert exc_info.value.details["missingDependency"] == "non-existent-task"


# =====================================================================
# 6. VALIDATION: SELF DEPENDENCIES
# =====================================================================

def test_self_dependency_validation():
    """Verifies that a task depending on itself raises SelfDependencyError."""
    tasks = [
        WorkflowTask(
            task_id="task-loop",
            agent_id="mock-research-agent",
            task_type="extract_evidence",
            dependencies=["task-loop"],
        )
    ]

    with pytest.raises(SelfDependencyError) as exc_info:
        validate_task_dependencies(tasks)

    assert exc_info.value.code == "SELF_DEPENDENCY"
    assert exc_info.value.details["taskId"] == "task-loop"


# =====================================================================
# 7. VALIDATION: CIRCULAR DEPENDENCIES
# =====================================================================

def test_circular_dependency_2_nodes():
    """Verifies detection of direct circular dependency (A <-> B)."""
    tasks = [
        WorkflowTask(task_id="node-a", agent_id="mock-research-agent", task_type="extract_evidence", dependencies=["node-b"]),
        WorkflowTask(task_id="node-b", agent_id="mock-risk-agent", task_type="evaluate_risk", dependencies=["node-a"]),
    ]

    with pytest.raises(CircularDependencyError) as exc_info:
        validate_task_dependencies(tasks)

    assert exc_info.value.code == "CIRCULAR_DEPENDENCY"
    cycle = exc_info.value.details["cycle"]
    assert len(cycle) >= 3
    assert cycle[0] == cycle[-1]


def test_circular_dependency_3_nodes():
    """Verifies detection of indirect circular dependency (A -> B -> C -> A)."""
    tasks = [
        WorkflowTask(task_id="node-a", agent_id="mock-research-agent", task_type="extract_evidence", dependencies=["node-c"]),
        WorkflowTask(task_id="node-b", agent_id="mock-risk-agent", task_type="evaluate_risk", dependencies=["node-a"]),
        WorkflowTask(task_id="node-c", agent_id="mock-research-agent", task_type="synthesize_evidence", dependencies=["node-b"]),
    ]

    with pytest.raises(CircularDependencyError) as exc_info:
        validate_task_dependencies(tasks)

    assert exc_info.value.code == "CIRCULAR_DEPENDENCY"
    cycle = exc_info.value.details["cycle"]
    assert cycle[0] == cycle[-1]


# =====================================================================
# 8. VALIDATION: UNREGISTERED AGENTS & UNSUPPORTED CAPABILITIES
# =====================================================================

def test_unregistered_agent_validation(isolated_registry: AgentRegistry):
    """Verifies that requesting an unregistered agent ID raises UnsupportedAgentError."""
    tasks = [
        WorkflowTask(
            task_id="task-unknown",
            agent_id="unregistered-ghost-agent",
            task_type="extract_evidence",
        )
    ]

    with pytest.raises(UnsupportedAgentError) as exc_info:
        validate_task_dependencies(tasks, registry=isolated_registry)

    assert exc_info.value.code == "UNSUPPORTED_AGENT"
    assert exc_info.value.details["agentId"] == "unregistered-ghost-agent"


def test_unsupported_task_type_validation(isolated_registry: AgentRegistry):
    """Verifies that requesting an unsupported task type raises UnsupportedAgentError."""
    tasks = [
        WorkflowTask(
            task_id="task-unsupported-type",
            agent_id="mock-research-agent",
            task_type="unsupported_quantum_mining",
        )
    ]

    with pytest.raises(UnsupportedAgentError) as exc_info:
        validate_task_dependencies(tasks, registry=isolated_registry)

    assert exc_info.value.code == "UNSUPPORTED_AGENT"
    assert exc_info.value.details["agentId"] == "mock-research-agent"
    assert exc_info.value.details["taskType"] == "unsupported_quantum_mining"


# =====================================================================
# 9. VALIDATION: TASK STATUS TRANSITIONS
# =====================================================================

def test_valid_task_transitions():
    """Verifies that valid transitions succeed and update task status."""
    task = WorkflowTask(
        task_id="task-lifecycle",
        agent_id="mock-research-agent",
        task_type="extract_evidence",
        status=WorkflowTaskStatus.PENDING,
    )

    # PENDING -> READY
    transition_task_status(task, WorkflowTaskStatus.READY)
    assert task.status == WorkflowTaskStatus.READY

    # READY -> ASSIGNED
    transition_task_status(task, WorkflowTaskStatus.ASSIGNED)
    assert task.status == WorkflowTaskStatus.ASSIGNED

    # ASSIGNED -> RUNNING
    transition_task_status(task, WorkflowTaskStatus.RUNNING)
    assert task.status == WorkflowTaskStatus.RUNNING

    # RUNNING -> SUCCEEDED
    transition_task_status(task, WorkflowTaskStatus.SUCCEEDED)
    assert task.status == WorkflowTaskStatus.SUCCEEDED


def test_invalid_task_transition_from_terminal_state():
    """Verifies that terminal states (SUCCEEDED, FAILED, CANCELLED) reject any outgoing transition."""
    task = WorkflowTask(
        task_id="task-terminal",
        agent_id="mock-research-agent",
        task_type="extract_evidence",
        status=WorkflowTaskStatus.SUCCEEDED,
    )

    with pytest.raises(InvalidTaskTransitionError) as exc_info:
        transition_task_status(task, WorkflowTaskStatus.RUNNING)

    assert exc_info.value.code == "INVALID_TASK_TRANSITION"
    assert exc_info.value.details["currentStatus"] == "succeeded"
    assert exc_info.value.details["targetStatus"] == "running"


def test_invalid_task_transition_skipping_lifecycle():
    """Verifies that invalid jumps (e.g., PENDING directly to SUCCEEDED) are rejected."""
    task = WorkflowTask(
        task_id="task-skip",
        agent_id="mock-research-agent",
        task_type="extract_evidence",
        status=WorkflowTaskStatus.PENDING,
    )

    with pytest.raises(InvalidTaskTransitionError) as exc_info:
        transition_task_status(task, WorkflowTaskStatus.SUCCEEDED)

    assert exc_info.value.code == "INVALID_TASK_TRANSITION"
    assert exc_info.value.details["currentStatus"] == "pending"
    assert exc_info.value.details["targetStatus"] == "succeeded"


# =====================================================================
# 10. TASK RESULT CONTRACT & REUSE OF AGENT CONTRACTS
# =====================================================================

def test_task_result_contract_reuse():
    """Verifies TaskResult can store existing AgentTaskResponse without duplication."""
    response = AgentTaskResponse(
        task_id="task-result-test",
        agent_id="mock-research-agent",
        agent_version="1.0.0",
        status="succeeded",
        data={"citation_count": 5},
    )

    result = TaskResult(
        task_id="task-result-test",
        execution_id="exec-999",
        agent_id="mock-research-agent",
        status=WorkflowTaskStatus.SUCCEEDED,
        response=response,
    )

    assert result.status == WorkflowTaskStatus.SUCCEEDED
    assert result.response is not None
    assert result.response.data["citation_count"] == 5
    assert result.error is None


# =====================================================================
# 11. INTEGRATION WITH REAL PRE-POPULATED AGENT REGISTRY
# =====================================================================

def test_default_agent_registry_evidence_agent_planning():
    """Verifies that the orchestrator planner seamlessly integrates with Phase 1 default_agent_registry."""
    from app.agents.registry import default_agent_registry

    tasks = [
        WorkflowTask(
            task_id="task-evidence-real",
            agent_id="evidence-retrieval-agent",
            task_type="extract_evidence",
            parameters={"query": "Semiconductor supply chain risks"},
        )
    ]

    execution = WorkflowExecution(
        execution_id="exec-prod-flow-01",
        correlation_id="corr-real-001",
        tasks=tasks,
        metadata={"analysis_id": "an-100", "triggered_by_user_id": "usr-test-alice"},
    )

    plan = build_assignment_plan(execution, default_agent_registry)
    assert len(plan) == 1
    assert plan[0].agent_id == "evidence-retrieval-agent"
    assert plan[0].request.task_type == "extract_evidence"
    assert plan[0].request.context.triggered_by_user_id == "usr-test-alice"

