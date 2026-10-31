from typing import Any, Dict, Optional
from app.core.exceptions import AppException


class AgentNotFoundError(AppException):
    def __init__(self, agent_id: str):
        super().__init__(
            message=f"Agent '{agent_id}' is not registered or not available in the Agent Registry.",
            code="AGENT_NOT_FOUND",
            status_code=404,
            details={"agentId": agent_id}
        )


class AgentValidationError(AppException):
    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            code="AGENT_VALIDATION_ERROR",
            status_code=422,
            details=details
        )


class AgentTimeoutError(AppException):
    def __init__(self, agent_id: str, timeout_seconds: float):
        super().__init__(
            message=f"Execution of agent '{agent_id}' timed out after {timeout_seconds:.1f} seconds.",
            code="AGENT_TIMEOUT",
            status_code=504,
            details={"agentId": agent_id, "timeoutSeconds": timeout_seconds}
        )


class AgentExecutionError(AppException):
    def __init__(self, agent_id: str, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=f"Agent '{agent_id}' execution failed: {message}",
            code="AGENT_EXECUTION_ERROR",
            status_code=500,
            details=details
        )


class AgentReadinessError(AppException):
    def __init__(self, agent_id: str, reason: str = "Agent failed readiness probe"):
        super().__init__(
            message=f"Agent '{agent_id}' is currently unavailable: {reason}",
            code="AGENT_NOT_READY",
            status_code=503,
            details={"agentId": agent_id, "reason": reason}
        )
