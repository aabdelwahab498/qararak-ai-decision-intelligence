from datetime import datetime, timezone
import uuid
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Header, Path, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import AgentRegistry, get_agent_registry
from app.api.deps import (
    get_current_user,
    get_db,
    get_durable_runner,
    get_orchestrator_repository,
    get_workflow_worker,
    require_role,
)
from app.core.exceptions import (
    AppException,
    ForbiddenError,
    IdempotencyPayloadMismatchError,
    NotFoundError,
)
from app.models.idempotency import IdempotencyKey
from app.models.user import User, UserRole
from app.orchestration.contract import (
    TaskDependency,
    WorkflowExecution,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.planner import validate_task_dependencies
from app.orchestration.repository import WorkflowExecutionRepository
from app.orchestration.runner import DurableWorkflowRunner
from app.orchestration.worker import WorkflowBackgroundWorker
from app.schemas.orchestration import (
    SubmitWorkflowRequest,
    WorkflowExecutionResponse,
    WorkflowTaskResponse,
    WorkflowTasksListResponse,
)
from app.services.idempotency_service import compute_request_fingerprint

router = APIRouter(prefix="/api/v1/orchestrator/workflows", tags=["Orchestrator"])


def _format_execution_response(
    execution: WorkflowExecution,
    execution_log: Optional[List[str]] = None,
) -> WorkflowExecutionResponse:
    """Formats a domain WorkflowExecution into a camelCase WorkflowExecutionResponse."""
    task_responses: List[WorkflowTaskResponse] = []
    for t in execution.tasks:
        res = t.result
        res_data = None
        res_error = None
        is_ambiguous = False
        completed_at = None

        if res:
            res_error = res.error
            is_ambiguous = (
                res.status == WorkflowTaskStatus.FAILED
                and "timeout" in (res.error or "").lower()
            )
            completed_at = res.completed_at
            if res.response and res.response.data:
                res_data = res.response.data

        deps_formatted = [
            {"taskId": d.task_id, "requiredStatus": d.required_status.value}
            for d in t.dependencies
        ]

        task_responses.append(
            WorkflowTaskResponse(
                taskId=t.task_id,
                agentId=t.agent_id,
                taskType=t.task_type,
                status=t.status.value,
                stepOrder=0,
                version=1,
                dependencies=deps_formatted,
                resultStatus=res.status.value if res else None,
                resultData=res_data,
                resultError=res_error,
                isAmbiguousOutcome=is_ambiguous,
                completedAt=completed_at,
            )
        )

    owner_id = execution.metadata.get("user_id") or execution.metadata.get("owner_id")

    return WorkflowExecutionResponse(
        executionId=execution.execution_id,
        workflowVersion=execution.workflow_version,
        correlationId=execution.correlation_id,
        status=execution.status.value,
        version=1,
        createdAt=execution.created_at,
        updatedAt=execution.updated_at,
        ownerId=owner_id,
        metadata=execution.metadata,
        tasks=task_responses,
        executionLog=execution_log,
    )


def _check_workflow_ownership(execution: WorkflowExecution, current_user: User) -> None:
    """
    Enforces strict caller ownership on workflow executions.
    Administrators possess global oversight permissions.
    Standard users are restricted strictly to executions they own.
    Unscoped executions (lacking owner metadata) are blocked for non-admins.
    """
    if current_user.role == UserRole.ADMINISTRATOR.value:
        return

    owner_id = execution.metadata.get("user_id") or execution.metadata.get("owner_id")
    if not owner_id or owner_id != current_user.id:
        raise ForbiddenError(
            message="Access denied: You do not have permission to access another user's workflow execution.",
            code="FORBIDDEN_WORKFLOW_ACCESS",
            details={"executionId": execution.execution_id},
        )


@router.post("", response_model=WorkflowExecutionResponse, status_code=status.HTTP_202_ACCEPTED)
async def submit_workflow_execution_background(
    req: SubmitWorkflowRequest,
    x_correlation_id: Optional[str] = Header(None, alias="X-Correlation-ID"),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
    current_user: User = Depends(require_role(UserRole.ANALYST.value, UserRole.ADMINISTRATOR.value)),
    db: AsyncSession = Depends(get_db),
    repo: WorkflowExecutionRepository = Depends(get_orchestrator_repository),
    worker: WorkflowBackgroundWorker = Depends(get_workflow_worker),
    registry: AgentRegistry = Depends(get_agent_registry),
):
    """
    Submits a validated multi-agent workflow DAG for asynchronous durable background execution.
    - Idempotency: Protected against repeated submission via Idempotency-Key header.
    - Rejects invalid DAGs, cycles, missing dependencies, and unregistered agents before dispatch.
    - Persists execution state and user ownership durably in PostgreSQL (status=PENDING).
    - Commits the database transaction BEFORE returning HTTP 202 Accepted.
    - Runs independently of the originating HTTP request in a PostgreSQL-backed background worker.
    """
    # 1. Idempotency Check
    idemp_record = None
    if idempotency_key:
        fingerprint = compute_request_fingerprint(req.model_dump())
        stmt = (
            select(IdempotencyKey)
            .where(IdempotencyKey.idempotency_key == idempotency_key)
        )
        if db.bind and db.bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update()

        res = await db.execute(stmt)
        idemp_record = res.scalars().first()
        if idemp_record:
            if idemp_record.request_fingerprint != fingerprint:
                raise IdempotencyPayloadMismatchError(key=idempotency_key)
            if idemp_record.status == "RESOLVED" and idemp_record.response_body:
                return WorkflowExecutionResponse.model_validate(idemp_record.response_body)
        else:
            now = datetime.now(timezone.utc)
            idemp_record = IdempotencyKey(
                idempotency_key=idempotency_key,
                request_fingerprint=fingerprint,
                endpoint="/api/v1/orchestrator/workflows",
                status="IN_PROGRESS",
                created_at=now,
                updated_at=now,
            )
            db.add(idemp_record)
            await db.flush()

    # 2. Resource limits and identifier resolution
    execution_id = req.execution_id or f"exec-{uuid.uuid4().hex[:12]}"
    correlation_id = req.correlation_id or x_correlation_id or f"corr-{uuid.uuid4().hex[:12]}"

    # 3. Reconstruct typed domain tasks
    domain_tasks: List[WorkflowTask] = []
    for t in req.tasks:
        deps = [
            TaskDependency(
                task_id=d.task_id,
                required_status=WorkflowTaskStatus(d.required_status),
            )
            for d in t.dependencies
        ]
        domain_tasks.append(
            WorkflowTask(
                task_id=t.task_id,
                agent_id=t.agent_id,
                task_type=t.task_type,
                parameters=t.parameters,
                dependencies=deps,
                status=WorkflowTaskStatus.PENDING,
            )
        )

    # 4. Pre-flight DAG & capability validation (rejects invalid workflows before dispatch)
    validate_task_dependencies(tasks=domain_tasks, registry=registry)

    # 5. Bind authoritative ownership and provenance metadata
    metadata = dict(req.metadata or {})
    metadata["user_id"] = current_user.id
    metadata["owner_id"] = current_user.id
    metadata["author"] = current_user.username
    metadata["triggered_by_user_id"] = current_user.id
    metadata["correlation_id"] = correlation_id

    execution = WorkflowExecution(
        execution_id=execution_id,
        workflow_version=req.workflow_version,
        correlation_id=correlation_id,
        tasks=domain_tasks,
        metadata=metadata,
    )

    # 6. Durably persist execution request in PostgreSQL as PENDING
    await repo.create_execution(execution, db)

    resp_obj = _format_execution_response(execution)

    # 7. Update Idempotency record to RESOLVED
    if idemp_record:
        idemp_record.status = "RESOLVED"
        idemp_record.response_code = 202
        idemp_record.response_body = resp_obj.model_dump(mode="json", by_alias=True)
        idemp_record.updated_at = datetime.now(timezone.utc)

    # 8. Durably commit BEFORE returning response or launching execution
    await db.commit()

    # 9. Dispatch to background worker
    worker.submit_execution(execution_id, timeout_override=req.timeout_override)

    return resp_obj


@router.post("/run", response_model=WorkflowExecutionResponse, status_code=status.HTTP_201_CREATED)
async def submit_workflow_execution_sync(
    req: SubmitWorkflowRequest,
    x_correlation_id: Optional[str] = Header(None, alias="X-Correlation-ID"),
    current_user: User = Depends(require_role(UserRole.ANALYST.value, UserRole.ADMINISTRATOR.value)),
    runner: DurableWorkflowRunner = Depends(get_durable_runner),
    registry: AgentRegistry = Depends(get_agent_registry),
):
    """
    Submits a validated multi-agent workflow DAG for synchronous execution (Slice 5 compatibility).
    """
    execution_id = req.execution_id or f"exec-{uuid.uuid4().hex[:12]}"
    correlation_id = req.correlation_id or x_correlation_id or f"corr-{uuid.uuid4().hex[:12]}"

    domain_tasks: List[WorkflowTask] = []
    for t in req.tasks:
        deps = [
            TaskDependency(
                task_id=d.task_id,
                required_status=WorkflowTaskStatus(d.required_status),
            )
            for d in t.dependencies
        ]
        domain_tasks.append(
            WorkflowTask(
                task_id=t.task_id,
                agent_id=t.agent_id,
                task_type=t.task_type,
                parameters=t.parameters,
                dependencies=deps,
                status=WorkflowTaskStatus.PENDING,
            )
        )

    validate_task_dependencies(tasks=domain_tasks, registry=registry)

    metadata = dict(req.metadata or {})
    metadata["user_id"] = current_user.id
    metadata["owner_id"] = current_user.id
    metadata["author"] = current_user.username
    metadata["triggered_by_user_id"] = current_user.id
    metadata["correlation_id"] = correlation_id

    execution = WorkflowExecution(
        execution_id=execution_id,
        workflow_version=req.workflow_version,
        correlation_id=correlation_id,
        tasks=domain_tasks,
        metadata=metadata,
    )

    result = await runner.run(execution, timeout_override=req.timeout_override)

    completed_execution = WorkflowExecution(
        execution_id=result.execution_id,
        workflow_version=result.workflow_version,
        correlation_id=result.correlation_id,
        status=result.status,
        tasks=result.tasks,
        metadata=metadata,
        created_at=execution.created_at,
        updated_at=result.completed_at,
    )

    return _format_execution_response(completed_execution, execution_log=result.execution_log)


@router.get("/{execution_id}", response_model=WorkflowExecutionResponse)
async def get_workflow_execution(
    execution_id: str = Path(..., description="Unique workflow execution ID"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    repo: WorkflowExecutionRepository = Depends(get_orchestrator_repository),
):
    """
    Retrieves the authoritative persistent execution status and tasks of a workflow.
    Strictly verifies ownership: non-administrators cannot access another user's execution.
    """
    execution = await repo.get_execution(execution_id, db)
    if not execution:
        raise NotFoundError("WorkflowExecution", execution_id)

    _check_workflow_ownership(execution, current_user)

    return _format_execution_response(execution)


@router.get("/{execution_id}/tasks", response_model=WorkflowTasksListResponse)
async def get_workflow_tasks(
    execution_id: str = Path(..., description="Unique workflow execution ID"),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    repo: WorkflowExecutionRepository = Depends(get_orchestrator_repository),
):
    """
    Retrieves task statuses, confirmed results, and failure details for a workflow.
    Enforces strict ownership scoping: non-administrators cannot inspect another user's tasks.
    """
    execution = await repo.get_execution(execution_id, db)
    if not execution:
        raise NotFoundError("WorkflowExecution", execution_id)

    _check_workflow_ownership(execution, current_user)

    # Query detailed task models and dependencies from repository
    task_models = await repo.get_task_models(execution_id, db)
    dep_models = await repo.get_task_dependencies(execution_id, db)

    deps_by_task: Dict[str, List[Dict[str, str]]] = {}
    for d in dep_models:
        deps_by_task.setdefault(d.task_id, []).append(
            {"taskId": d.prerequisite_task_id, "requiredStatus": d.required_status}
        )

    task_responses: List[WorkflowTaskResponse] = []
    for tm in task_models:
        task_responses.append(
            WorkflowTaskResponse(
                taskId=tm.task_id,
                agentId=tm.agent_id,
                taskType=tm.task_type,
                status=tm.status,
                stepOrder=tm.step_order,
                version=tm.version,
                dependencies=deps_by_task.get(tm.task_id, []),
                resultStatus=tm.result_status,
                resultData=tm.result_data,
                resultError=tm.result_error,
                isAmbiguousOutcome=tm.is_ambiguous_outcome,
                completedAt=tm.completed_at,
            )
        )

    return WorkflowTasksListResponse(
        executionId=execution_id,
        tasks=task_responses,
        total=len(task_responses),
    )
