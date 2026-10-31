from datetime import datetime
from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.orchestration.contract import WorkflowTaskStatus, WorkflowExecutionStatus


class TaskDependencySchema(BaseModel):
    """Dependency requirement between workflow tasks."""
    model_config = ConfigDict(populate_by_name=True)

    task_id: str = Field(..., description="Target prerequisite task ID", alias="taskId")
    required_status: str = Field(
        default="succeeded",
        description="Required status of prerequisite task before dependent is eligible",
        alias="requiredStatus",
    )


class WorkflowTaskInputSchema(BaseModel):
    """Specification of an individual task in a workflow submission."""
    model_config = ConfigDict(populate_by_name=True)

    task_id: str = Field(..., min_length=1, max_length=64, description="Unique task identifier", alias="taskId")
    agent_id: str = Field(..., min_length=1, max_length=64, description="Registered agent ID", alias="agentId")
    task_type: str = Field(..., min_length=1, max_length=64, description="Agent task type capability", alias="taskType")
    parameters: Dict[str, Any] = Field(default_factory=dict, description="Task execution parameters")
    dependencies: List[TaskDependencySchema] = Field(
        default_factory=list,
        description="Prerequisite dependencies required before task execution",
    )

    @field_validator("dependencies", mode="before")
    @classmethod
    def normalize_dependencies(cls, v: Any) -> List[Any]:
        if not v:
            return []
        normalized = []
        for item in v:
            if isinstance(item, str):
                normalized.append({"taskId": item, "requiredStatus": "succeeded"})
            elif isinstance(item, dict):
                normalized.append(item)
            elif isinstance(item, TaskDependencySchema):
                normalized.append(item)
            else:
                raise ValueError(f"Invalid dependency representation: {item}")
        return normalized


class SubmitWorkflowRequest(BaseModel):
    """Request payload to submit a validated workflow DAG for durable execution."""
    model_config = ConfigDict(populate_by_name=True)

    execution_id: Optional[str] = Field(
        default=None,
        min_length=3,
        max_length=64,
        description="Optional caller-specified execution ID. Generated if omitted.",
        alias="executionId",
    )
    workflow_version: str = Field(
        default="1.0.0",
        description="Semantic version of the workflow definition",
        alias="workflowVersion",
    )
    correlation_id: Optional[str] = Field(
        default=None,
        description="Optional correlation ID for distributed tracing. Reuses X-Correlation-ID header if omitted.",
        alias="correlationId",
    )
    tasks: List[WorkflowTaskInputSchema] = Field(
        ...,
        min_length=1,
        max_length=20,
        description="List of tasks forming the workflow DAG (bounded to 20 tasks per workflow)",
    )
    max_concurrency: int = Field(
        default=4,
        ge=1,
        le=8,
        description="Maximum concurrent tasks executed simultaneously (bounded 1..8)",
        alias="maxConcurrency",
    )
    timeout_override: Optional[float] = Field(
        default=None,
        ge=1.0,
        le=120.0,
        description="Optional global timeout override in seconds",
        alias="timeoutOverride",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Additional caller metadata associated with the workflow execution",
    )


class WorkflowTaskResponse(BaseModel):
    """Authoritative task status, version, confirmed results, and failure details."""
    model_config = ConfigDict(populate_by_name=True)

    task_id: str = Field(..., alias="taskId")
    agent_id: str = Field(..., alias="agentId")
    task_type: str = Field(..., alias="taskType")
    status: str
    step_order: int = Field(default=0, alias="stepOrder")
    version: int = Field(default=1)
    dependencies: List[Dict[str, str]] = Field(default_factory=list)
    result_status: Optional[str] = Field(default=None, alias="resultStatus")
    result_data: Optional[Dict[str, Any]] = Field(default=None, alias="resultData")
    result_error: Optional[str] = Field(default=None, alias="resultError")
    is_ambiguous_outcome: bool = Field(default=False, alias="isAmbiguousOutcome")
    completed_at: Optional[datetime] = Field(default=None, alias="completedAt")


class WorkflowExecutionResponse(BaseModel):
    """Complete authoritative representation of a durable workflow execution."""
    model_config = ConfigDict(populate_by_name=True)

    execution_id: str = Field(..., alias="executionId")
    workflow_version: str = Field(..., alias="workflowVersion")
    correlation_id: str = Field(..., alias="correlationId")
    status: str
    version: int
    created_at: Optional[datetime] = Field(default=None, alias="createdAt")
    updated_at: Optional[datetime] = Field(default=None, alias="updatedAt")
    owner_id: Optional[str] = Field(default=None, alias="ownerId")
    metadata: Dict[str, Any] = Field(default_factory=dict)
    tasks: List[WorkflowTaskResponse] = Field(default_factory=list)
    execution_log: Optional[List[str]] = Field(default=None, alias="executionLog")


class WorkflowTasksListResponse(BaseModel):
    """Task collection for a specific workflow execution."""
    model_config = ConfigDict(populate_by_name=True)

    execution_id: str = Field(..., alias="executionId")
    tasks: List[WorkflowTaskResponse]
    total: int
