import asyncio
import logging
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.orchestration import WorkflowExecutionModel
from app.orchestration.repository import WorkflowExecutionRepository

from app.agents.contract import AgentExecutionContext, AgentTaskRequest
from app.agents.registry import AgentRegistry, get_agent_registry
from app.orchestration.contract import (
    TaskAssignment,
    TaskResult,
    WorkflowExecution,
    WorkflowExecutionResult,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter
from app.orchestration.planner import (
    compute_task_depths,
    get_parallel_ready_tasks,
    transition_task_status,
    validate_task_dependencies,
)

logger = logging.getLogger("orchestration.runner")


class InMemoryWorkflowRunner:
    """
    Minimal, explicitly non-durable in-memory workflow execution runner.
    Coordinates multi-task workflow DAGs by identifying eligible tasks,
    dispatching independent tasks with bounded concurrency, awaiting results,
    advancing task states through strictly validated transitions, and unlocking
    downstream dependencies.
    
    NON-DURABILITY GUARANTEE:
    This runner executes strictly in-process memory. It does not persist
    execution state across restarts, does not lease workers, and does not
    claim crash recovery.
    """

    def __init__(
        self,
        dispatch_adapter: Optional[OrchestratorDispatchAdapter] = None,
        registry: Optional[AgentRegistry] = None,
        max_concurrency: int = 4,
        session_factory: Optional[async_sessionmaker[AsyncSession]] = None,
    ):
        self._adapter = dispatch_adapter or OrchestratorDispatchAdapter()
        self._registry = registry or get_agent_registry()
        self._max_concurrency = max(1, max_concurrency)
        self._session_factory = session_factory

    async def run(
        self,
        execution: WorkflowExecution,
        db: Optional[AsyncSession] = None,
        timeout_override: Optional[float] = None,
    ) -> WorkflowExecutionResult:
        """
        Executes a workflow execution in-memory.
        1. Validates the workflow graph and registered agent capabilities.
        2. Progresses tasks through validated lifecycle states:
           PENDING -> READY -> ASSIGNED -> RUNNING -> SUCCEEDED / FAILED
        3. Dispatches parallel-ready tasks concurrently up to max_concurrency.
        4. Blocks downstream tasks if any prerequisite fails (marking them CANCELLED).
        5. Aggregates results deterministically by topological DAG depth and task ID.
        """
        # Step 1: Pre-flight validation of the entire task graph
        validate_task_dependencies(tasks=execution.tasks, registry=self._registry)

        execution.status = WorkflowExecutionStatus.RUNNING
        execution_log: List[str] = [
            f"Execution '{execution.execution_id}' started in-memory run at {datetime.now(timezone.utc).isoformat()}."
        ]

        task_map: Dict[str, WorkflowTask] = {t.task_id: t for t in execution.tasks}
        results: Dict[str, TaskResult] = {}
        dispatched_tasks: Set[str] = set()

        lock = asyncio.Lock()
        semaphore = asyncio.Semaphore(self._max_concurrency)

        step_counter = 0

        while True:
            batch_to_dispatch: List[tuple[WorkflowTask, TaskAssignment]] = []

            async with lock:
                # Check for blocked downstream tasks whose prerequisites failed or were cancelled
                for task in execution.tasks:
                    if task.status in (WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY):
                        prereq_failed = False
                        failing_prereq_id = ""
                        for dep in task.dependencies:
                            dep_task = task_map.get(dep.task_id)
                            if dep_task and dep_task.status in (
                                WorkflowTaskStatus.FAILED,
                                WorkflowTaskStatus.CANCELLED,
                            ):
                                prereq_failed = True
                                failing_prereq_id = dep.task_id
                                break

                        if prereq_failed:
                            transition_task_status(task, WorkflowTaskStatus.CANCELLED)
                            reason = f"Cancelled: Prerequisite task '{failing_prereq_id}' failed or was cancelled."
                            task.result = TaskResult(
                                task_id=task.task_id,
                                execution_id=execution.execution_id,
                                agent_id=task.agent_id,
                                correlation_id=execution.correlation_id,
                                status=WorkflowTaskStatus.CANCELLED,
                                error=reason,
                                completed_at=datetime.now(timezone.utc),
                            )
                            results[task.task_id] = task.result
                            execution_log.append(f"Task '{task.task_id}' CANCELLED due to failed prerequisite '{failing_prereq_id}'.")

                # Check termination: are all tasks in a terminal state?
                all_terminal = all(
                    t.status in (
                        WorkflowTaskStatus.SUCCEEDED,
                        WorkflowTaskStatus.FAILED,
                        WorkflowTaskStatus.CANCELLED,
                    )
                    for t in execution.tasks
                )
                if all_terminal:
                    break

                # Identify ready tasks that have not yet been dispatched
                candidate_tasks = get_parallel_ready_tasks(execution.tasks)
                ready_tasks = [
                    t for t in candidate_tasks
                    if t.task_id not in dispatched_tasks
                    and t.status in (WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY)
                ]

                # If no tasks are ready and not all are terminal, remaining non-terminal tasks are stalled
                if not ready_tasks:
                    for t in execution.tasks:
                        if t.status in (WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY):
                            transition_task_status(t, WorkflowTaskStatus.CANCELLED)
                            t.result = TaskResult(
                                task_id=t.task_id,
                                execution_id=execution.execution_id,
                                agent_id=t.agent_id,
                                correlation_id=execution.correlation_id,
                                status=WorkflowTaskStatus.CANCELLED,
                                error="Cancelled: Workflow stalled with unmet dependencies.",
                                completed_at=datetime.now(timezone.utc),
                            )
                            results[t.task_id] = t.result
                            execution_log.append(f"Task '{t.task_id}' CANCELLED due to unsatisfied dependencies.")
                    break

                # Prepare assignments for the ready tasks
                for task in ready_tasks:
                    dispatched_tasks.add(task.task_id)
                    step_counter += 1

                    # Valid transitions: PENDING -> READY (if pending) -> ASSIGNED
                    if task.status == WorkflowTaskStatus.PENDING:
                        transition_task_status(task, WorkflowTaskStatus.READY)
                    transition_task_status(task, WorkflowTaskStatus.ASSIGNED)

                    context = AgentExecutionContext(
                        correlation_id=execution.correlation_id,
                        task_id=task.task_id,
                        analysis_id=execution.metadata.get("analysis_id"),
                        triggered_by_user_id=execution.metadata.get("triggered_by_user_id", "orchestrator"),
                        deadline_utc=task.parameters.get("deadline_utc") or execution.metadata.get("deadline_utc"),
                    )

                    resolved_params = dict(task.parameters)
                    if task.parameters.get("resolve_upstream_outputs") or "workflowOutputs" in task.parameters:
                        upstream_outputs: Dict[str, Any] = {}
                        for dep in task.dependencies:
                            dep_result = results.get(dep.task_id)
                            if dep_result and dep_result.response and dep_result.response.data:
                                upstream_payload = dict(dep_result.response.data)
                                if dep_result.response.evidence_findings and "findings" not in upstream_payload:
                                    upstream_payload["findings"] = [
                                        f.model_dump(mode="json", by_alias=True)
                                        for f in dep_result.response.evidence_findings
                                    ]
                                upstream_outputs[dep_result.agent_id] = upstream_payload
                        # If explicit overrides were passed in workflowOutputs, apply them on top
                        explicit_overrides = dict(task.parameters.get("workflowOutputs") or {})
                        upstream_outputs.update(explicit_overrides)
                        if upstream_outputs:
                            resolved_params["workflowOutputs"] = upstream_outputs

                    request = AgentTaskRequest(
                        task_type=task.task_type,
                        context=context,
                        parameters=resolved_params,
                        analysis_context=resolved_params.get("analysis_context"),
                    )

                    assignment = TaskAssignment(
                        assignment_id=f"asg-{execution.execution_id}-{task.task_id}",
                        execution_id=execution.execution_id,
                        task_id=task.task_id,
                        agent_id=task.agent_id,
                        correlation_id=execution.correlation_id,
                        step_order=step_counter,
                        request=request,
                    )

                    batch_to_dispatch.append((task, assignment))
                    execution_log.append(f"Task '{task.task_id}' assigned to agent '{task.agent_id}' (Step {step_counter}).")

            # Execute batch tasks with bounded concurrency
            is_parallel_batch = len(batch_to_dispatch) > 1

            async def execute_task_wrapper(t: WorkflowTask, asg: TaskAssignment) -> None:
                async with semaphore:
                    async with lock:
                        transition_task_status(t, WorkflowTaskStatus.RUNNING)
                        execution_log.append(f"Task '{t.task_id}' started execution (RUNNING).")

                    # Dispatch via adapter (outside the lock) using an isolated task-scoped session
                    # when running parallel tasks against a bound engine/session_factory so concurrent
                    # asyncio.gather tasks never share a single SQLAlchemy AsyncSession.
                    if self._session_factory is not None and (db is not None or is_parallel_batch):
                        async with self._session_factory() as task_db:
                            task_result = await self._adapter.dispatch_assignment(
                                assignment=asg,
                                db=task_db,
                                timeout_override=timeout_override,
                            )
                    elif is_parallel_batch and db is not None and getattr(db, "bind", None) is not None:
                        async with AsyncSession(bind=db.bind, expire_on_commit=False) as task_db:
                            task_result = await self._adapter.dispatch_assignment(
                                assignment=asg,
                                db=task_db,
                                timeout_override=timeout_override,
                            )
                    else:
                        task_result = await self._adapter.dispatch_assignment(
                            assignment=asg,
                            db=db,
                            timeout_override=timeout_override,
                        )

                    async with lock:
                        if task_result.status == WorkflowTaskStatus.SUCCEEDED:
                            transition_task_status(t, WorkflowTaskStatus.SUCCEEDED)
                        else:
                            transition_task_status(t, WorkflowTaskStatus.FAILED)

                        t.result = task_result
                        results[t.task_id] = task_result
                        execution_log.append(
                            f"Task '{t.task_id}' completed with status '{t.status.value}'"
                            + (f" (Error: {task_result.error})" if task_result.error else ".")
                        )

            await asyncio.gather(*[execute_task_wrapper(t, asg) for t, asg in batch_to_dispatch])

        # Deterministic result sorting
        depths = compute_task_depths(execution.tasks)
        sorted_tasks = sorted(execution.tasks, key=lambda t: (depths.get(t.task_id, 0), t.task_id))

        has_failures = any(
            t.status in (WorkflowTaskStatus.FAILED, WorkflowTaskStatus.CANCELLED)
            for t in execution.tasks
        )
        final_execution_status = (
            WorkflowExecutionStatus.FAILED if has_failures else WorkflowExecutionStatus.COMPLETED
        )
        execution.status = final_execution_status

        execution_log.append(
            f"Execution '{execution.execution_id}' finished with status '{final_execution_status.value}' "
            f"at {datetime.now(timezone.utc).isoformat()}."
        )

        return WorkflowExecutionResult(
            execution_id=execution.execution_id,
            workflow_version=execution.workflow_version,
            correlation_id=execution.correlation_id,
            status=final_execution_status,
            tasks=sorted_tasks,
            results=results,
            completed_at=datetime.now(timezone.utc),
            execution_log=execution_log,
        )


class DurableWorkflowRunner:
    """
    Authoritative PostgreSQL-backed durable workflow execution runner (ADR-009 Slice 4).
    Coordinates multi-agent workflows by:
    1. Durably persisting the execution DAG and task definitions.
    2. Progressing tasks through strictly validated lifecycle transitions in short database transactions.
    3. Concurrently dispatching ready tasks to registered agents up to max_concurrency.
    4. NEVER holding database connections open across external agent execution calls.
    5. Persisting task completion outcomes, results, errors, and unblocking downstream dependencies.
    6. Preventing downstream execution on prerequisite failure (marking dependent tasks CANCELLED).
    7. Atomically finalizing the execution root in PostgreSQL upon completion.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        repository: Optional[WorkflowExecutionRepository] = None,
        dispatch_adapter: Optional[OrchestratorDispatchAdapter] = None,
        registry: Optional[AgentRegistry] = None,
        max_concurrency: int = 4,
    ):
        self._session_factory = session_factory
        self._repo = repository or WorkflowExecutionRepository()
        self._adapter = dispatch_adapter or OrchestratorDispatchAdapter()
        self._registry = registry or get_agent_registry()
        self._max_concurrency = max(1, max_concurrency)

    async def run(
        self,
        execution: WorkflowExecution,
        timeout_override: Optional[float] = None,
    ) -> WorkflowExecutionResult:
        """
        Executes a workflow execution graph with authoritative database persistence.
        Durably persists the execution if not already created, then executes.
        """
        # Step 1: Pre-flight validation of the entire task graph
        validate_task_dependencies(tasks=execution.tasks, registry=self._registry)

        # Step 2: Durably persist the execution graph in a short transaction if not already created
        async with self._session_factory() as session:
            existing = await self._repo.get_execution(execution.execution_id, session)
            if not existing:
                execution.status = WorkflowExecutionStatus.RUNNING
                await self._repo.create_execution(execution, session)
                await self._repo.claim_execution(execution.execution_id, "direct-runner", session)
            await session.commit()

        return await self.execute_existing(execution.execution_id, timeout_override=timeout_override)

    async def execute_existing(
        self,
        execution_id: str,
        timeout_override: Optional[float] = None,
        worker_id: Optional[str] = None,
    ) -> WorkflowExecutionResult:
        """
        Executes an already-persisted workflow execution graph from PostgreSQL.
        Used by background workers after claiming the execution.
        Transactions are kept short and strictly isolated from external agent calls.
        """
        async with self._session_factory() as session:
            execution = await self._repo.get_execution(execution_id, session)
            if not execution:
                raise ValueError(f"Workflow execution '{execution_id}' does not exist.")
            task_models = await self._repo.get_task_models(execution_id, session)

        validate_task_dependencies(tasks=execution.tasks, registry=self._registry)

        now = datetime.now(timezone.utc)
        execution_log: List[str] = [
            f"Execution '{execution.execution_id}' processing started at {now.isoformat()}."
        ]

        task_map: Dict[str, WorkflowTask] = {t.task_id: t for t in execution.tasks}
        task_version_map: Dict[str, int] = {tm.task_id: tm.version for tm in task_models}
        task_status_map: Dict[str, WorkflowTaskStatus] = {
            tm.task_id: WorkflowTaskStatus(tm.status) for tm in task_models
        }
        results: Dict[str, TaskResult] = {}
        dispatched_tasks: Set[str] = {
            tm.task_id
            for tm in task_models
            if tm.status in ("running", "succeeded", "failed", "cancelled")
        }

        lock = asyncio.Lock()
        semaphore = asyncio.Semaphore(self._max_concurrency)
        step_counter = 0

        while True:
            batch_to_dispatch: List[tuple[WorkflowTask, TaskAssignment]] = []

            async with lock:
                # Check for blocked downstream tasks whose prerequisites failed or were cancelled
                for task in execution.tasks:
                    if task_status_map[task.task_id] in (WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY):
                        prereq_failed = False
                        failing_prereq_id = ""
                        for dep in task.dependencies:
                            dep_st = task_status_map.get(dep.task_id)
                            if dep_st in (WorkflowTaskStatus.FAILED, WorkflowTaskStatus.CANCELLED):
                                prereq_failed = True
                                failing_prereq_id = dep.task_id
                                break

                        if prereq_failed:
                            # Durably persist CANCELLED transition in a short transaction
                            op_id_cancel = f"op-cancel-{execution.execution_id}-{task.task_id}"
                            cur_st = task_status_map[task.task_id]
                            cur_v = task_version_map[task.task_id]
                            reason = f"Cancelled: Prerequisite task '{failing_prereq_id}' failed or was cancelled."

                            async with self._session_factory() as session:
                                updated_task = await self._repo.transition_task(
                                    execution_id=execution.execution_id,
                                    task_id=task.task_id,
                                    expected_status=cur_st,
                                    target_status=WorkflowTaskStatus.CANCELLED,
                                    expected_version=cur_v,
                                    operation_id=op_id_cancel,
                                    session=session,
                                    error_message=reason,
                                    worker_id=worker_id,
                                )
                                await session.commit()

                            task_version_map[task.task_id] = updated_task.version
                            task_status_map[task.task_id] = WorkflowTaskStatus.CANCELLED
                            task.status = WorkflowTaskStatus.CANCELLED
                            task.result = TaskResult(
                                task_id=task.task_id,
                                execution_id=execution.execution_id,
                                agent_id=task.agent_id,
                                correlation_id=execution.correlation_id,
                                status=WorkflowTaskStatus.CANCELLED,
                                error=reason,
                                completed_at=datetime.now(timezone.utc),
                            )
                            results[task.task_id] = task.result
                            execution_log.append(f"Task '{task.task_id}' CANCELLED due to failed prerequisite '{failing_prereq_id}'.")

                # Check termination: are all tasks in a terminal state?
                all_terminal = all(
                    task_status_map[t.task_id] in (
                        WorkflowTaskStatus.SUCCEEDED,
                        WorkflowTaskStatus.FAILED,
                        WorkflowTaskStatus.CANCELLED,
                    )
                    for t in execution.tasks
                )
                if all_terminal:
                    break

                # Query eligible ready tasks authoritatively from the repository
                async with self._session_factory() as session:
                    eligible_models = await self._repo.get_eligible_tasks(execution.execution_id, session)

                ready_tasks = [
                    task_map[m.task_id]
                    for m in eligible_models
                    if m.task_id not in dispatched_tasks
                    and task_status_map[m.task_id] in (WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY)
                ]

                # If no tasks are ready and not all are terminal, the DAG is stalled with unmet dependencies
                if not ready_tasks:
                    for t in execution.tasks:
                        if task_status_map[t.task_id] in (WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY):
                            op_id_stall = f"op-stall-{execution.execution_id}-{t.task_id}"
                            cur_st = task_status_map[t.task_id]
                            cur_v = task_version_map[t.task_id]
                            stall_reason = "Cancelled: Workflow stalled with unmet dependencies."

                            async with self._session_factory() as session:
                                updated_task = await self._repo.transition_task(
                                    execution_id=execution.execution_id,
                                    task_id=t.task_id,
                                    expected_status=cur_st,
                                    target_status=WorkflowTaskStatus.CANCELLED,
                                    expected_version=cur_v,
                                    operation_id=op_id_stall,
                                    session=session,
                                    error_message=stall_reason,
                                    worker_id=worker_id,
                                )
                                await session.commit()

                            task_version_map[t.task_id] = updated_task.version
                            task_status_map[t.task_id] = WorkflowTaskStatus.CANCELLED
                            t.status = WorkflowTaskStatus.CANCELLED
                            t.result = TaskResult(
                                task_id=t.task_id,
                                execution_id=execution.execution_id,
                                agent_id=t.agent_id,
                                correlation_id=execution.correlation_id,
                                status=WorkflowTaskStatus.CANCELLED,
                                error=stall_reason,
                                completed_at=datetime.now(timezone.utc),
                            )
                            results[t.task_id] = t.result
                            execution_log.append(f"Task '{t.task_id}' CANCELLED due to unsatisfied dependencies.")
                    break

                # Prepare assignments and persist transitions: PENDING -> READY (if pending) -> ASSIGNED
                for task in ready_tasks:
                    dispatched_tasks.add(task.task_id)
                    step_counter += 1

                    cur_st = task_status_map[task.task_id]
                    cur_v = task_version_map[task.task_id]

                    async with self._session_factory() as session:
                        if cur_st == WorkflowTaskStatus.PENDING:
                            op_id_ready = f"op-ready-{execution.execution_id}-{task.task_id}-{step_counter}"
                            upd_ready = await self._repo.transition_task(
                                execution_id=execution.execution_id,
                                task_id=task.task_id,
                                expected_status=WorkflowTaskStatus.PENDING,
                                target_status=WorkflowTaskStatus.READY,
                                expected_version=cur_v,
                                operation_id=op_id_ready,
                                session=session,
                                worker_id=worker_id,
                            )
                            cur_v = upd_ready.version
                            cur_st = WorkflowTaskStatus.READY

                        op_id_asg = f"op-assign-{execution.execution_id}-{task.task_id}-{step_counter}"
                        upd_asg = await self._repo.transition_task(
                            execution_id=execution.execution_id,
                            task_id=task.task_id,
                            expected_status=WorkflowTaskStatus.READY,
                            target_status=WorkflowTaskStatus.ASSIGNED,
                            expected_version=cur_v,
                            operation_id=op_id_asg,
                            session=session,
                            worker_id=worker_id,
                        )
                        await session.commit()

                    task_version_map[task.task_id] = upd_asg.version
                    task_status_map[task.task_id] = WorkflowTaskStatus.ASSIGNED
                    task.status = WorkflowTaskStatus.ASSIGNED

                    context = AgentExecutionContext(
                        correlation_id=execution.correlation_id,
                        task_id=task.task_id,
                        analysis_id=execution.metadata.get("analysis_id"),
                        triggered_by_user_id=execution.metadata.get("triggered_by_user_id", "orchestrator"),
                        deadline_utc=task.parameters.get("deadline_utc") or execution.metadata.get("deadline_utc"),
                    )

                    resolved_params = dict(task.parameters)
                    if task.parameters.get("resolve_upstream_outputs") or "workflowOutputs" in task.parameters:
                        upstream_outputs: Dict[str, Any] = {}
                        for dep in task.dependencies:
                            dep_result = results.get(dep.task_id)
                            if dep_result and dep_result.response and dep_result.response.data:
                                upstream_payload = dict(dep_result.response.data)
                                if dep_result.response.evidence_findings and "findings" not in upstream_payload:
                                    upstream_payload["findings"] = [
                                        f.model_dump(mode="json", by_alias=True)
                                        for f in dep_result.response.evidence_findings
                                    ]
                                upstream_outputs[dep_result.agent_id] = upstream_payload
                        # If explicit overrides were passed in workflowOutputs, apply them on top
                        explicit_overrides = dict(task.parameters.get("workflowOutputs") or {})
                        upstream_outputs.update(explicit_overrides)
                        if upstream_outputs:
                            resolved_params["workflowOutputs"] = upstream_outputs

                    request = AgentTaskRequest(
                        task_type=task.task_type,
                        context=context,
                        parameters=resolved_params,
                        analysis_context=resolved_params.get("analysis_context"),
                    )

                    assignment = TaskAssignment(
                        assignment_id=f"asg-{execution.execution_id}-{task.task_id}",
                        execution_id=execution.execution_id,
                        task_id=task.task_id,
                        agent_id=task.agent_id,
                        correlation_id=execution.correlation_id,
                        step_order=step_counter,
                        request=request,
                    )

                    batch_to_dispatch.append((task, assignment))
                    execution_log.append(f"Task '{task.task_id}' assigned to agent '{task.agent_id}' (Step {step_counter}).")

            # Execute batch tasks with bounded concurrency
            async def execute_task_wrapper(t: WorkflowTask, asg: TaskAssignment) -> None:
                async with semaphore:
                    # 1. Short DB transaction: transition ASSIGNED -> RUNNING
                    async with lock:
                        cur_v = task_version_map[t.task_id]

                    op_id_run = f"op-run-{execution.execution_id}-{t.task_id}-{asg.step_order}"
                    async with self._session_factory() as session:
                        upd_run = await self._repo.transition_task(
                            execution_id=execution.execution_id,
                            task_id=t.task_id,
                            expected_status=WorkflowTaskStatus.ASSIGNED,
                            target_status=WorkflowTaskStatus.RUNNING,
                            expected_version=cur_v,
                            operation_id=op_id_run,
                            session=session,
                            worker_id=worker_id,
                        )
                        await session.commit()

                    async with lock:
                        task_version_map[t.task_id] = upd_run.version
                        task_status_map[t.task_id] = WorkflowTaskStatus.RUNNING
                        t.status = WorkflowTaskStatus.RUNNING
                        execution_log.append(f"Task '{t.task_id}' started execution (RUNNING).")

                    # 2. DISPATCH CALL TO AGENT DISPATCHER (STRICTLY OUTSIDE DB TRANSACTION)
                    task_result = await self._adapter.dispatch_assignment(
                        assignment=asg,
                        db=None,
                        timeout_override=timeout_override,
                    )

                    # 3. Short DB transaction: persist confirmed outcome SUCCEEDED or FAILED
                    target_st = (
                        WorkflowTaskStatus.SUCCEEDED
                        if task_result.status == WorkflowTaskStatus.SUCCEEDED
                        else WorkflowTaskStatus.FAILED
                    )
                    is_ambiguous = (task_result.status == WorkflowTaskStatus.FAILED and "timeout" in (task_result.error or "").lower())

                    async with lock:
                        cur_v = task_version_map[t.task_id]

                    op_id_done = f"op-done-{execution.execution_id}-{t.task_id}-{asg.step_order}"
                    async with self._session_factory() as session:
                        upd_done = await self._repo.transition_task(
                            execution_id=execution.execution_id,
                            task_id=t.task_id,
                            expected_status=WorkflowTaskStatus.RUNNING,
                            target_status=target_st,
                            expected_version=cur_v,
                            operation_id=op_id_done,
                            session=session,
                            result=task_result,
                            is_ambiguous=is_ambiguous,
                            error_message=task_result.error,
                            worker_id=worker_id,
                        )
                        await session.commit()

                    async with lock:
                        task_version_map[t.task_id] = upd_done.version
                        task_status_map[t.task_id] = target_st
                        t.status = target_st
                        t.result = task_result
                        results[t.task_id] = task_result
                        execution_log.append(
                            f"Task '{t.task_id}' completed with status '{target_st.value}'"
                            + (f" (Error: {task_result.error})" if task_result.error else ".")
                        )

            await asyncio.gather(*[execute_task_wrapper(t, asg) for t, asg in batch_to_dispatch])

        # Step 4: Finalize execution in a short database transaction
        has_failures = any(
            task_status_map[t.task_id] in (WorkflowTaskStatus.FAILED, WorkflowTaskStatus.CANCELLED)
            for t in execution.tasks
        )
        final_execution_status = (
            WorkflowExecutionStatus.FAILED if has_failures else WorkflowExecutionStatus.COMPLETED
        )
        execution.status = final_execution_status

        async with self._session_factory() as session:
            ver_stmt = select(WorkflowExecutionModel.version).where(WorkflowExecutionModel.id == execution.execution_id)
            current_exec_ver = (await session.execute(ver_stmt)).scalar() or 1

            await self._repo.finalize_execution(
                execution_id=execution.execution_id,
                final_status=final_execution_status,
                expected_version=current_exec_ver,
                session=session,
                worker_id=worker_id,
            )
            await session.commit()

        # Deterministic result sorting by DAG depth and task ID
        depths = compute_task_depths(execution.tasks)
        sorted_tasks = sorted(execution.tasks, key=lambda t: (depths.get(t.task_id, 0), t.task_id))

        execution_log.append(
            f"Execution '{execution.execution_id}' durably finalized with status '{final_execution_status.value}' "
            f"at {datetime.now(timezone.utc).isoformat()}."
        )

        return WorkflowExecutionResult(
            execution_id=execution.execution_id,
            workflow_version=execution.workflow_version,
            correlation_id=execution.correlation_id,
            status=final_execution_status,
            tasks=sorted_tasks,
            results=results,
            completed_at=datetime.now(timezone.utc),
            execution_log=execution_log,
        )
