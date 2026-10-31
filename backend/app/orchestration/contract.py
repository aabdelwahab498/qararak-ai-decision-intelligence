from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Set
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.agents.contract import (
    AgentExecutionContext,
    AgentTaskRequest,
    AgentTaskResponse,
)


class WorkflowExecutionStatus(str, Enum):
    """Lifecycle statuses for a multi-agent workflow execution."""
    PENDING = "pending"
    PLANNING = "planning"
    RUNNING = "running"
    SUSPENDED = "suspended"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class WorkflowTaskStatus(str, Enum):
    """Lifecycle statuses for an individual task within a workflow."""
    PENDING = "pending"
    READY = "ready"
    ASSIGNED = "assigned"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


# Deterministic task status transition graph
VALID_TASK_TRANSITIONS: Dict[WorkflowTaskStatus, Set[WorkflowTaskStatus]] = {
    WorkflowTaskStatus.PENDING: {
        WorkflowTaskStatus.READY,
        WorkflowTaskStatus.ASSIGNED,
        WorkflowTaskStatus.CANCELLED,
    },
    WorkflowTaskStatus.READY: {
        WorkflowTaskStatus.ASSIGNED,
        WorkflowTaskStatus.CANCELLED,
    },
    WorkflowTaskStatus.ASSIGNED: {
        WorkflowTaskStatus.RUNNING,
        WorkflowTaskStatus.READY,
        WorkflowTaskStatus.FAILED,
        WorkflowTaskStatus.CANCELLED,
    },
    WorkflowTaskStatus.RUNNING: {
        WorkflowTaskStatus.SUCCEEDED,
        WorkflowTaskStatus.FAILED,
        WorkflowTaskStatus.CANCELLED,
    },
    WorkflowTaskStatus.SUCCEEDED: set(),
    WorkflowTaskStatus.FAILED: set(),
    WorkflowTaskStatus.CANCELLED: set(),
}


class TaskDependency(BaseModel):
    """Explicit dependency declaration between workflow tasks."""
    model_config = ConfigDict(populate_by_name=True)

    task_id: str = Field(description="Unique task identifier that must be satisfied", alias="taskId")
    required_status: WorkflowTaskStatus = Field(
        default=WorkflowTaskStatus.SUCCEEDED,
        description="Required status of the dependency before target task is eligible",
        alias="requiredStatus",
    )


class TaskResult(BaseModel):
    """Structured result recorded upon agent task completion or failure."""
    model_config = ConfigDict(populate_by_name=True)

    task_id: str = Field(description="Identifier of the completed task", alias="taskId")
    execution_id: str = Field(description="Workflow execution ID", alias="executionId")
    agent_id: str = Field(description="Agent identifier that produced the result", alias="agentId")
    correlation_id: Optional[str] = Field(default=None, description="Correlation ID for distributed tracing", alias="correlationId")
    status: WorkflowTaskStatus = Field(description="Terminal status of the task")
    response: Optional[AgentTaskResponse] = Field(
        default=None,
        description="Standardized agent task response from app.agents.contract",
    )
    error: Optional[str] = Field(default=None, description="Error message if execution failed")
    completed_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        alias="completedAt",
    )


class WorkflowTask(BaseModel):
    """Individual unit of work assigned to a registered agent in a workflow."""
    model_config = ConfigDict(populate_by_name=True)

    task_id: str = Field(description="Unique task identifier within the workflow", alias="taskId")
    agent_id: str = Field(description="Identifier of the target registered agent", alias="agentId")
    task_type: str = Field(description="Declared task type supported by the agent", alias="taskType")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Input parameters for the agent")
    status: WorkflowTaskStatus = Field(default=WorkflowTaskStatus.PENDING, description="Current task lifecycle status")
    dependencies: List[TaskDependency] = Field(
        default_factory=list,
        description="Dependencies that must be satisfied before this task is eligible",
    )
    result: Optional[TaskResult] = Field(default=None, description="Execution result when finished")

    @field_validator("dependencies", mode="before")
    @classmethod
    def coerce_dependencies(cls, v: Any) -> Any:
        """Allows passing list of strings or TaskDependency objects seamlessly."""
        if isinstance(v, list):
            coerced = []
            for item in v:
                if isinstance(item, str):
                    coerced.append(TaskDependency(task_id=item))
                elif isinstance(item, dict):
                    coerced.append(TaskDependency(**item))
                else:
                    coerced.append(item)
            return coerced
        return v


class TaskAssignment(BaseModel):
    """Deterministic work assignment dispatched to an agent for an eligible task."""
    model_config = ConfigDict(populate_by_name=True)

    assignment_id: str = Field(description="Stable assignment identifier", alias="assignmentId")
    execution_id: str = Field(description="Workflow execution ID", alias="executionId")
    task_id: str = Field(description="Task identifier being assigned", alias="taskId")
    agent_id: str = Field(description="Registered agent assigned to execute the task", alias="agentId")
    correlation_id: str = Field(description="Correlation ID for distributed tracing", alias="correlationId")
    step_order: int = Field(default=0, description="Topological execution sequence order", alias="stepOrder")
    request: AgentTaskRequest = Field(
        description="Concrete agent request conforming to app.agents.contract.AgentTaskRequest"
    )
    assigned_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        alias="assignedAt",
    )


class WorkflowExecution(BaseModel):
    """Top-level multi-agent workflow execution entity."""
    model_config = ConfigDict(populate_by_name=True)

    execution_id: str = Field(description="Stable workflow execution identifier", alias="executionId")
    workflow_version: str = Field(default="1.0.0", description="Workflow schema version", alias="workflowVersion")
    correlation_id: str = Field(description="Distributed trace correlation ID", alias="correlationId")
    status: WorkflowExecutionStatus = Field(
        default=WorkflowExecutionStatus.PENDING,
        description="Overall workflow execution status",
    )
    tasks: List[WorkflowTask] = Field(default_factory=list, description="Ordered tasks defining the workflow DAG")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Execution-level metadata and context")
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        alias="createdAt",
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        alias="updatedAt",
    )


class WorkflowExecutionResult(BaseModel):
    """Aggregate result of an in-memory workflow run."""
    model_config = ConfigDict(populate_by_name=True)

    execution_id: str = Field(description="Workflow execution ID", alias="executionId")
    workflow_version: str = Field(default="1.0.0", description="Workflow schema version", alias="workflowVersion")
    correlation_id: str = Field(description="Distributed trace correlation ID", alias="correlationId")
    status: WorkflowExecutionStatus = Field(description="Final execution outcome status")
    tasks: List[WorkflowTask] = Field(default_factory=list, description="All tasks with their final status and results")
    results: Dict[str, TaskResult] = Field(default_factory=dict, description="Completed task results keyed by taskId")
    completed_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        alias="completedAt",
    )
    execution_log: List[str] = Field(
        default_factory=list,
        description="Ordered timeline trace of execution steps",
        alias="executionLog",
    )

