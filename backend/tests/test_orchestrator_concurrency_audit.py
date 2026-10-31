"""
Orchestrator Concurrency & Audit Session Safety Tests (Step 4 Remediation).

Verifies that InMemoryWorkflowRunner and AgentExecutionService safely execute
genuinely parallel ready tasks concurrently via asyncio.gather without
concurrent SQLAlchemy AsyncSession commit collisions or lost audit events.
"""

import asyncio
import uuid
import pytest
from sqlalchemy import select

from app.agents.contract import (
    AgentLimits,
    AgentManifest,
    AgentTaskProvenance,
    AgentTaskRequest,
    AgentTaskResponse,
    BaseAgent,
)
from app.agents.dispatcher import AgentDispatcher
from app.agents.execution_service import AgentExecutionService
from app.agents.registry import AgentRegistry
from app.core.database import AsyncSessionLocal
from app.models.audit import AuditEvent
from app.orchestration.contract import (
    WorkflowExecution,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter
from app.orchestration.runner import InMemoryWorkflowRunner


class _ParallelDelayAgent(BaseAgent):
    """Test agent that yields control via asyncio.sleep to force overlapping completion."""

    def __init__(self, agent_id: str, delay_sec: float = 0.03):
        self._delay_sec = delay_sec
        self._manifest = AgentManifest(
            id=agent_id,
            name=f"Parallel Test Agent ({agent_id})",
            description="Forces overlapping async completion to test AsyncSession safety",
            category="decision",
            implementation_version="1.0.0",
            supported_task_types=["parallel_probe"],
            input_schema={"type": "object", "additionalProperties": True},
            output_schema={"type": "object", "additionalProperties": True},
            limits=AgentLimits(default_timeout_seconds=10.0, max_timeout_seconds=20.0, max_retries=1),
        )

    @property
    def manifest(self) -> AgentManifest:
        return self._manifest

    async def check_readiness(self) -> bool:
        return True

    async def execute(self, request: AgentTaskRequest) -> AgentTaskResponse:
        await asyncio.sleep(self._delay_sec)
        return AgentTaskResponse(
            task_id=request.context.task_id,
            agent_id=self._manifest.id,
            agent_version="1.0.0",
            status="succeeded",
            data={"taskId": request.context.task_id, "parallel": True},
            evidence_findings=[],
            provenance=AgentTaskProvenance(processing_time_ms=int(self._delay_sec * 1000)),
        )


@pytest.mark.asyncio
async def test_in_memory_runner_parallel_ready_tasks_safe_audit_commits():
    """
    Dispatches 4 genuinely parallel ready tasks (zero dependencies) with max_concurrency=4
    while passing a single shared AsyncSession to InMemoryWorkflowRunner.run(db=session).
    Verifies:
    - All 4 tasks complete with status SUCCEEDED.
    - All 4 AGENT_EXECUTED audit events are durably committed without concurrent session errors.
    """
    registry = AgentRegistry()
    agent = _ParallelDelayAgent("parallel-probe-agent", delay_sec=0.025)
    registry.register(agent)

    exec_service = AgentExecutionService()
    dispatcher = AgentDispatcher(registry=registry, execution_service=exec_service)
    adapter = OrchestratorDispatchAdapter(dispatcher=dispatcher)
    runner = InMemoryWorkflowRunner(
        dispatch_adapter=adapter,
        registry=registry,
        max_concurrency=4,
    )

    target_analysis_id = f"anl-parallel-{uuid.uuid4().hex[:10]}"
    exec_id = f"exec-parallel-{uuid.uuid4().hex[:10]}"

    tasks = [
        WorkflowTask(
            task_id=f"parallel-task-{i}",
            agent_id="parallel-probe-agent",
            task_type="parallel_probe",
            parameters={"slot": i},
            dependencies=[],
            status=WorkflowTaskStatus.PENDING,
        )
        for i in range(1, 5)
    ]

    workflow = WorkflowExecution(
        execution_id=exec_id,
        workflow_version="1.0.0",
        correlation_id=f"corr-{exec_id}",
        status=WorkflowExecutionStatus.PENDING,
        tasks=tasks,
        metadata={
            "analysis_id": target_analysis_id,
            "triggered_by_user_id": "usr-test-alice",
        },
    )

    async with AsyncSessionLocal() as shared_db:
        result = await runner.run(execution=workflow, db=shared_db)

    assert result.status == WorkflowExecutionStatus.COMPLETED
    assert len(result.tasks) == 4
    assert all(t.status == WorkflowTaskStatus.SUCCEEDED for t in result.tasks)

    # Verify all 4 AGENT_EXECUTED audit events were persisted in PostgreSQL without loss
    async with AsyncSessionLocal() as verify_db:
        stmt = select(AuditEvent).where(
            AuditEvent.target_id == target_analysis_id,
            AuditEvent.event_type == "AGENT_EXECUTED",
        )
        events = (await verify_db.execute(stmt)).scalars().all()
        assert len(events) == 4
        recorded_tasks = {e.details.get("taskId") for e in events if isinstance(e.details, dict)}
        assert recorded_tasks == {"parallel-task-1", "parallel-task-2", "parallel-task-3", "parallel-task-4"}


@pytest.mark.asyncio
async def test_execution_service_concurrent_shared_session_audit_serialization():
    """
    Directly invokes AgentExecutionService.execute_agent concurrently via asyncio.gather
    sharing the exact same AsyncSession instance to prove per-session lock serialization.
    """
    agent = _ParallelDelayAgent("direct-shared-session-agent", delay_sec=0.015)
    service = AgentExecutionService()
    target_id = f"anl-shared-sess-{uuid.uuid4().hex[:10]}"

    from app.agents.contract import AgentExecutionContext

    requests = [
        AgentTaskRequest(
            task_type="parallel_probe",
            context=AgentExecutionContext(
                correlation_id=f"corr-shared-{i}",
                task_id=f"shared-task-{i}",
                analysis_id=target_id,
                triggered_by_user_id="usr-test-alice",
            ),
            parameters={"index": i},
        )
        for i in range(1, 5)
    ]

    async with AsyncSessionLocal() as single_session:
        responses = await asyncio.gather(
            *[service.execute_agent(agent=agent, request=req, db=single_session) for req in requests]
        )

    assert len(responses) == 4
    assert all(r.status == "succeeded" for r in responses)

    async with AsyncSessionLocal() as verify_db:
        stmt = select(AuditEvent).where(
            AuditEvent.target_id == target_id,
            AuditEvent.event_type == "AGENT_EXECUTED",
        )
        events = (await verify_db.execute(stmt)).scalars().all()
        assert len(events) == 4


