import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from weakref import WeakKeyDictionary
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.contract import (
    AgentTaskError,
    AgentTaskProvenance,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)
from app.agents.exceptions import (
    AgentExecutionError,
    AgentReadinessError,
    AgentTimeoutError,
)
from app.models.audit import AuditEvent

logger = logging.getLogger("agents.execution")


def _sanitize_audit_details(details: Dict[str, Any]) -> Dict[str, Any]:
    """Sanitizes details payload to ensure no sensitive tokens or secrets are logged."""
    sanitized = {}
    sensitive_keys = {"password", "token", "secret", "cookie", "authorization", "key"}
    for k, v in details.items():
        if any(sec in k.lower() for sec in sensitive_keys):
            sanitized[k] = "[REDACTED]"
        elif isinstance(v, dict):
            sanitized[k] = _sanitize_audit_details(v)
        else:
            sanitized[k] = v
    return sanitized


class AgentExecutionService:
    """
    Supervises agent execution boundaries, enforcing timeout limits,
    sanitized audit recording, error containment, and failure classification.
    Operates strictly on single-agent invocations without workflow coordination.
    """

    async def execute_agent(
        self,
        agent: BaseAgent,
        request: AgentTaskRequest,
        db: Optional[AsyncSession] = None,
        timeout_override: Optional[float] = None,
    ) -> AgentTaskResponse:
        """
        Executes a registered agent under strict timeout and error boundaries.
        Records an immutable audit event in PostgreSQL if an active session is provided.
        """
        # 1. Readiness probe
        is_ready = await agent.check_readiness()
        if not is_ready:
            raise AgentReadinessError(agent.manifest.id)

        # 2. Resolve timeout deadline
        timeout_seconds = timeout_override or agent.manifest.limits.default_timeout_seconds
        timeout_seconds = min(timeout_seconds, agent.manifest.limits.max_timeout_seconds)

        start_utc = datetime.now(timezone.utc)

        try:
            # 3. Supervised asynchronous execution
            response = await asyncio.wait_for(
                agent.execute(request),
                timeout=timeout_seconds,
            )

        except asyncio.TimeoutError:
            logger.warning(
                "Agent execution timeout",
                extra={"agentId": agent.manifest.id, "taskId": request.context.task_id}
            )
            # Record failed audit event if DB session available
            if db:
                await self._record_audit_event(
                    db=db,
                    event_type="AGENT_EXECUTION_TIMEOUT",
                    actor_id=request.context.triggered_by_user_id,
                    target_id=request.context.analysis_id or request.context.task_id,
                    details={
                        "agentId": agent.manifest.id,
                        "taskId": request.context.task_id,
                        "taskType": request.task_type,
                        "timeoutSeconds": timeout_seconds,
                    },
                )
            raise AgentTimeoutError(agent.manifest.id, timeout_seconds)

        except Exception as exc:
            logger.error(
                "Agent execution encountered an unhandled exception",
                extra={"agentId": agent.manifest.id, "taskId": request.context.task_id, "error": str(exc)},
                exc_info=False,  # Avoid dumping sensitive traces to standard log collectors
            )
            if db:
                await self._record_audit_event(
                    db=db,
                    event_type="AGENT_EXECUTION_FAILED",
                    actor_id=request.context.triggered_by_user_id,
                    target_id=request.context.analysis_id or request.context.task_id,
                    details={
                        "agentId": agent.manifest.id,
                        "taskId": request.context.task_id,
                        "taskType": request.task_type,
                        "errorType": type(exc).__name__,
                        "errorMessage": str(exc),
                    },
                )
            raise AgentExecutionError(
                agent_id=agent.manifest.id,
                message="An unexpected internal error occurred during agent execution.",
                details={"errorType": type(exc).__name__}
            )

        # 4. Record successful execution audit event
        if db:
            await self._record_audit_event(
                db=db,
                event_type="AGENT_EXECUTED",
                actor_id=request.context.triggered_by_user_id,
                target_id=request.context.analysis_id or request.context.task_id,
                details={
                    "agentId": agent.manifest.id,
                    "agentVersion": agent.manifest.implementation_version,
                    "taskId": request.context.task_id,
                    "taskType": request.task_type,
                    "status": response.status,
                    "evidenceCount": len(response.evidence_findings),
                    "processingTimeMs": response.provenance.processing_time_ms,
                },
            )

        return response

    async def _record_audit_event(
        self,
        db: AsyncSession,
        event_type: str,
        actor_id: str,
        target_id: Optional[str],
        details: Dict[str, Any],
    ) -> None:
        """
        Helper persisting sanitized audit events into PostgreSQL.
        Serializes operations per AsyncSession instance to prevent concurrent
        commit/flush race conditions when multiple ready tasks run via asyncio.gather.
        """
        session_lock = _get_session_audit_lock(db)
        async with session_lock:
            try:
                audit = AuditEvent(
                    event_type=event_type,
                    actor_id=actor_id,
                    target_id=target_id or "system",
                    details=_sanitize_audit_details(details),
                    created_at=datetime.now(timezone.utc),
                )
                db.add(audit)
                await db.commit()
            except Exception as e:
                try:
                    await db.rollback()
                except Exception:
                    pass
                logger.error(f"Failed to record agent audit event: {e}")


_session_audit_locks: WeakKeyDictionary[Any, asyncio.Lock] = WeakKeyDictionary()
_fallback_audit_lock = asyncio.Lock()


def _get_session_audit_lock(db: AsyncSession) -> asyncio.Lock:
    """Returns a dedicated asyncio.Lock for the given AsyncSession instance."""
    try:
        lock = _session_audit_locks.get(db)
        if lock is None:
            lock = asyncio.Lock()
            _session_audit_locks[db] = lock
        return lock
    except TypeError:
        return _fallback_audit_lock
