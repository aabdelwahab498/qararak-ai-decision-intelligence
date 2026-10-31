import logging
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.contract import AgentTaskResponse
from app.agents.dispatcher import AgentDispatcher, get_agent_dispatcher
from app.core.exceptions import AppException
from app.orchestration.contract import TaskAssignment, TaskResult, WorkflowTaskStatus

logger = logging.getLogger("orchestration.adapter")


class OrchestratorDispatchAdapter:
    """
    Adapter bridging orchestration TaskAssignment to the existing AgentDispatcher.
    Preserves task, execution, agent, and correlation IDs, captures AgentTaskResponse,
    and produces structured TaskResult without bypassing validation, timeout, or audit controls.
    """

    def __init__(self, dispatcher: Optional[AgentDispatcher] = None):
        self._dispatcher = dispatcher or get_agent_dispatcher()

    async def dispatch_assignment(
        self,
        assignment: TaskAssignment,
        db: Optional[AsyncSession] = None,
        timeout_override: Optional[float] = None,
    ) -> TaskResult:
        """
        Dispatches a TaskAssignment through the existing AgentDispatcher.
        Captures structured response or contains exceptions, producing a typed TaskResult.
        Guarantees failures are explicitly classified as FAILED and never silently converted to success.
        """
        try:
            response: AgentTaskResponse = await self._dispatcher.dispatch(
                agent_id=assignment.agent_id,
                request=assignment.request,
                db=db,
                timeout_override=timeout_override,
            )

            if response.status == "succeeded":
                return TaskResult(
                    task_id=assignment.task_id,
                    execution_id=assignment.execution_id,
                    agent_id=assignment.agent_id,
                    correlation_id=assignment.correlation_id,
                    status=WorkflowTaskStatus.SUCCEEDED,
                    response=response,
                    error=None,
                    completed_at=datetime.now(timezone.utc),
                )
            else:
                error_msg = (
                    response.error.message
                    if response.error
                    else f"Agent '{assignment.agent_id}' returned status '{response.status}'."
                )
                return TaskResult(
                    task_id=assignment.task_id,
                    execution_id=assignment.execution_id,
                    agent_id=assignment.agent_id,
                    correlation_id=assignment.correlation_id,
                    status=WorkflowTaskStatus.FAILED,
                    response=response,
                    error=error_msg,
                    completed_at=datetime.now(timezone.utc),
                )

        except AppException as app_exc:
            logger.warning(
                "AppException during agent dispatch: %s",
                app_exc.message,
                extra={
                    "taskId": assignment.task_id,
                    "agentId": assignment.agent_id,
                    "code": app_exc.code,
                },
            )
            return TaskResult(
                task_id=assignment.task_id,
                execution_id=assignment.execution_id,
                agent_id=assignment.agent_id,
                correlation_id=assignment.correlation_id,
                status=WorkflowTaskStatus.FAILED,
                response=None,
                error=f"[{app_exc.code}] {app_exc.message}",
                completed_at=datetime.now(timezone.utc),
            )
        except Exception as exc:
            logger.error(
                "Unhandled exception during agent dispatch: %s",
                str(exc),
                extra={
                    "taskId": assignment.task_id,
                    "agentId": assignment.agent_id,
                },
            )
            return TaskResult(
                task_id=assignment.task_id,
                execution_id=assignment.execution_id,
                agent_id=assignment.agent_id,
                correlation_id=assignment.correlation_id,
                status=WorkflowTaskStatus.FAILED,
                response=None,
                error=f"[{type(exc).__name__}] {str(exc)}",
                completed_at=datetime.now(timezone.utc),
            )
