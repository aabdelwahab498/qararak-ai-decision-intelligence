import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import and_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.orchestration.contract import (
    TaskAssignment,
    TaskDependency,
    TaskResult,
    WorkflowExecution,
    WorkflowExecutionStatus,
    WorkflowTask,
    WorkflowTaskStatus,
)
from app.orchestration.exceptions import (
    IdempotencyPayloadMismatchError,
    InvalidTaskTransitionError,
    StaleTaskStateError,
    WorkerFencedError,
    WorkflowValidationError,
)
from app.orchestration.planner import validate_task_transition
from app.models.orchestration import (
    WorkflowExecutionModel,
    WorkflowTaskModel,
    WorkflowTaskDependencyModel,
    WorkflowTaskTransitionModel,
)

logger = logging.getLogger("orchestration.repository")


def compute_payload_fingerprint(parameters: Dict[str, Any]) -> str:
    """Computes a deterministic SHA-256 fingerprint of task parameters."""
    canonical_json = json.dumps(parameters or {}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical_json.encode("utf-8")).hexdigest()


class WorkflowExecutionRepository:
    """
    Authoritative relational repository for Central Orchestrator state.
    Provides atomic transactional persistence, decoupled optimistic concurrency control (OCC),
    idempotent transition replays, and append-only operational audit logging.
    """

    async def create_execution(
        self,
        execution: WorkflowExecution,
        session: AsyncSession,
    ) -> WorkflowExecution:
        """
        Atomically persists a workflow execution graph, tasks, dependencies,
        and initial PENDING transition records in PostgreSQL.
        """
        now = datetime.now(timezone.utc)

        # 1. Execution root row
        exec_model = WorkflowExecutionModel(
            id=execution.execution_id,
            workflow_version=execution.workflow_version,
            correlation_id=execution.correlation_id,
            status=execution.status.value,
            version=1,
            metadata_=execution.metadata or {},
            created_at=now,
            updated_at=now,
        )
        session.add(exec_model)

        # 2. Task rows
        for step_idx, task in enumerate(execution.tasks, start=1):
            fingerprint = compute_payload_fingerprint(task.parameters)
            task_model = WorkflowTaskModel(
                execution_id=execution.execution_id,
                task_id=task.task_id,
                agent_id=task.agent_id,
                task_type=task.task_type,
                status=task.status.value,
                step_order=step_idx,
                version=1,
                attempt_number=0,
                payload_fingerprint=fingerprint,
                parameters=task.parameters or {},
                is_ambiguous_outcome=False,
                created_at=now,
                updated_at=now,
            )
            session.add(task_model)

            # 3. Dependencies
            for dep in task.dependencies:
                dep_model = WorkflowTaskDependencyModel(
                    execution_id=execution.execution_id,
                    task_id=task.task_id,
                    prerequisite_task_id=dep.task_id,
                    required_status=dep.required_status.value,
                )
                session.add(dep_model)

            # 4. Initial transition record in operational ledger
            init_transition = WorkflowTaskTransitionModel(
                execution_id=execution.execution_id,
                task_id=task.task_id,
                attempt_number=0,
                from_status="none",
                to_status=task.status.value,
                operation_id=f"op-init-{execution.execution_id}-{task.task_id}",
                metadata_={"stepOrder": step_idx, "payload_fingerprint": fingerprint},
                transitioned_at=now,
            )
            session.add(init_transition)

        await session.flush()
        return execution

    async def get_execution(
        self,
        execution_id: str,
        session: AsyncSession,
    ) -> Optional[WorkflowExecution]:
        """
        Loads the authoritative workflow execution state from PostgreSQL,
        reconstructing typed domain models including confirmed results.
        """
        # Fetch root
        exec_stmt = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == execution_id)
        exec_res = await session.execute(exec_stmt)
        exec_model = exec_res.scalars().first()
        if not exec_model:
            return None

        # Fetch tasks
        tasks_stmt = (
            select(WorkflowTaskModel)
            .where(WorkflowTaskModel.execution_id == execution_id)
            .order_by(WorkflowTaskModel.step_order, WorkflowTaskModel.task_id)
        )
        tasks_res = await session.execute(tasks_stmt)
        task_models = tasks_res.scalars().all()

        # Fetch dependencies
        deps_stmt = select(WorkflowTaskDependencyModel).where(WorkflowTaskDependencyModel.execution_id == execution_id)
        deps_res = await session.execute(deps_stmt)
        dep_models = deps_res.scalars().all()

        deps_by_task: Dict[str, List[TaskDependency]] = {}
        for dep in dep_models:
            deps_by_task.setdefault(dep.task_id, []).append(
                TaskDependency(task_id=dep.prerequisite_task_id, required_status=WorkflowTaskStatus(dep.required_status))
            )

        tasks: List[WorkflowTask] = []
        for tm in task_models:
            task_result: Optional[TaskResult] = None
            if tm.result_status:
                resp = None
                if tm.result_data:
                    from app.agents.contract import AgentTaskResponse
                    resp = AgentTaskResponse(
                        task_id=tm.task_id,
                        agent_id=tm.agent_id,
                        agent_version="1.0.0",
                        status="succeeded" if tm.result_status == "succeeded" else "failed",
                        data=tm.result_data,
                    )
                task_result = TaskResult(
                    task_id=tm.task_id,
                    execution_id=tm.execution_id,
                    agent_id=tm.agent_id,
                    correlation_id=exec_model.correlation_id,
                    status=WorkflowTaskStatus(tm.result_status),
                    response=resp,
                    error=tm.result_error,
                    completed_at=tm.completed_at or tm.updated_at,
                )

            tasks.append(
                WorkflowTask(
                    task_id=tm.task_id,
                    agent_id=tm.agent_id,
                    task_type=tm.task_type,
                    parameters=tm.parameters,
                    status=WorkflowTaskStatus(tm.status),
                    dependencies=deps_by_task.get(tm.task_id, []),
                    result=task_result,
                )
            )

        return WorkflowExecution(
            execution_id=exec_model.id,
            workflow_version=exec_model.workflow_version,
            correlation_id=exec_model.correlation_id,
            status=WorkflowExecutionStatus(exec_model.status),
            tasks=tasks,
            metadata=exec_model.metadata_,
            created_at=exec_model.created_at,
            updated_at=exec_model.updated_at,
        )

    async def get_task_models(
        self,
        execution_id: str,
        session: AsyncSession,
    ) -> List[WorkflowTaskModel]:
        """Queries raw task persistence models for detailed API inspection."""
        stmt = (
            select(WorkflowTaskModel)
            .where(WorkflowTaskModel.execution_id == execution_id)
            .order_by(WorkflowTaskModel.step_order, WorkflowTaskModel.task_id)
        )
        return list((await session.execute(stmt)).scalars().all())

    async def get_task_dependencies(
        self,
        execution_id: str,
        session: AsyncSession,
    ) -> List[WorkflowTaskDependencyModel]:
        """Queries raw task dependencies for an execution."""
        stmt = (
            select(WorkflowTaskDependencyModel)
            .where(WorkflowTaskDependencyModel.execution_id == execution_id)
            .order_by(WorkflowTaskDependencyModel.task_id, WorkflowTaskDependencyModel.prerequisite_task_id)
        )
        return list((await session.execute(stmt)).scalars().all())

    async def transition_task(
        self,
        execution_id: str,
        task_id: str,
        expected_status: WorkflowTaskStatus,
        target_status: WorkflowTaskStatus,
        expected_version: int,
        operation_id: str,
        session: AsyncSession,
        attempt_number: Optional[int] = None,
        payload_fingerprint: Optional[str] = None,
        result: Optional[TaskResult] = None,
        is_ambiguous: bool = False,
        error_message: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        worker_id: Optional[str] = None,
    ) -> WorkflowTaskModel:
        """
        Atomically updates task status with OCC validation and inserts an immutable transition record.
        - Checks worker ownership and lease validity if worker_id is provided, preventing stale workers from committing outcomes.
        - Checks idempotency: validates operation_id, attempt_number, target_status, payload fingerprint,
          and recorded outcome (error message and result status). Replays on match; raises IdempotencyPayloadMismatchError
          on any conflict.
        - Validates state transition lifecycle against VALID_TASK_TRANSITIONS.
        - Validates OCC version preconditions, querying fresh database state if conditional update yields rowcount==0.
        - Keeps transactions short and strictly isolated.
        """
        now = datetime.now(timezone.utc)

        # 0. Worker Ownership & Lease Fencing Check (Fencing stale worker commits)
        if worker_id is not None:
            exec_check_stmt = (
                select(WorkflowExecutionModel)
                .where(WorkflowExecutionModel.id == execution_id)
                .execution_options(populate_existing=True)
            )
            exec_row = (await session.execute(exec_check_stmt)).scalars().first()
            if not exec_row:
                raise NotFoundError("WorkflowExecution", execution_id)

            if exec_row.status != "running":
                raise WorkerFencedError(
                    execution_id=execution_id,
                    worker_id=worker_id,
                    current_owner=(exec_row.metadata_ or {}).get("worker_id"),
                    reason=f"Fencing violation: Execution '{execution_id}' is in status '{exec_row.status}', not 'running'. Stale worker '{worker_id}' cannot commit task outcomes.",
                )

            meta = exec_row.metadata_ or {}
            current_owner = meta.get("worker_id") or meta.get("claimed_by")
            if current_owner and current_owner != worker_id:
                raise WorkerFencedError(
                    execution_id=execution_id,
                    worker_id=worker_id,
                    current_owner=current_owner,
                    reason=f"Fencing violation: Worker '{worker_id}' ownership lost to '{current_owner}'. Stale worker cannot commit task outcomes.",
                )

            lease_expires_str = meta.get("lease_expires_at")
            if lease_expires_str:
                try:
                    lease_expires = datetime.fromisoformat(lease_expires_str)
                    if now > lease_expires:
                        raise WorkerFencedError(
                            execution_id=execution_id,
                            worker_id=worker_id,
                            current_owner=current_owner,
                            reason=f"Fencing violation: Worker '{worker_id}' lease expired at {lease_expires_str} (current time: {now.isoformat()}). Stale worker cannot commit task outcomes.",
                        )
                except (ValueError, TypeError):
                    pass

        # 1. Idempotency Check: Was this operation_id already recorded for this task?
        existing_op_stmt = select(WorkflowTaskTransitionModel).where(
            and_(
                WorkflowTaskTransitionModel.execution_id == execution_id,
                WorkflowTaskTransitionModel.task_id == task_id,
                WorkflowTaskTransitionModel.operation_id == operation_id,
            )
        )
        existing_op = (await session.execute(existing_op_stmt)).scalars().first()
        if existing_op:
            # Retrieve current task state for authoritative identity checks
            current_task_stmt = (
                select(WorkflowTaskModel)
                .where(
                    and_(WorkflowTaskModel.execution_id == execution_id, WorkflowTaskModel.task_id == task_id)
                )
                .execution_options(populate_existing=True)
            )
            current_task = (await session.execute(current_task_stmt)).scalars().first()
            if not current_task:
                raise NotFoundError("WorkflowTask", f"{execution_id}/{task_id}")

            # 1a. Validate target status
            if existing_op.to_status != target_status.value:
                raise IdempotencyPayloadMismatchError(
                    execution_id=execution_id,
                    task_id=task_id,
                    expected_fingerprint=f"target_status={existing_op.to_status}",
                    actual_fingerprint=f"target_status={target_status.value}",
                )

            # 1b. Validate attempt identity
            if attempt_number is not None and existing_op.attempt_number != attempt_number:
                raise IdempotencyPayloadMismatchError(
                    execution_id=execution_id,
                    task_id=task_id,
                    expected_fingerprint=f"attempt_number={existing_op.attempt_number}",
                    actual_fingerprint=f"attempt_number={attempt_number}",
                )

            # 1c. Validate payload fingerprint (falling back to task payload_fingerprint so omitting it cannot bypass)
            effective_fingerprint = (
                payload_fingerprint
                or (metadata.get("payload_fingerprint") if metadata else None)
                or current_task.payload_fingerprint
            )
            recorded_fingerprint = (existing_op.metadata_ or {}).get("payload_fingerprint")
            if recorded_fingerprint and effective_fingerprint != recorded_fingerprint:
                raise IdempotencyPayloadMismatchError(
                    execution_id=execution_id,
                    task_id=task_id,
                    expected_fingerprint=f"payload_fingerprint={recorded_fingerprint}",
                    actual_fingerprint=f"payload_fingerprint={effective_fingerprint}",
                )

            # 1d. Validate recorded outcome (error message and result status)
            incoming_error = error_message or (result.error if result else None)
            recorded_error = existing_op.error_message
            if (incoming_error or None) != (recorded_error or None):
                raise IdempotencyPayloadMismatchError(
                    execution_id=execution_id,
                    task_id=task_id,
                    expected_fingerprint=f"error_message={recorded_error}",
                    actual_fingerprint=f"error_message={incoming_error}",
                )

            recorded_result_status = (existing_op.metadata_ or {}).get("result_status")
            incoming_result_status = result.status.value if (result and result.status) else None
            if (incoming_result_status or None) != (recorded_result_status or None):
                raise IdempotencyPayloadMismatchError(
                    execution_id=execution_id,
                    task_id=task_id,
                    expected_fingerprint=f"result_status={recorded_result_status}",
                    actual_fingerprint=f"result_status={incoming_result_status}",
                )

            # Valid idempotent replay: return current task model from fresh DB state
            return current_task

        # 2. State Machine Rule Check
        validate_task_transition(
            current_status=expected_status,
            target_status=target_status,
            task_id=task_id,
        )

        # 3. Retrieve current row to verify version and status
        check_stmt = (
            select(WorkflowTaskModel)
            .where(
                and_(WorkflowTaskModel.execution_id == execution_id, WorkflowTaskModel.task_id == task_id)
            )
            .execution_options(populate_existing=True)
        )
        current_task = (await session.execute(check_stmt)).scalars().first()
        if not current_task:
            raise NotFoundError("WorkflowTask", f"{execution_id}/{task_id}")

        if current_task.version != expected_version:
            raise StaleTaskStateError(
                execution_id=execution_id,
                task_id=task_id,
                expected_version=expected_version,
                actual_version=current_task.version,
                expected_status=expected_status.value,
                actual_status=current_task.status,
            )

        if current_task.status != expected_status.value:
            raise InvalidTaskTransitionError(
                current_status=WorkflowTaskStatus(current_task.status),
                target_status=target_status,
                task_id=task_id,
            )

        # 4. Atomic conditional update with version increment
        new_attempt_number = attempt_number if attempt_number is not None else current_task.attempt_number
        if attempt_number is None and target_status == WorkflowTaskStatus.RUNNING:
            new_attempt_number = current_task.attempt_number + 1

        update_values: Dict[str, Any] = {
            "status": target_status.value,
            "version": current_task.version + 1,
            "attempt_number": new_attempt_number,
            "is_ambiguous_outcome": is_ambiguous,
            "updated_at": now,
        }

        if target_status == WorkflowTaskStatus.ASSIGNED:
            update_values["assigned_at"] = now
        elif target_status == WorkflowTaskStatus.RUNNING:
            update_values["started_at"] = now
        elif target_status in (WorkflowTaskStatus.SUCCEEDED, WorkflowTaskStatus.FAILED, WorkflowTaskStatus.CANCELLED):
            update_values["completed_at"] = now
            if result:
                update_values["result_status"] = result.status.value
                if result.response:
                    update_values["result_data"] = result.response.data
                update_values["result_error"] = result.error or error_message
            elif error_message:
                update_values["result_status"] = target_status.value
                update_values["result_error"] = error_message

        update_stmt = (
            update(WorkflowTaskModel)
            .where(
                and_(
                    WorkflowTaskModel.execution_id == execution_id,
                    WorkflowTaskModel.task_id == task_id,
                    WorkflowTaskModel.version == expected_version,
                    WorkflowTaskModel.status == expected_status.value,
                )
            )
            .values(**update_values)
        )

        res = await session.execute(update_stmt)
        if res.rowcount == 0:
            # Query fresh committed state directly from database, bypassing stale session identity map
            fresh_stmt = (
                select(WorkflowTaskModel.version, WorkflowTaskModel.status)
                .where(
                    and_(
                        WorkflowTaskModel.execution_id == execution_id,
                        WorkflowTaskModel.task_id == task_id,
                    )
                )
                .execution_options(populate_existing=True)
            )
            fresh_row = (await session.execute(fresh_stmt)).first()
            actual_version = fresh_row[0] if fresh_row else None
            actual_status = fresh_row[1] if fresh_row else None

            raise StaleTaskStateError(
                execution_id=execution_id,
                task_id=task_id,
                expected_version=expected_version,
                actual_version=actual_version,
                expected_status=expected_status.value,
                actual_status=actual_status,
            )

        # 5. Insert operational transition journal entry
        transition_meta = dict(metadata or {})
        resolved_fingerprint = (
            payload_fingerprint
            or transition_meta.get("payload_fingerprint")
            or current_task.payload_fingerprint
        )
        if resolved_fingerprint:
            transition_meta["payload_fingerprint"] = resolved_fingerprint
        if result and result.status:
            transition_meta["result_status"] = result.status.value
        if result and result.response and result.response.data:
            transition_meta["result_data"] = result.response.data
        if is_ambiguous:
            transition_meta["is_ambiguous"] = True

        transition_entry = WorkflowTaskTransitionModel(
            execution_id=execution_id,
            task_id=task_id,
            attempt_number=new_attempt_number,
            from_status=expected_status.value,
            to_status=target_status.value,
            error_message=error_message or (result.error if result else None),
            operation_id=operation_id,
            metadata_=transition_meta,
            transitioned_at=now,
        )
        session.add(transition_entry)

        await session.flush()

        # Reload updated model
        updated_task = (await session.execute(check_stmt)).scalars().one()
        return updated_task

    async def get_eligible_tasks(
        self,
        execution_id: str,
        session: AsyncSession,
    ) -> List[WorkflowTaskModel]:
        """
        Authoritatively queries tasks ready for execution:
        Tasks in PENDING or READY status whose dependencies are all SUCCEEDED.
        """
        # Fetch non-terminal tasks
        stmt = (
            select(WorkflowTaskModel)
            .where(
                and_(
                    WorkflowTaskModel.execution_id == execution_id,
                    WorkflowTaskModel.status.in_(["pending", "ready"]),
                )
            )
            .order_by(WorkflowTaskModel.step_order, WorkflowTaskModel.task_id)
        )
        candidate_tasks = (await session.execute(stmt)).scalars().all()

        # Fetch all tasks status for this execution to check dependencies
        all_tasks_stmt = select(WorkflowTaskModel.task_id, WorkflowTaskModel.status).where(
            WorkflowTaskModel.execution_id == execution_id
        )
        task_status_map = dict((await session.execute(all_tasks_stmt)).all())

        # Fetch all dependencies for candidates
        deps_stmt = select(WorkflowTaskDependencyModel).where(
            WorkflowTaskDependencyModel.execution_id == execution_id
        )
        all_deps = (await session.execute(deps_stmt)).scalars().all()

        deps_by_task: Dict[str, List[WorkflowTaskDependencyModel]] = {}
        for d in all_deps:
            deps_by_task.setdefault(d.task_id, []).append(d)

        eligible: List[WorkflowTaskModel] = []
        for task in candidate_tasks:
            task_deps = deps_by_task.get(task.task_id, [])
            all_satisfied = True
            for dep in task_deps:
                prereq_status = task_status_map.get(dep.prerequisite_task_id)
                if prereq_status != dep.required_status:
                    all_satisfied = False
                    break

            if all_satisfied:
                eligible.append(task)

        return eligible

    async def finalize_execution(
        self,
        execution_id: str,
        final_status: WorkflowExecutionStatus,
        expected_version: int,
        session: AsyncSession,
        worker_id: Optional[str] = None,
    ) -> WorkflowExecutionModel:
        """
        Atomically updates the top-level workflow_executions record.
        Fences against stale worker finalization if worker_id is provided.
        """
        now = datetime.now(timezone.utc)

        # 0. Worker Ownership & Lease Fencing Check
        if worker_id is not None:
            exec_check_stmt = (
                select(WorkflowExecutionModel)
                .where(WorkflowExecutionModel.id == execution_id)
                .execution_options(populate_existing=True)
            )
            exec_row = (await session.execute(exec_check_stmt)).scalars().first()
            if not exec_row:
                raise NotFoundError("WorkflowExecution", execution_id)

            meta = exec_row.metadata_ or {}
            current_owner = meta.get("worker_id") or meta.get("claimed_by")
            if current_owner and current_owner != worker_id:
                raise WorkerFencedError(
                    execution_id=execution_id,
                    worker_id=worker_id,
                    current_owner=current_owner,
                    reason=f"Fencing violation: Worker '{worker_id}' ownership lost to '{current_owner}'. Stale worker cannot finalize execution.",
                )

            lease_expires_str = meta.get("lease_expires_at")
            if lease_expires_str:
                try:
                    lease_expires = datetime.fromisoformat(lease_expires_str)
                    if now > lease_expires:
                        raise WorkerFencedError(
                            execution_id=execution_id,
                            worker_id=worker_id,
                            current_owner=current_owner,
                            reason=f"Fencing violation: Worker '{worker_id}' lease expired at {lease_expires_str}. Stale worker cannot finalize execution.",
                        )
                except (ValueError, TypeError):
                    pass

        stmt = (
            update(WorkflowExecutionModel)
            .where(
                and_(
                    WorkflowExecutionModel.id == execution_id,
                    WorkflowExecutionModel.version == expected_version,
                )
            )
            .values(
                status=final_status.value,
                version=expected_version + 1,
                updated_at=now,
            )
        )
        res = await session.execute(stmt)
        if res.rowcount == 0:
            fresh_root_stmt = (
                select(WorkflowExecutionModel.version, WorkflowExecutionModel.status)
                .where(WorkflowExecutionModel.id == execution_id)
                .execution_options(populate_existing=True)
            )
            fresh_root = (await session.execute(fresh_root_stmt)).first()
            actual_version = fresh_root[0] if fresh_root else None
            actual_status = fresh_root[1] if fresh_root else None
            raise StaleTaskStateError(
                execution_id=execution_id,
                task_id="workflow_root",
                expected_version=expected_version,
                actual_version=actual_version,
                expected_status=None,
                actual_status=actual_status,
            )

        get_stmt = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == execution_id)
        return (await session.execute(get_stmt)).scalars().one()

    async def claim_execution(
        self,
        execution_id: str,
        worker_id: str,
        session: AsyncSession,
        lease_duration_seconds: float = 30.0,
    ) -> Optional[WorkflowExecutionModel]:
        """
        Atomically claims an execution for background worker processing.
        Prevents two workers from claiming the same workflow simultaneously.
        Uses PostgreSQL row-level locking (SELECT ... FOR UPDATE SKIP LOCKED).
        Binds explicit worker ownership and sets lease expiration timestamp.
        Returns the claimed model, or None if already claimed or not in PENDING status.
        """
        now = datetime.now(timezone.utc)
        stmt = (
            select(WorkflowExecutionModel)
            .where(
                and_(
                    WorkflowExecutionModel.id == execution_id,
                    WorkflowExecutionModel.status == "pending",
                )
            )
        )
        if session.bind and session.bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update(skip_locked=True)

        res = await session.execute(stmt)
        exec_model = res.scalars().first()
        if not exec_model:
            return None

        lease_expires = now + timedelta(seconds=lease_duration_seconds)
        exec_model.status = "running"
        exec_model.version += 1
        meta = dict(exec_model.metadata_ or {})
        meta["claimed_by"] = worker_id
        meta["worker_id"] = worker_id
        meta["claimed_at"] = now.isoformat()
        meta["lease_expires_at"] = lease_expires.isoformat()
        meta["last_heartbeat_at"] = now.isoformat()
        exec_model.metadata_ = meta
        exec_model.updated_at = now
        await session.flush()
        return exec_model

    async def claim_next_pending(
        self,
        worker_id: str,
        session: AsyncSession,
        lease_duration_seconds: float = 30.0,
    ) -> Optional[WorkflowExecutionModel]:
        """
        Atomically claims the next pending execution in FIFO order.
        Uses PostgreSQL SKIP LOCKED to prevent lock contention between parallel workers.
        Binds explicit worker ownership and sets lease expiration timestamp.
        """
        now = datetime.now(timezone.utc)
        stmt = (
            select(WorkflowExecutionModel)
            .where(WorkflowExecutionModel.status == "pending")
            .order_by(WorkflowExecutionModel.created_at.asc())
            .limit(1)
        )
        if session.bind and session.bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update(skip_locked=True)

        res = await session.execute(stmt)
        exec_model = res.scalars().first()
        if not exec_model:
            return None

        lease_expires = now + timedelta(seconds=lease_duration_seconds)
        exec_model.status = "running"
        exec_model.version += 1
        meta = dict(exec_model.metadata_ or {})
        meta["claimed_by"] = worker_id
        meta["worker_id"] = worker_id
        meta["claimed_at"] = now.isoformat()
        meta["lease_expires_at"] = lease_expires.isoformat()
        meta["last_heartbeat_at"] = now.isoformat()
        exec_model.metadata_ = meta
        exec_model.updated_at = now
        await session.flush()
        return exec_model

    async def renew_lease(
        self,
        execution_id: str,
        worker_id: str,
        session: AsyncSession,
        lease_duration_seconds: float = 30.0,
    ) -> bool:
        """
        Renews the lease of an actively running execution owned by worker_id.
        Fails and returns False if the execution is not running or owned by another worker.
        """
        now = datetime.now(timezone.utc)
        stmt = select(WorkflowExecutionModel).where(
            and_(
                WorkflowExecutionModel.id == execution_id,
                WorkflowExecutionModel.status == "running",
            )
        )
        if session.bind and session.bind.dialect.name != "sqlite":
            stmt = stmt.with_for_update()

        exec_model = (await session.execute(stmt)).scalars().first()
        if not exec_model:
            return False

        meta = dict(exec_model.metadata_ or {})
        owning_worker = meta.get("worker_id") or meta.get("claimed_by")
        if owning_worker and owning_worker != worker_id:
            return False

        lease_expires = now + timedelta(seconds=lease_duration_seconds)
        meta["lease_expires_at"] = lease_expires.isoformat()
        meta["last_heartbeat_at"] = now.isoformat()
        exec_model.metadata_ = meta
        exec_model.updated_at = now
        await session.flush()
        return True

    async def get_executions_by_status(
        self,
        status: str,
        session: AsyncSession,
    ) -> List[WorkflowExecutionModel]:
        """Queries executions matching a specific lifecycle status."""
        stmt = (
            select(WorkflowExecutionModel)
            .where(WorkflowExecutionModel.status == status)
            .order_by(WorkflowExecutionModel.created_at.asc())
        )
        return list((await session.execute(stmt)).scalars().all())

    async def reconcile_orphaned_execution(
        self,
        execution_id: str,
        session: AsyncSession,
        current_worker_id: Optional[str] = None,
        lease_grace_seconds: float = 0.0,
        reason: str = "System restart: in-flight execution reconciled. Automatic retry rejected for safety.",
    ) -> Optional[WorkflowExecutionModel]:
        """
        Reconciles an in-flight execution after an ungraceful shutdown/restart or expired lease.
        SAFE OWNERSHIP GUARANTEE:
        - Prevents one worker from incorrectly reconciling another active worker's execution.
        - If another worker holds an active, unexpired lease (lease_expires_at > now), reconciliation is rejected.
        - Abandonment is NEVER inferred solely from 'running' status.
        CRITICAL SAFETY:
        - Does NOT automatically retry in-flight tasks whose external execution outcome is uncertain.
        - Tasks that were 'running' or 'assigned' when the process died are marked as FAILED with
          is_ambiguous_outcome=True and transition recorded in immutable journal.
        - Dependent tasks are CANCELLED.
        - Execution is finalized as FAILED.
        """
        now = datetime.now(timezone.utc)
        exec_stmt = select(WorkflowExecutionModel).where(WorkflowExecutionModel.id == execution_id)
        if session.bind and session.bind.dialect.name != "sqlite":
            exec_stmt = exec_stmt.with_for_update()

        exec_model = (await session.execute(exec_stmt)).scalars().first()
        if not exec_model or exec_model.status not in ("running", "planning"):
            return None

        meta = dict(exec_model.metadata_ or {})
        owning_worker = meta.get("worker_id") or meta.get("claimed_by")
        lease_expires_str = meta.get("lease_expires_at")

        # Lease Protection: If another active worker holds an unexpired lease, refuse to reconcile
        if lease_expires_str:
            try:
                lease_expires = datetime.fromisoformat(lease_expires_str)
                if lease_expires + timedelta(seconds=lease_grace_seconds) > now:
                    if current_worker_id and owning_worker and current_worker_id != owning_worker:
                        # Another active worker owns this execution with a valid lease
                        return None
            except Exception:
                pass

        tasks_stmt = (
            select(WorkflowTaskModel)
            .where(WorkflowTaskModel.execution_id == execution_id)
            .order_by(WorkflowTaskModel.step_order)
        )
        if session.bind and session.bind.dialect.name != "sqlite":
            tasks_stmt = tasks_stmt.with_for_update()

        task_models = list((await session.execute(tasks_stmt)).scalars().all())

        has_uncertain_tasks = False
        for tm in task_models:
            if tm.status in ("running", "assigned"):
                has_uncertain_tasks = True
                old_status = tm.status
                tm.status = "failed"
                tm.is_ambiguous_outcome = True
                tm.result_status = "failed"
                tm.result_error = (
                    f"Uncertain execution outcome: Process restarted or worker lease expired while task was in status '{old_status}'. "
                    f"Automatic retry rejected for safety."
                )
                tm.completed_at = now
                tm.version += 1
                tm.updated_at = now

                trans = WorkflowTaskTransitionModel(
                    execution_id=execution_id,
                    task_id=tm.task_id,
                    attempt_number=tm.attempt_number,
                    from_status=old_status,
                    to_status="failed",
                    error_message=tm.result_error,
                    operation_id=f"op-reconcile-restart-{execution_id}-{tm.task_id}",
                    metadata_={"reconciled_after_restart": True, "is_ambiguous_outcome": True},
                    transitioned_at=now,
                )
                session.add(trans)
            elif tm.status in ("pending", "ready"):
                old_status = tm.status
                tm.status = "cancelled"
                tm.result_status = "cancelled"
                tm.result_error = "Cancelled: Workflow halted after system restart or worker failure."
                tm.completed_at = now
                tm.version += 1
                tm.updated_at = now

                trans = WorkflowTaskTransitionModel(
                    execution_id=execution_id,
                    task_id=tm.task_id,
                    attempt_number=tm.attempt_number,
                    from_status=old_status,
                    to_status="cancelled",
                    error_message=tm.result_error,
                    operation_id=f"op-reconcile-cancel-{execution_id}-{tm.task_id}",
                    metadata_={"reconciled_after_restart": True},
                    transitioned_at=now,
                )
                session.add(trans)

        exec_model.status = "failed"
        exec_model.version += 1
        meta["has_uncertain_tasks"] = has_uncertain_tasks
        meta["reconciliation_reason"] = reason
        meta["reconciled_at"] = now.isoformat()
        meta["orphaned_from_worker"] = owning_worker
        exec_model.metadata_ = meta
        exec_model.updated_at = now
        await session.flush()
        return exec_model
