import pytest
import pytest_asyncio  # type: ignore # pyright: ignore[reportMissingImports]
from datetime import datetime, timezone
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.models.base import Base
from app.models.orchestration import (
    WorkflowExecutionModel,
    WorkflowTaskModel,
    WorkflowTaskDependencyModel,
    WorkflowTaskTransitionModel,
)
from app.orchestration.contract import (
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
)
from app.orchestration.repository import (
    WorkflowExecutionRepository,
    compute_payload_fingerprint,
)


# =====================================================================
# IN-MEMORY SQLITE ASYNC FIXTURE FOR PERSISTENCE UNIT TESTING
# =====================================================================

@pytest_asyncio.fixture
async def sqlite_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Creates an isolated in-memory SQLite engine and session.
    Provides database-independent unit validation of SQLAlchemy ORM models,
    relationships, repository methods, and optimistic concurrency control.
    """
    engine: AsyncEngine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        echo=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_maker = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )

    async with session_maker() as session:
        yield session

    await engine.dispose()


# =====================================================================
# 1. ORM SCHEMA & METADATA STRUCTURE
# =====================================================================

def test_schema_metadata_structure():
    """Verifies that all 4 orchestration tables and constraints are registered in SQLAlchemy metadata."""
    tables = Base.metadata.tables

    assert "workflow_executions" in tables
    assert "workflow_tasks" in tables
    assert "workflow_task_dependencies" in tables
    assert "workflow_task_transitions" in tables

    # Verify primary keys
    exec_table = tables["workflow_executions"]
    assert "id" in exec_table.columns
    assert "correlation_id" in exec_table.columns
    assert "version" in exec_table.columns

    tasks_table = tables["workflow_tasks"]
    pk_cols = [c.name for c in tasks_table.primary_key.columns]
    assert pk_cols == ["execution_id", "task_id"]
    assert "payload_fingerprint" in tasks_table.columns
    assert "attempt_number" in tasks_table.columns
    assert "is_ambiguous_outcome" in tasks_table.columns

    deps_table = tables["workflow_task_dependencies"]
    deps_pk = [c.name for c in deps_table.primary_key.columns]
    assert deps_pk == ["execution_id", "task_id", "prerequisite_task_id"]

    transitions_table = tables["workflow_task_transitions"]
    assert "operation_id" in transitions_table.columns
    assert "attempt_number" in transitions_table.columns


# =====================================================================
# 2. PAYLOAD FINGERPRINTING & DETERMINISM
# =====================================================================

def test_compute_payload_fingerprint():
    """Verifies that payload fingerprinting is deterministic and order-invariant."""
    p1 = {"model": "gpt-4", "temperature": 0.2, "queries": ["risk", "credit"]}
    p2 = {"queries": ["risk", "credit"], "temperature": 0.2, "model": "gpt-4"}
    p3 = {"model": "gpt-4", "temperature": 0.7, "queries": ["risk", "credit"]}

    hash1 = compute_payload_fingerprint(p1)
    hash2 = compute_payload_fingerprint(p2)
    hash3 = compute_payload_fingerprint(p3)

    assert hash1 == hash2, "Identical dictionaries with different key orders must produce identical hashes"
    assert hash1 != hash3, "Different parameters must produce different hashes"
    assert len(hash1) == 64, "SHA-256 hash must be 64 hexadecimal characters"


# =====================================================================
# 3. ATOMIC EXECUTION CREATION & RETRIEVAL
# =====================================================================

@pytest.mark.asyncio
async def test_create_and_get_execution(sqlite_session: AsyncSession):
    """Verifies atomic creation of workflow graph and accurate reconstitution."""
    repo = WorkflowExecutionRepository()

    tasks = [
        WorkflowTask(
            task_id="task-1-ingest",
            agent_id="evidence-retrieval-agent",
            task_type="extract_evidence",
            parameters={"query": "Automated underwriting"},
        ),
        WorkflowTask(
            task_id="task-2-score",
            agent_id="risk-scoring-agent",
            task_type="evaluate_risk",
            dependencies=[TaskDependency(task_id="task-1-ingest")],
            parameters={"threshold": 0.8},
        ),
    ]

    execution = WorkflowExecution(
        execution_id="wf-exec-test-001",
        workflow_version="1.0.0",
        correlation_id="corr-test-111",
        status=WorkflowExecutionStatus.PENDING,
        tasks=tasks,
        metadata={"analysis_id": "an-test-55"},
    )

    created = await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    assert created.execution_id == "wf-exec-test-001"

    # Fetch back
    fetched = await repo.get_execution("wf-exec-test-001", sqlite_session)
    assert fetched is not None
    assert fetched.execution_id == "wf-exec-test-001"
    assert fetched.correlation_id == "corr-test-111"
    assert fetched.status == WorkflowExecutionStatus.PENDING
    assert len(fetched.tasks) == 2

    t1 = next(t for t in fetched.tasks if t.task_id == "task-1-ingest")
    t2 = next(t for t in fetched.tasks if t.task_id == "task-2-score")

    assert t1.agent_id == "evidence-retrieval-agent"
    assert t1.status == WorkflowTaskStatus.PENDING
    assert len(t1.dependencies) == 0

    assert t2.agent_id == "risk-scoring-agent"
    assert t2.status == WorkflowTaskStatus.PENDING
    assert len(t2.dependencies) == 1
    assert t2.dependencies[0].task_id == "task-1-ingest"


# =====================================================================
# 4. TASK LIFECYCLE TRANSITIONS & OCC VERSIONING
# =====================================================================

@pytest.mark.asyncio
async def test_transition_task_lifecycle_and_occ(sqlite_session: AsyncSession):
    """Verifies state machine progression, version incrementation, and timestamps."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-occ-01",
        correlation_id="corr-occ-01",
        tasks=[
            WorkflowTask(
                task_id="task-lifecycle",
                agent_id="mock-agent",
                task_type="mock_task",
            )
        ],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Step A: PENDING -> READY (version 1 -> 2)
    t_ready = await repo.transition_task(
        execution_id="wf-exec-occ-01",
        task_id="task-lifecycle",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-ready-1",
        session=sqlite_session,
    )
    await sqlite_session.commit()
    assert t_ready.status == "ready"
    assert t_ready.version == 2

    # Step B: READY -> ASSIGNED (version 2 -> 3)
    t_assigned = await repo.transition_task(
        execution_id="wf-exec-occ-01",
        task_id="task-lifecycle",
        expected_status=WorkflowTaskStatus.READY,
        target_status=WorkflowTaskStatus.ASSIGNED,
        expected_version=2,
        operation_id="op-assign-1",
        session=sqlite_session,
    )
    await sqlite_session.commit()
    assert t_assigned.status == "assigned"
    assert t_assigned.version == 3
    assert t_assigned.assigned_at is not None

    # Step C: ASSIGNED -> RUNNING (version 3 -> 4, attempt_number increments to 1)
    t_running = await repo.transition_task(
        execution_id="wf-exec-occ-01",
        task_id="task-lifecycle",
        expected_status=WorkflowTaskStatus.ASSIGNED,
        target_status=WorkflowTaskStatus.RUNNING,
        expected_version=3,
        operation_id="op-run-1",
        session=sqlite_session,
    )
    await sqlite_session.commit()
    assert t_running.status == "running"
    assert t_running.version == 4
    assert t_running.attempt_number == 1
    assert t_running.started_at is not None

    # Step D: RUNNING -> SUCCEEDED (version 4 -> 5, completed_at set)
    res = TaskResult(
        task_id="task-lifecycle",
        execution_id="wf-exec-occ-01",
        agent_id="mock-agent",
        status=WorkflowTaskStatus.SUCCEEDED,
    )
    t_succeeded = await repo.transition_task(
        execution_id="wf-exec-occ-01",
        task_id="task-lifecycle",
        expected_status=WorkflowTaskStatus.RUNNING,
        target_status=WorkflowTaskStatus.SUCCEEDED,
        expected_version=4,
        operation_id="op-succ-1",
        session=sqlite_session,
        result=res,
    )
    await sqlite_session.commit()
    assert t_succeeded.status == "succeeded"
    assert t_succeeded.version == 5
    assert t_succeeded.completed_at is not None
    assert t_succeeded.result_status == "succeeded"


# =====================================================================
# 5. STALE TASK STATE CONFLICT REJECTION
# =====================================================================

@pytest.mark.asyncio
async def test_stale_task_state_error_on_version_mismatch(sqlite_session: AsyncSession):
    """Verifies that an update with an obsolete version raises StaleTaskStateError."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-stale-01",
        correlation_id="corr-stale-01",
        tasks=[WorkflowTask(task_id="task-stale", agent_id="mock-agent", task_type="mock_task")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Advance version from 1 to 2
    await repo.transition_task(
        execution_id="wf-exec-stale-01",
        task_id="task-stale",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-advance-1",
        session=sqlite_session,
    )
    await sqlite_session.commit()

    # Try advancing again expecting version 1 (now stale)
    with pytest.raises(StaleTaskStateError) as exc_info:
        await repo.transition_task(
            execution_id="wf-exec-stale-01",
            task_id="task-stale",
            expected_status=WorkflowTaskStatus.READY,
            target_status=WorkflowTaskStatus.ASSIGNED,
            expected_version=1,  # Stale! Actual version is 2
            operation_id="op-advance-stale",
            session=sqlite_session,
        )

    assert exc_info.value.code == "STALE_TASK_STATE"
    assert exc_info.value.details["expectedVersion"] == 1
    assert exc_info.value.details["actualVersion"] == 2


# =====================================================================
# 6. INVALID TASK TRANSITIONS REJECTED
# =====================================================================

@pytest.mark.asyncio
async def test_invalid_task_transition_rejected(sqlite_session: AsyncSession):
    """Verifies that jumping illegally across lifecycle states raises InvalidTaskTransitionError."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-inv-01",
        correlation_id="corr-inv-01",
        tasks=[WorkflowTask(task_id="task-invalid", agent_id="mock-agent", task_type="mock_task")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Attempt illegal skip: PENDING directly to SUCCEEDED
    with pytest.raises(InvalidTaskTransitionError) as exc_info:
        await repo.transition_task(
            execution_id="wf-exec-inv-01",
            task_id="task-invalid",
            expected_status=WorkflowTaskStatus.PENDING,
            target_status=WorkflowTaskStatus.SUCCEEDED,
            expected_version=1,
            operation_id="op-skip",
            session=sqlite_session,
        )

    assert exc_info.value.code == "INVALID_TASK_TRANSITION"


# =====================================================================
# 7. IDEMPOTENT TRANSITION REPLAY
# =====================================================================

@pytest.mark.asyncio
async def test_idempotent_transition_replay(sqlite_session: AsyncSession):
    """Verifies that submitting the same operation_id with matching target is an idempotent no-op."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-idem-01",
        correlation_id="corr-idem-01",
        tasks=[WorkflowTask(task_id="task-idem", agent_id="mock-agent", task_type="mock_task")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # First execution
    t1 = await repo.transition_task(
        execution_id="wf-exec-idem-01",
        task_id="task-idem",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-idem-exact",
        session=sqlite_session,
    )
    await sqlite_session.commit()
    assert t1.version == 2

    # Repeated identical execution with same operation_id
    t2 = await repo.transition_task(
        execution_id="wf-exec-idem-01",
        task_id="task-idem",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-idem-exact",
        session=sqlite_session,
    )
    assert t2.version == 2, "Idempotent replay must not increment version or error"


# =====================================================================
# 8. IDEMPOTENCY CONFLICT REJECTION
# =====================================================================

@pytest.mark.asyncio
async def test_idempotency_payload_mismatch_conflict(sqlite_session: AsyncSession):
    """Verifies that re-submitting an existing operation_id with conflicting target raises error."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-conf-01",
        correlation_id="corr-conf-01",
        tasks=[WorkflowTask(task_id="task-conf", agent_id="mock-agent", task_type="mock_task")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # First execution: operation registered for READY
    await repo.transition_task(
        execution_id="wf-exec-conf-01",
        task_id="task-conf",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-fixed-id",
        session=sqlite_session,
    )
    await sqlite_session.commit()

    # Conflicting replay: same operation_id but claiming CANCELLED
    with pytest.raises(IdempotencyPayloadMismatchError) as exc_info:
        await repo.transition_task(
            execution_id="wf-exec-conf-01",
            task_id="task-conf",
            expected_status=WorkflowTaskStatus.PENDING,
            target_status=WorkflowTaskStatus.CANCELLED,
            expected_version=1,
            operation_id="op-fixed-id",
            session=sqlite_session,
        )

    assert exc_info.value.code == "IDEMPOTENCY_PAYLOAD_MISMATCH"


# =====================================================================
# 9. RELATIONAL ELIGIBLE TASKS QUERY
# =====================================================================

@pytest.mark.asyncio
async def test_get_eligible_tasks_relational_query(sqlite_session: AsyncSession):
    """Verifies relational query resolving tasks whose prerequisites are satisfied."""
    repo = WorkflowExecutionRepository()

    tasks = [
        WorkflowTask(task_id="t-root", agent_id="agent-1", task_type="type-1"),
        WorkflowTask(task_id="t-child", agent_id="agent-2", task_type="type-2", dependencies=["t-root"]),
    ]
    execution = WorkflowExecution(
        execution_id="wf-exec-elig-01",
        correlation_id="corr-elig-01",
        tasks=tasks,
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Initially, only t-root is eligible
    elig1 = await repo.get_eligible_tasks("wf-exec-elig-01", sqlite_session)
    assert len(elig1) == 1
    assert elig1[0].task_id == "t-root"

    # Advance t-root to SUCCEEDED
    await repo.transition_task(
        "wf-exec-elig-01", "t-root", WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY, 1, "op-r1", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-elig-01", "t-root", WorkflowTaskStatus.READY, WorkflowTaskStatus.ASSIGNED, 2, "op-r2", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-elig-01", "t-root", WorkflowTaskStatus.ASSIGNED, WorkflowTaskStatus.RUNNING, 3, "op-r3", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-elig-01", "t-root", WorkflowTaskStatus.RUNNING, WorkflowTaskStatus.SUCCEEDED, 4, "op-r4", sqlite_session
    )
    await sqlite_session.commit()

    # Now t-child should be eligible
    elig2 = await repo.get_eligible_tasks("wf-exec-elig-01", sqlite_session)
    assert len(elig2) == 1
    assert elig2[0].task_id == "t-child"


# =====================================================================
# 10. AMBIGUOUS OUTCOME RECORDING
# =====================================================================

@pytest.mark.asyncio
async def test_ambiguous_outcome_recording(sqlite_session: AsyncSession):
    """Verifies that uncertain disconnects record is_ambiguous_outcome without false certainty."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-amb-01",
        correlation_id="corr-amb-01",
        tasks=[WorkflowTask(task_id="t-amb", agent_id="agent-1", task_type="type-1")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Move to RUNNING
    await repo.transition_task(
        "wf-exec-amb-01", "t-amb", WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY, 1, "op-a1", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-amb-01", "t-amb", WorkflowTaskStatus.READY, WorkflowTaskStatus.ASSIGNED, 2, "op-a2", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-amb-01", "t-amb", WorkflowTaskStatus.ASSIGNED, WorkflowTaskStatus.RUNNING, 3, "op-a3", sqlite_session
    )
    await sqlite_session.commit()

    # Record ambiguous disconnection failure
    t_failed = await repo.transition_task(
        execution_id="wf-exec-amb-01",
        task_id="t-amb",
        expected_status=WorkflowTaskStatus.RUNNING,
        target_status=WorkflowTaskStatus.FAILED,
        expected_version=4,
        operation_id="op-a4",
        session=sqlite_session,
        is_ambiguous=True,
        error_message="Worker lost connection mid-execution; external completion state unknown",
    )
    await sqlite_session.commit()

    assert t_failed.status == "failed"
    assert t_failed.is_ambiguous_outcome is True
    assert "Worker lost connection" in t_failed.result_error


# =====================================================================
# 11. WORKFLOW EXECUTION FINALIZATION
# =====================================================================

@pytest.mark.asyncio
async def test_finalize_execution(sqlite_session: AsyncSession):
    """Verifies atomic update of workflow execution status and version."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-fin-01",
        correlation_id="corr-fin-01",
        tasks=[WorkflowTask(task_id="t-fin", agent_id="agent-1", task_type="type-1")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    fin = await repo.finalize_execution(
        execution_id="wf-exec-fin-01",
        final_status=WorkflowExecutionStatus.COMPLETED,
        expected_version=1,
        session=sqlite_session,
    )
    await sqlite_session.commit()

    assert fin.status == "completed"
    assert fin.version == 2


# =====================================================================
# 12. DEF-01 REGRESSION: COMPREHENSIVE IDEMPOTENCY REPLAY & CONFLICTS
# =====================================================================

@pytest.mark.asyncio
async def test_idempotent_replay_valid_with_attempt_and_fingerprint(sqlite_session: AsyncSession):
    """Verifies valid replay when operation_id, attempt, fingerprint, and outcome match."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-def01-01",
        correlation_id="corr-def01-01",
        tasks=[WorkflowTask(task_id="t-d1", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Step 1: Initial transition with explicit attempt and fingerprint
    t1 = await repo.transition_task(
        execution_id="wf-exec-def01-01",
        task_id="t-d1",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-d1-ready",
        session=sqlite_session,
        attempt_number=0,
        payload_fingerprint="fp-initial-12345",
    )
    await sqlite_session.commit()
    assert t1.version == 2
    assert t1.status == "ready"

    # Step 2: Valid replay with identical operation_id, attempt, and fingerprint
    t2 = await repo.transition_task(
        execution_id="wf-exec-def01-01",
        task_id="t-d1",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-d1-ready",
        session=sqlite_session,
        attempt_number=0,
        payload_fingerprint="fp-initial-12345",
    )
    assert t2.version == 2, "Replay must return task state without incrementing version"


@pytest.mark.asyncio
async def test_idempotency_conflict_on_attempt_mismatch(sqlite_session: AsyncSession):
    """Verifies that re-submitting operation_id with conflicting attempt_number raises conflict."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-def01-02",
        correlation_id="corr-def01-02",
        tasks=[WorkflowTask(task_id="t-d2", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    await repo.transition_task(
        execution_id="wf-exec-def01-02",
        task_id="t-d2",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-d2-ready",
        session=sqlite_session,
        attempt_number=0,
    )
    await sqlite_session.commit()

    # Conflicting replay claiming attempt_number=2
    with pytest.raises(IdempotencyPayloadMismatchError) as exc_info:
        await repo.transition_task(
            execution_id="wf-exec-def01-02",
            task_id="t-d2",
            expected_status=WorkflowTaskStatus.PENDING,
            target_status=WorkflowTaskStatus.READY,
            expected_version=1,
            operation_id="op-d2-ready",
            session=sqlite_session,
            attempt_number=2,
        )
    assert "attempt_number" in exc_info.value.details["expectedFingerprint"]


@pytest.mark.asyncio
async def test_idempotency_conflict_on_fingerprint_mismatch(sqlite_session: AsyncSession):
    """Verifies that re-submitting operation_id with conflicting payload fingerprint raises conflict."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-def01-03",
        correlation_id="corr-def01-03",
        tasks=[WorkflowTask(task_id="t-d3", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    await repo.transition_task(
        execution_id="wf-exec-def01-03",
        task_id="t-d3",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-d3-ready",
        session=sqlite_session,
        payload_fingerprint="fp-original-aaa",
    )
    await sqlite_session.commit()

    # Conflicting replay claiming different fingerprint
    with pytest.raises(IdempotencyPayloadMismatchError) as exc_info:
        await repo.transition_task(
            execution_id="wf-exec-def01-03",
            task_id="t-d3",
            expected_status=WorkflowTaskStatus.PENDING,
            target_status=WorkflowTaskStatus.READY,
            expected_version=1,
            operation_id="op-d3-ready",
            session=sqlite_session,
            payload_fingerprint="fp-tampered-bbb",
        )
    assert "payload_fingerprint" in exc_info.value.details["expectedFingerprint"]


@pytest.mark.asyncio
async def test_idempotency_conflict_on_outcome_error_mismatch(sqlite_session: AsyncSession):
    """Verifies that re-submitting operation_id with conflicting error message raises conflict."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-def01-04",
        correlation_id="corr-def01-04",
        tasks=[WorkflowTask(task_id="t-d4", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Advance to RUNNING
    await repo.transition_task(
        "wf-exec-def01-04", "t-d4", WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY, 1, "op-d4-a", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-def01-04", "t-d4", WorkflowTaskStatus.READY, WorkflowTaskStatus.ASSIGNED, 2, "op-d4-b", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-def01-04", "t-d4", WorkflowTaskStatus.ASSIGNED, WorkflowTaskStatus.RUNNING, 3, "op-d4-c", sqlite_session
    )

    # Fail from RUNNING
    await repo.transition_task(
        execution_id="wf-exec-def01-04",
        task_id="t-d4",
        expected_status=WorkflowTaskStatus.RUNNING,
        target_status=WorkflowTaskStatus.FAILED,
        expected_version=4,
        operation_id="op-d4-fail",
        session=sqlite_session,
        error_message="First recorded fatal failure",
    )
    await sqlite_session.commit()

    # Conflicting replay with different error outcome
    with pytest.raises(IdempotencyPayloadMismatchError) as exc_info:
        await repo.transition_task(
            execution_id="wf-exec-def01-04",
            task_id="t-d4",
            expected_status=WorkflowTaskStatus.RUNNING,
            target_status=WorkflowTaskStatus.FAILED,
            expected_version=4,
            operation_id="op-d4-fail",
            session=sqlite_session,
            error_message="Different conflicting error reason",
        )
    assert "error_message" in exc_info.value.details["expectedFingerprint"]


# =====================================================================
# 13. DEF-02 REGRESSION: ACCURATE COMMITTED DB STATE IN OCC DIAGNOSTICS
# =====================================================================

@pytest.mark.asyncio
async def test_stale_task_state_diagnostics_report_committed_db_state(sqlite_session: AsyncSession):
    """Verifies that OCC failure reports actual latest committed database version and status."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-def02-01",
        correlation_id="corr-def02-01",
        tasks=[WorkflowTask(task_id="t-d5", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Transaction A: advances task from PENDING to READY (version 1 -> 2)
    await repo.transition_task(
        execution_id="wf-exec-def02-01",
        task_id="t-d5",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-txa-ready",
        session=sqlite_session,
    )
    # Transaction A: advances task from READY to ASSIGNED (version 2 -> 3)
    await repo.transition_task(
        execution_id="wf-exec-def02-01",
        task_id="t-d5",
        expected_status=WorkflowTaskStatus.READY,
        target_status=WorkflowTaskStatus.ASSIGNED,
        expected_version=2,
        operation_id="op-txa-assign",
        session=sqlite_session,
    )
    # Transaction A: advances task from ASSIGNED to RUNNING (version 3 -> 4)
    await repo.transition_task(
        execution_id="wf-exec-def02-01",
        task_id="t-d5",
        expected_status=WorkflowTaskStatus.ASSIGNED,
        target_status=WorkflowTaskStatus.RUNNING,
        expected_version=3,
        operation_id="op-txa-run",
        session=sqlite_session,
    )
    await sqlite_session.commit()

    # Transaction B: attempts transition based on completely stale precondition (version=1, status=PENDING)
    with pytest.raises(StaleTaskStateError) as exc_info:
        await repo.transition_task(
            execution_id="wf-exec-def02-01",
            task_id="t-d5",
            expected_status=WorkflowTaskStatus.PENDING,
            target_status=WorkflowTaskStatus.READY,
            expected_version=1,
            operation_id="op-txb-conflict",
            session=sqlite_session,
        )

    err = exc_info.value
    assert err.code == "STALE_TASK_STATE"
    assert err.actual_version == 4, f"Expected actual_version=4, got {err.actual_version}"
    assert err.actual_status == "running", f"Expected actual_status='running', got {err.actual_status}"
    assert err.expected_version == 1
    assert err.expected_status == "pending"
    assert err.details["actualVersion"] == 4
    assert err.details["actualStatus"] == "running"


# =====================================================================
# 14. REGRESSION: MISSING IDEMPOTENCY FIELDS CANNOT BYPASS CONFLICT VALIDATION
# =====================================================================

@pytest.mark.asyncio
async def test_missing_idempotency_fields_cannot_bypass_conflict_validation(sqlite_session: AsyncSession):
    """Verifies that omitting recorded outcome or identity fields raises conflict rather than bypassing."""
    repo = WorkflowExecutionRepository()

    execution = WorkflowExecution(
        execution_id="wf-exec-bypass-01",
        correlation_id="corr-bypass-01",
        tasks=[WorkflowTask(task_id="t-b1", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, sqlite_session)
    await sqlite_session.commit()

    # Advance to RUNNING then fail with recorded error message
    await repo.transition_task(
        "wf-exec-bypass-01", "t-b1", WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY, 1, "op-b1-a", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-bypass-01", "t-b1", WorkflowTaskStatus.READY, WorkflowTaskStatus.ASSIGNED, 2, "op-b1-b", sqlite_session
    )
    await repo.transition_task(
        "wf-exec-bypass-01", "t-b1", WorkflowTaskStatus.ASSIGNED, WorkflowTaskStatus.RUNNING, 3, "op-b1-c", sqlite_session
    )
    await repo.transition_task(
        execution_id="wf-exec-bypass-01",
        task_id="t-b1",
        expected_status=WorkflowTaskStatus.RUNNING,
        target_status=WorkflowTaskStatus.FAILED,
        expected_version=4,
        operation_id="op-b1-fail",
        session=sqlite_session,
        error_message="Recorded mandatory error failure message",
    )
    await sqlite_session.commit()

    # Replay omitting the error_message (None) must NOT bypass conflict validation
    with pytest.raises(IdempotencyPayloadMismatchError) as exc_info:
        await repo.transition_task(
            execution_id="wf-exec-bypass-01",
            task_id="t-b1",
            expected_status=WorkflowTaskStatus.RUNNING,
            target_status=WorkflowTaskStatus.FAILED,
            expected_version=4,
            operation_id="op-b1-fail",
            session=sqlite_session,
            error_message=None,  # Missing field attempt
        )
    assert "error_message" in exc_info.value.details["expectedFingerprint"]
