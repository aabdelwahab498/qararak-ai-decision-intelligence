from typing import Any, Dict, List, Optional
from app.core.exceptions import AppException
from app.orchestration.contract import WorkflowTaskStatus


class WorkflowValidationError(AppException):
    """Base exception for workflow validation errors."""
    def __init__(
        self,
        message: str,
        code: str = "WORKFLOW_VALIDATION_ERROR",
        status_code: int = 422,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            message=message,
            code=code,
            status_code=status_code,
            details=details,
        )


class DuplicateTaskIdError(WorkflowValidationError):
    """Raised when multiple tasks declare the same task_id within a workflow."""
    def __init__(self, task_id: str):
        super().__init__(
            message=f"Duplicate task ID detected: '{task_id}'. Task IDs must be unique within a workflow.",
            code="DUPLICATE_TASK_ID",
            details={"taskId": task_id},
        )


class MissingDependencyError(WorkflowValidationError):
    """Raised when a task depends on a task_id that does not exist in the workflow."""
    def __init__(self, task_id: str, missing_dependency: str):
        super().__init__(
            message=f"Task '{task_id}' depends on missing task '{missing_dependency}'.",
            code="MISSING_DEPENDENCY",
            details={"taskId": task_id, "missingDependency": missing_dependency},
        )


class SelfDependencyError(WorkflowValidationError):
    """Raised when a task depends on itself."""
    def __init__(self, task_id: str):
        super().__init__(
            message=f"Task '{task_id}' cannot depend on itself.",
            code="SELF_DEPENDENCY",
            details={"taskId": task_id},
        )


class CircularDependencyError(WorkflowValidationError):
    """Raised when a cycle is detected in the workflow task dependency graph."""
    def __init__(self, cycle: List[str]):
        cycle_str = " -> ".join(cycle)
        super().__init__(
            message=f"Circular dependency detected in workflow: {cycle_str}.",
            code="CIRCULAR_DEPENDENCY",
            details={"cycle": cycle},
        )


class UnsupportedAgentError(WorkflowValidationError):
    """Raised when a task requests an unregistered agent or an unsupported task type."""
    def __init__(
        self,
        task_id: str,
        agent_id: str,
        task_type: Optional[str] = None,
        reason: Optional[str] = None,
    ):
        msg = reason or f"Agent '{agent_id}' requested by task '{task_id}' is not supported."
        details: Dict[str, Any] = {"taskId": task_id, "agentId": agent_id}
        if task_type:
            details["taskType"] = task_type
        super().__init__(
            message=msg,
            code="UNSUPPORTED_AGENT",
            details=details,
        )


class InvalidTaskTransitionError(WorkflowValidationError):
    """Raised when attempting an invalid task status transition."""
    def __init__(
        self,
        current_status: WorkflowTaskStatus,
        target_status: WorkflowTaskStatus,
        task_id: Optional[str] = None,
    ):
        msg = (
            f"Invalid status transition from '{current_status.value}' to '{target_status.value}'"
            + (f" for task '{task_id}'." if task_id else ".")
        )
        super().__init__(
            message=msg,
            code="INVALID_TASK_TRANSITION",
            details={
                "currentStatus": current_status.value,
                "targetStatus": target_status.value,
                "taskId": task_id,
            },
        )


class StaleTaskStateError(WorkflowValidationError):
    """Raised when an optimistic concurrency check fails on task update."""
    def __init__(
        self,
        execution_id: str,
        task_id: str,
        expected_version: int,
        actual_version: Optional[int] = None,
        expected_status: Optional[str] = None,
        actual_status: Optional[str] = None,
    ):
        status_info = f", status '{actual_status}' (expected '{expected_status}')" if actual_status else ""
        super().__init__(
            message=(
                f"Optimistic lock conflict: Task '{task_id}' in execution '{execution_id}' "
                f"has version {actual_version or 'unknown'}{status_info}, expected {expected_version}."
            ),
            code="STALE_TASK_STATE",
            status_code=409,
            details={
                "executionId": execution_id,
                "taskId": task_id,
                "expectedVersion": expected_version,
                "actualVersion": actual_version,
                "expectedStatus": expected_status,
                "actualStatus": actual_status,
            },
        )
        self.execution_id = execution_id
        self.task_id = task_id
        self.expected_version = expected_version
        self.actual_version = actual_version
        self.expected_status = expected_status
        self.actual_status = actual_status


class IdempotencyPayloadMismatchError(WorkflowValidationError):
    """Raised when a repeated transition or task request has conflicting payload."""
    def __init__(
        self,
        execution_id: str,
        task_id: str,
        expected_fingerprint: str,
        actual_fingerprint: str,
    ):
        super().__init__(
            message=(
                f"Idempotency conflict for task '{task_id}' in execution '{execution_id}': "
                f"incoming payload fingerprint does not match previously recorded task parameters."
            ),
            code="IDEMPOTENCY_PAYLOAD_MISMATCH",
            status_code=422,
            details={
                "executionId": execution_id,
                "taskId": task_id,
                "expectedFingerprint": expected_fingerprint,
                "actualFingerprint": actual_fingerprint,
            },
        )


class WorkerFencedError(WorkflowValidationError):
    """Raised when a stale worker whose lease has expired or whose ownership was lost attempts to commit task outcomes."""
    def __init__(
        self,
        execution_id: str,
        worker_id: str,
        current_owner: Optional[str] = None,
        reason: Optional[str] = None,
    ):
        msg = (
            reason
            or f"Fencing violation: Worker '{worker_id}' is not the authorized owner of execution '{execution_id}' "
            f"(current owner: '{current_owner}'). Task outcome rejected."
        )
        super().__init__(
            message=msg,
            code="WORKER_FENCED",
            status_code=409,
            details={
                "executionId": execution_id,
                "workerId": worker_id,
                "currentOwner": current_owner,
            },
        )
        self.execution_id = execution_id
        self.worker_id = worker_id
        self.current_owner = current_owner

