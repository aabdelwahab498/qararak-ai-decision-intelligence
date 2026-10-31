from collections import defaultdict, deque
from typing import Dict, List, Optional, Set
from app.agents.contract import AgentExecutionContext, AgentTaskRequest
from app.agents.registry import AgentRegistry
from app.orchestration.contract import (
    TaskAssignment,
    VALID_TASK_TRANSITIONS,
    WorkflowExecution,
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


def validate_task_dependencies(
    tasks: List[WorkflowTask],
    registry: Optional[AgentRegistry] = None,
) -> None:
    """
    Deterministically validates task graph integrity and agent capability readiness.
    Checks for:
    1. Duplicate task IDs.
    2. Self-dependencies.
    3. Missing dependencies.
    4. Circular dependencies.
    5. Unsupported agent IDs or unsupported task types (if registry provided).
    """
    # 1. Duplicate task IDs check
    seen_ids: Set[str] = set()
    for task in tasks:
        if task.task_id in seen_ids:
            raise DuplicateTaskIdError(task_id=task.task_id)
        seen_ids.add(task.task_id)

    task_map: Dict[str, WorkflowTask] = {t.task_id: t for t in tasks}

    # 2. Self-dependencies and Missing dependencies
    for task in tasks:
        for dep in task.dependencies:
            if dep.task_id == task.task_id:
                raise SelfDependencyError(task_id=task.task_id)
            if dep.task_id not in task_map:
                raise MissingDependencyError(
                    task_id=task.task_id,
                    missing_dependency=dep.task_id,
                )

    # 3. Circular dependencies check (3-color DFS)
    # Adjacency: task depends on dep.task_id -> dep must precede task (dep -> task)
    adj: Dict[str, List[str]] = {t.task_id: [] for t in tasks}
    for task in tasks:
        for dep in task.dependencies:
            adj[dep.task_id].append(task.task_id)

    # Sort adjacency lists for deterministic traversal
    for node in adj:
        adj[node].sort()

    # 0 = WHITE (unvisited), 1 = GRAY (visiting), 2 = BLACK (finished)
    color: Dict[str, int] = {t.task_id: 0 for t in tasks}
    path: List[str] = []

    def dfs(node: str) -> None:
        color[node] = 1
        path.append(node)

        for neighbor in adj[node]:
            if color[neighbor] == 1:
                # Cycle detected
                cycle_start_idx = path.index(neighbor)
                cycle = path[cycle_start_idx:] + [neighbor]
                raise CircularDependencyError(cycle=cycle)
            elif color[neighbor] == 0:
                dfs(neighbor)

        path.pop()
        color[node] = 2

    # Deterministic node visitation order
    for node in sorted(task_map.keys()):
        if color[node] == 0:
            dfs(node)

    # 4. Agent capability validation via AgentRegistry
    if registry is not None:
        for task in sorted(tasks, key=lambda t: t.task_id):
            if not registry.is_registered(task.agent_id):
                raise UnsupportedAgentError(
                    task_id=task.task_id,
                    agent_id=task.agent_id,
                    task_type=task.task_type,
                    reason=f"Agent '{task.agent_id}' requested by task '{task.task_id}' is not registered.",
                )

            agent = registry.get(task.agent_id)
            if agent is not None and task.task_type not in agent.manifest.supported_task_types:
                raise UnsupportedAgentError(
                    task_id=task.task_id,
                    agent_id=task.agent_id,
                    task_type=task.task_type,
                    reason=(
                        f"Agent '{task.agent_id}' does not support task type '{task.task_type}'. "
                        f"Supported task types: {agent.manifest.supported_task_types}"
                    ),
                )


def validate_task_transition(
    current_status: WorkflowTaskStatus,
    target_status: WorkflowTaskStatus,
    task_id: Optional[str] = None,
) -> None:
    """
    Validates whether a task status transition is permitted according to
    the deterministic lifecycle state machine.
    """
    allowed_targets = VALID_TASK_TRANSITIONS.get(current_status, set())
    if target_status not in allowed_targets:
        raise InvalidTaskTransitionError(
            current_status=current_status,
            target_status=target_status,
            task_id=task_id,
        )


def transition_task_status(
    task: WorkflowTask,
    new_status: WorkflowTaskStatus,
) -> WorkflowTask:
    """
    Deterministically transitions a task's status after validating the transition rule.
    Mutates task status and returns the task.
    """
    validate_task_transition(
        current_status=task.status,
        target_status=new_status,
        task_id=task.task_id,
    )
    task.status = new_status
    return task


def get_eligible_tasks(tasks: List[WorkflowTask]) -> List[WorkflowTask]:
    """
    Identifies all tasks currently eligible for execution.
    A task is eligible if:
    1. Its status is PENDING or READY.
    2. All declared dependencies are satisfied (dependency task status == required_status, default SUCCEEDED).
    Returns eligible tasks sorted deterministically by task_id.
    """
    task_map: Dict[str, WorkflowTask] = {t.task_id: t for t in tasks}
    eligible: List[WorkflowTask] = []

    for task in tasks:
        if task.status not in (WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY):
            continue

        dependencies_satisfied = True
        for dep in task.dependencies:
            dep_task = task_map.get(dep.task_id)
            if dep_task is None or dep_task.status != dep.required_status:
                dependencies_satisfied = False
                break

        if dependencies_satisfied:
            eligible.append(task)

    return sorted(eligible, key=lambda t: t.task_id)


def get_parallel_ready_tasks(tasks: List[WorkflowTask]) -> List[WorkflowTask]:
    """
    Alias for get_eligible_tasks to explicitly convey parallel readiness detection.
    """
    return get_eligible_tasks(tasks)


def compute_task_depths(tasks: List[WorkflowTask]) -> Dict[str, int]:
    """
    Calculates the longest path depth from root for each task in the DAG.
    Depth 0 indicates root tasks with no dependencies.
    """
    task_map: Dict[str, WorkflowTask] = {t.task_id: t for t in tasks}
    depths: Dict[str, int] = {}

    def get_depth(task_id: str) -> int:
        if task_id in depths:
            return depths[task_id]
        task = task_map[task_id]
        if not task.dependencies:
            depths[task_id] = 0
            return 0
        max_parent_depth = max(get_depth(dep.task_id) for dep in task.dependencies)
        depths[task_id] = max_parent_depth + 1
        return depths[task_id]

    for task in tasks:
        get_depth(task.task_id)

    return depths


def topological_sort_tasks(tasks: List[WorkflowTask]) -> List[WorkflowTask]:
    """
    Performs a deterministic topological sort of all tasks in the DAG.
    Ties between independent tasks at the same level are resolved alphabetically by task_id.
    """
    if not tasks:
        return []

    depths = compute_task_depths(tasks)
    # Sort primarily by topological depth, then alphabetically by task_id
    return sorted(tasks, key=lambda t: (depths[t.task_id], t.task_id))


def build_assignment_plan(
    execution: WorkflowExecution,
    registry: AgentRegistry,
) -> List[TaskAssignment]:
    """
    Pure, deterministic planning function.
    1. Validates the workflow task graph and verifies agent capabilities in the registry.
    2. Identifies tasks eligible for execution.
    3. Produces an ordered assignment plan with concrete AgentTaskRequest instances.
    Does NOT execute agents.
    Does NOT mutate external databases or state.
    """
    # Step 1: Validate dependencies and registered agent capabilities
    validate_task_dependencies(tasks=execution.tasks, registry=registry)

    # Step 2: Identify eligible tasks
    eligible_tasks = get_eligible_tasks(execution.tasks)
    if not eligible_tasks:
        return []

    # Step 3: Compute DAG depths for deterministic ordering
    depths = compute_task_depths(execution.tasks)
    ordered_eligible = sorted(
        eligible_tasks,
        key=lambda t: (depths[t.task_id], t.task_id),
    )

    # Step 4: Construct concrete assignments
    assignments: List[TaskAssignment] = []
    for step_idx, task in enumerate(ordered_eligible, start=1):
        context = AgentExecutionContext(
            correlation_id=execution.correlation_id,
            task_id=task.task_id,
            analysis_id=execution.metadata.get("analysis_id"),
            triggered_by_user_id=execution.metadata.get("triggered_by_user_id", "system-orchestrator"),
            deadline_utc=task.parameters.get("deadline_utc") or execution.metadata.get("deadline_utc"),
        )

        task_request = AgentTaskRequest(
            task_type=task.task_type,
            context=context,
            parameters=task.parameters,
            analysis_context=task.parameters.get("analysis_context"),
        )

        assignment = TaskAssignment(
            assignment_id=f"asg-{execution.execution_id}-{task.task_id}",
            execution_id=execution.execution_id,
            task_id=task.task_id,
            agent_id=task.agent_id,
            correlation_id=execution.correlation_id,
            step_order=step_idx,
            request=task_request,
        )
        assignments.append(assignment)

    return assignments
