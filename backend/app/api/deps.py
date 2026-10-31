from datetime import datetime, timezone, timedelta
from typing import Any, Callable, List, Optional
from fastapi import Cookie, Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import hash_session_token
from app.models.session import Session
from app.models.user import User, UserRole


async def get_current_user_optional(
    request: Request,
    db: AsyncSession = Depends(get_db)
) -> Optional[User]:
    """
    Resolves the authenticated user strictly from the server-side HttpOnly session cookie.
    Authorization: Bearer headers are not accepted under the approved cookie-based session model.
    Returns None if unauthenticated without raising an exception.
    """
    session_token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if not session_token:
        return None

    token_hash = hash_session_token(session_token)
    stmt = (
        select(Session)
        .options(selectinload(Session.user))
        .where(Session.token_hash == token_hash, Session.is_revoked == False)
    )
    result = await db.execute(stmt)
    db_session = result.scalars().first()

    if not db_session:
        return None

    now = datetime.now(timezone.utc)

    expires_at = db_session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    # 1. Check absolute expiration
    if expires_at <= now:
        db_session.is_revoked = True
        await db.commit()
        return None

    # 2. Check idle timeout
    last_act = db_session.last_activity_at
    if last_act.tzinfo is None:
        last_act = last_act.replace(tzinfo=timezone.utc)

    idle_limit = last_act + timedelta(seconds=settings.SESSION_IDLE_TIMEOUT_SECONDS)
    if idle_limit <= now:
        db_session.is_revoked = True
        await db.commit()
        return None

    # Update last activity timestamp (debounced to once every 60s to prevent write amplification)
    if (now - last_act).total_seconds() > 60:
        db_session.last_activity_at = now
        await db.commit()

    if not db_session.user or not db_session.user.is_active:
        return None

    return db_session.user


async def get_current_user(
    current_user: Optional[User] = Depends(get_current_user_optional)
) -> User:
    """
    Strict dependency requiring a verified authenticated session.
    Raises 401 Unauthorized if no valid session exists.
    """
    if not current_user:
        raise UnauthorizedError("No active or valid session cookie provided.")
    return current_user


def require_role(*allowed_roles: str) -> Callable:
    """
    Role-based authorization dependency factory.
    Verifies that the authenticated caller has one of the allowed roles.
    """
    async def role_checker(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_roles:
            raise ForbiddenError(
                message=f"Access denied: Role '{current_user.role}' lacks required permission.",
                code="FORBIDDEN_ROLE",
                details={"requiredRoles": list(allowed_roles), "userRole": current_user.role}
            )
        return current_user
    return role_checker


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Dependency providing the authoritative async sessionmaker for durable execution."""
    from app.core.database import AsyncSessionLocal
    return AsyncSessionLocal


# pyrefly: ignore[unknown-name]
def get_orchestrator_repository() -> "WorkflowExecutionRepository":
    """Dependency providing the authoritative PostgreSQL workflow execution repository."""
    from app.orchestration.repository import WorkflowExecutionRepository
    return WorkflowExecutionRepository()


def get_durable_runner(
    session_factory: async_sessionmaker[AsyncSession] = Depends(get_session_factory),
    # pyrefly: ignore[unknown-name]
    repo: "WorkflowExecutionRepository" = Depends(get_orchestrator_repository),
# pyrefly: ignore[unknown-name]
) -> "DurableWorkflowRunner":
    """
    Dependency providing a configured DurableWorkflowRunner instance.
    Reuses the global AgentRegistry and AgentDispatcher.
    """
    from app.agents.dispatcher import get_agent_dispatcher
    from app.agents.registry import get_agent_registry
    from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter
    from app.orchestration.runner import DurableWorkflowRunner

    registry = get_agent_registry()
    dispatcher = get_agent_dispatcher()
    adapter = OrchestratorDispatchAdapter(dispatcher=dispatcher)
    return DurableWorkflowRunner(
        session_factory=session_factory,
        repository=repo,
        dispatch_adapter=adapter,
        registry=registry,
        max_concurrency=4,
    )


_workflow_worker_singleton = None


def get_workflow_worker(
    session_factory: Any = Depends(get_session_factory),
    runner: Any = Depends(get_durable_runner),
    repo: Any = Depends(get_orchestrator_repository),
# pyrefly: ignore[unknown-name]
) -> "WorkflowBackgroundWorker":
    """
    Dependency providing the singleton WorkflowBackgroundWorker instance.
    Handles direct invocation outside FastAPI route dependency injection cleanly.
    """
    global _workflow_worker_singleton
    from app.orchestration.worker import WorkflowBackgroundWorker
    from app.core.database import AsyncSessionLocal

    if _workflow_worker_singleton is None:
        sf = session_factory if (session_factory and not hasattr(session_factory, "dependency")) else AsyncSessionLocal
        rp = repo if (repo and not hasattr(repo, "dependency")) else get_orchestrator_repository()
        rn = runner if (runner and not hasattr(runner, "dependency")) else get_durable_runner(session_factory=sf, repo=rp)
        _workflow_worker_singleton = WorkflowBackgroundWorker(
            session_factory=sf,
            runner=rn,
            repository=rp,
            max_concurrency=4,
        )
    return _workflow_worker_singleton

