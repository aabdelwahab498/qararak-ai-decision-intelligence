import uuid
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.contract import (
    AgentExecutionContext,
    AgentManifest,
    AgentTaskRequest,
    AgentTaskResponse,
)
from app.agents.dispatcher import AgentDispatcher, get_agent_dispatcher
from app.agents.registry import AgentRegistry, get_agent_registry
from app.api.deps import get_current_user, require_role
from app.core.database import get_db
from app.models.user import User, UserRole

router = APIRouter(prefix="/api/v1/agents", tags=["Agents"])


class ExecuteAgentApiRequest(BaseModel):
    """Client request body for directly executing an agent."""
    model_config = ConfigDict(populate_by_name=True)

    task_type: str = Field(default="extract_evidence", alias="taskType")
    parameters: Dict[str, Any] = Field(default_factory=dict)
    analysis_context: Optional[Dict[str, Any]] = Field(default=None, alias="analysisContext")
    analysis_id: Optional[str] = Field(default=None, alias="analysisId")
    timeout_override: Optional[float] = Field(default=None, alias="timeoutOverride", ge=1.0, le=60.0)


class ListAgentsApiResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    items: List[AgentManifest]
    total: int


@router.get("", response_model=ListAgentsApiResponse)
async def list_registered_agents(
    current_user: User = Depends(get_current_user),
    registry: AgentRegistry = Depends(get_agent_registry),
):
    """
    Lists all registered, approved agents and their declared capabilities.
    Requires an authenticated user session.
    """
    manifests = registry.list_manifests()
    return ListAgentsApiResponse(items=manifests, total=len(manifests))


@router.get("/{agent_id}", response_model=AgentManifest)
async def get_agent_manifest(
    agent_id: str = Path(..., description="Stable agent slug identifier"),
    current_user: User = Depends(get_current_user),
    registry: AgentRegistry = Depends(get_agent_registry),
):
    """
    Retrieves the complete manifest, schemas, and limits of a specific agent.
    Returns HTTP 404 if the agent identifier is not registered.
    """
    agent = registry.get_or_raise(agent_id)
    return agent.manifest


@router.post("/{agent_id}/execute", response_model=AgentTaskResponse)
async def execute_agent_directly(
    agent_id: str = Path(..., description="Stable agent slug identifier"),
    req: ExecuteAgentApiRequest = ...,
    x_correlation_id: Optional[str] = Header(None, alias="X-Correlation-ID"),
    current_user: User = Depends(require_role(UserRole.ANALYST.value, UserRole.ADMINISTRATOR.value)),
    dispatcher: AgentDispatcher = Depends(get_agent_dispatcher),
    db: AsyncSession = Depends(get_db),
):
    """
    Directly validates and executes the specified approved agent without an orchestrator.
    Requires role 'analyst' or 'administrator'.
    Validates input parameters against declared JSON schemas before execution.
    Logs execution telemetry and audit records to PostgreSQL.
    """
    task_id = f"task-{uuid.uuid4().hex[:12]}"
    correlation_id = x_correlation_id or f"corr-{uuid.uuid4().hex[:12]}"

    context = AgentExecutionContext(
        correlation_id=correlation_id,
        task_id=task_id,
        analysis_id=req.analysis_id,
        triggered_by_user_id=current_user.id,
    )

    task_request = AgentTaskRequest(
        task_type=req.task_type,
        context=context,
        parameters=req.parameters,
        analysis_context=req.analysis_context,
    )

    result = await dispatcher.dispatch(
        agent_id=agent_id,
        request=task_request,
        db=db,
        timeout_override=req.timeout_override,
    )

    return result
