"""
Central Multi-Agent Orchestrator Foundation Slice (ADR-009).
Provides typed workflow contracts, deterministic dependency validation,
and pure agent assignment planning.
"""

from app.orchestration.contract import (
    TaskAssignment,
    TaskDependency,
    TaskResult,
    VALID_TASK_TRANSITIONS,
    WorkflowExecution,
    WorkflowExecutionResult,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter
from app.orchestration.exceptions import (
    CircularDependencyError,
    DuplicateTaskIdError,
    IdempotencyPayloadMismatchError,
    InvalidTaskTransitionError,
    MissingDependencyError,
    SelfDependencyError,
    StaleTaskStateError,
    UnsupportedAgentError,
    WorkflowValidationError,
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
from app.orchestration.repository import (
    WorkflowExecutionRepository,
    compute_payload_fingerprint,
)
from app.orchestration.runner import DurableWorkflowRunner, InMemoryWorkflowRunner
from app.orchestration.lifecycle import (
    AnalysisLifecycleOrchestrator,
    LifecycleExecutionResult,
    get_lifecycle_orchestrator,
)

__all__ = [
    # Contracts
    "WorkflowExecution",
    "WorkflowExecutionResult",
    "WorkflowExecutionStatus",
    "WorkflowTask",
    "WorkflowTaskStatus",
    "TaskDependency",
    "TaskAssignment",
    "TaskResult",
    "VALID_TASK_TRANSITIONS",
    # Exceptions
    "WorkflowValidationError",
    "DuplicateTaskIdError",
    "MissingDependencyError",
    "SelfDependencyError",
    "CircularDependencyError",
    "UnsupportedAgentError",
    "InvalidTaskTransitionError",
    "StaleTaskStateError",
    "IdempotencyPayloadMismatchError",
    # Planner
    "validate_task_dependencies",
    "validate_task_transition",
    "transition_task_status",
    "get_eligible_tasks",
    "get_parallel_ready_tasks",
    "compute_task_depths",
    "topological_sort_tasks",
    "build_assignment_plan",
    # Adapter, Runner & Repository
    "OrchestratorDispatchAdapter",
    "InMemoryWorkflowRunner",
    "DurableWorkflowRunner",
    "WorkflowExecutionRepository",
    "compute_payload_fingerprint",
    # Lifecycle Orchestration
    "AnalysisLifecycleOrchestrator",
    "LifecycleExecutionResult",
    "get_lifecycle_orchestrator",
]


