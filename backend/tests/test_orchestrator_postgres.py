import os
import pytest
import pytest_asyncio  # type: ignore # pyright: ignore[reportMissingImports]
from typing import AsyncGenerator
from sqlalchemy import text, select, delete, update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.exc import DBAPIError, IntegrityError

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
from app.orchestration.repository import WorkflowExecutionRepository
from app.models.orchestration import (
    WorkflowExecutionModel,
    WorkflowTaskModel,
    WorkflowTaskDependencyModel,
    WorkflowTaskTransitionModel,
)


# =====================================================================
# MANDATORY SAFETY FENCE & DATABASE ISOLATION VERIFICATION
# =====================================================================

from sqlalchemy.engine import make_url

APPROVED_DB_NAME = "orchestrator_disposable_test_db"
APPROVED_HOST = "127.0.0.1"
APPROVED_PORT = int(os.getenv("TEST_POSTGRES_PORT", "5435"))
FORBIDDEN_PORTS = {5433}
FORBIDDEN_DATABASES = {"poc_checkpoints_db", "postgres", "template0", "template1"}
FORBIDDEN_USERS = {"postgres", "poc_tester"}

TEST_POSTGRES_ASYNC_URI = os.getenv("TEST_POSTGRES_ASYNC_URI")

# Skip module execution if environment variable is not explicitly supplied
if not TEST_POSTGRES_ASYNC_URI:
    pytest.skip(
        "TEST_POSTGRES_ASYNC_URI environment variable not configured. "
        "PostgreSQL live verification suite disabled until explicit authorization.",
        allow_module_level=True,
    )

# Comprehensive Precondition & Isolation Validation
try:
    _url = make_url(TEST_POSTGRES_ASYNC_URI)
except Exception as _e:
    pytest.fail(f"FATAL SAFETY VIOLATION: Malformed TEST_POSTGRES_ASYNC_URI: {_e}")

_safe_uri = _url.render_as_string(hide_password=True)

# 1. Enforce least-privilege non-superuser credentials
if not _url.username:
    pytest.fail(f"FATAL SAFETY VIOLATION: Test connection URI ({_safe_uri}) lacks explicit username.")

if _url.username.lower() in FORBIDDEN_USERS:
    pytest.fail(
        f"FATAL SAFETY VIOLATION: Refusing to connect using prohibited user '{_url.username}'. "
        f"PostgreSQL superuser ('postgres') and PoC credentials ('poc_tester') are strictly forbidden. "
        f"Dedicated least-privilege test credentials must be provided."
    )

# 2. Enforce approved host and isolated port
if _url.port in FORBIDDEN_PORTS:
    pytest.fail(
        f"FATAL SAFETY VIOLATION: Refusing to connect to prohibited port {_url.port} (PoC database port). "
        f"Must connect to isolated test port {APPROVED_PORT}."
    )

if _url.host not in (APPROVED_HOST, "localhost") or _url.port != APPROVED_PORT:
    pytest.fail(
        f"FATAL SAFETY VIOLATION: Host/port ({_url.host}:{_url.port}) does not match approved "
        f"test environment ({APPROVED_HOST}:{APPROVED_PORT}). Refusing execution."
    )

# 3. Enforce approved database isolation
if _url.database in FORBIDDEN_DATABASES:
    pytest.fail(
        f"FATAL SAFETY VIOLATION: Refusing to run tests against protected database '{_url.database}'. "
        f"Dedicated disposable database '{APPROVED_DB_NAME}' required."
    )

if _url.database != APPROVED_DB_NAME:
    pytest.fail(
        f"FATAL SAFETY VIOLATION: Database name '{_url.database}' does not match approved "
        f"disposable database '{APPROVED_DB_NAME}'. Refusing execution."
    )


# =====================================================================
# ASYNC POSTGRESQL FIXTURES
# =====================================================================

@pytest_asyncio.fixture(scope="module")
async def pg_engine() -> AsyncGenerator[AsyncEngine, None]:
    """Provides a connection engine targeting orchestrator_disposable_test_db."""
    engine = create_async_engine(
        TEST_POSTGRES_ASYNC_URI,  # type: ignore
        echo=False,
        pool_pre_ping=True,
    )
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def pg_session_factory(pg_engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Yields a sessionmaker for multi-connection concurrency testing."""
    return async_sessionmaker(
        bind=pg_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )


@pytest_asyncio.fixture
async def pg_session(pg_session_factory: async_sessionmaker[AsyncSession]) -> AsyncGenerator[AsyncSession, None]:
    """Yields an isolated AsyncSession per test."""
    async with pg_session_factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture(autouse=True)
async def clean_pg_tables(pg_session_factory: async_sessionmaker[AsyncSession]):
    """Cleans up committed test records in disposable test DB before and after each test."""
    async with pg_session_factory() as session:
        await session.execute(text("TRUNCATE TABLE workflow_task_transitions, workflow_task_dependencies, workflow_tasks, workflow_executions CASCADE;"))
        await session.commit()
    yield
    async with pg_session_factory() as session:
        await session.execute(text("TRUNCATE TABLE workflow_task_transitions, workflow_task_dependencies, workflow_tasks, workflow_executions CASCADE;"))
        await session.commit()


# =====================================================================
# 1. DATABASE IMMUTABILITY TRIGGER TESTS
# =====================================================================

@pytest.mark.asyncio
async def test_pg_immutability_trigger_blocks_update(pg_session: AsyncSession):
    """
    Verifies that PostgreSQL trigger trg_workflow_task_transitions_immutable
    strictly rejects UPDATE operations on workflow_task_transitions.
    """
    repo = WorkflowExecutionRepository()
    execution_id = "pg-test-immut-upd-01"

    execution = WorkflowExecution(
        execution_id=execution_id,
        correlation_id="corr-immut-01",
        tasks=[WorkflowTask(task_id="task-1", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, pg_session)
    await pg_session.commit()

    # Move to READY to write a transition record
    await repo.transition_task(
        execution_id=execution_id,
        task_id="task-1",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-immut-1",
        session=pg_session,
    )
    await pg_session.commit()

    # Attempt to tamper with the immutable transition record via direct SQL UPDATE
    stmt = (
        update(WorkflowTaskTransitionModel)
        .where(WorkflowTaskTransitionModel.execution_id == execution_id)
        .values(to_status="failed")
    )
    with pytest.raises(DBAPIError) as exc_info:
        await pg_session.execute(stmt)
        await pg_session.flush()

    assert "Workflow task transitions are immutable" in str(exc_info.value)
    await pg_session.rollback()


@pytest.mark.asyncio
async def test_pg_immutability_trigger_blocks_delete(pg_session: AsyncSession):
    """
    Verifies that PostgreSQL trigger trg_workflow_task_transitions_immutable
    strictly rejects DELETE operations on workflow_task_transitions.
    """
    repo = WorkflowExecutionRepository()
    execution_id = "pg-test-immut-del-01"

    execution = WorkflowExecution(
        execution_id=execution_id,
        correlation_id="corr-immut-02",
        tasks=[WorkflowTask(task_id="task-1", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, pg_session)
    await pg_session.commit()

    # Attempt to delete records from the immutable operational ledger
    stmt = delete(WorkflowTaskTransitionModel).where(WorkflowTaskTransitionModel.execution_id == execution_id)
    with pytest.raises(DBAPIError) as exc_info:
        await pg_session.execute(stmt)
        await pg_session.flush()

    assert "Workflow task transitions are immutable" in str(exc_info.value)
    await pg_session.rollback()


# =====================================================================
# 2. FOREIGN KEY RESTRICTION ON AUDIT TRAIL
# =====================================================================

@pytest.mark.asyncio
async def test_pg_foreign_key_on_delete_restrict(pg_session: AsyncSession):
    """
    Verifies that deleting a workflow_executions record is rejected by FK RESTRICT
    to prevent accidental deletion of operational audit transitions.
    """
    repo = WorkflowExecutionRepository()
    execution_id = "pg-test-fk-restrict-01"

    execution = WorkflowExecution(
        execution_id=execution_id,
        correlation_id="corr-fk-01",
        tasks=[WorkflowTask(task_id="task-1", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, pg_session)
    await pg_session.commit()

    # Attempt to delete root execution while transitions exist
    stmt = delete(WorkflowExecutionModel).where(WorkflowExecutionModel.id == execution_id)
    with pytest.raises(IntegrityError) as exc_info:
        await pg_session.execute(stmt)
        await pg_session.flush()

    # PostgreSQL error message mentions foreign key constraint violation
    err_str = str(exc_info.value).lower()
    assert "foreign key" in err_str or "violates" in err_str
    await pg_session.rollback()


# =====================================================================
# 3. REAL CONCURRENT MULTI-CONNECTION OCC RACE (MVCC)
# =====================================================================

@pytest.mark.asyncio
async def test_pg_occ_concurrent_transactions_race(
    pg_session_factory: async_sessionmaker[AsyncSession],
):
    """
    Verifies that when two distinct concurrent database sessions attempt to transition
    the same task with expected_version=1, one succeeds and commits, while the second
    fails with StaleTaskStateError and reports the committed version (2) and status.
    """
    repo = WorkflowExecutionRepository()
    execution_id = "pg-test-occ-race-01"

    # Setup initial state
    async with pg_session_factory() as setup_session:
        execution = WorkflowExecution(
            execution_id=execution_id,
            correlation_id="corr-occ-01",
            tasks=[WorkflowTask(task_id="task-race", agent_id="agent-1", task_type="mock")],
        )
        await repo.create_execution(execution, setup_session)
        await setup_session.commit()

    # Session 1 and Session 2 connect concurrently
    async with pg_session_factory() as session_1, pg_session_factory() as session_2:
        # Session 1 successfully transitions PENDING -> READY (version 1 -> 2)
        t1 = await repo.transition_task(
            execution_id=execution_id,
            task_id="task-race",
            expected_status=WorkflowTaskStatus.PENDING,
            target_status=WorkflowTaskStatus.READY,
            expected_version=1,
            operation_id="op-race-tx1",
            session=session_1,
        )
        await session_1.commit()
        assert t1.version == 2
        assert t1.status == "ready"

        # Session 2 attempts concurrent transition with stale expected_version=1
        with pytest.raises(StaleTaskStateError) as exc_info:
            await repo.transition_task(
                execution_id=execution_id,
                task_id="task-race",
                expected_status=WorkflowTaskStatus.PENDING,
                target_status=WorkflowTaskStatus.READY,
                expected_version=1,
                operation_id="op-race-tx2",
                session=session_2,
            )

        err = exc_info.value
        assert err.code == "STALE_TASK_STATE"
        assert err.actual_version == 2, f"Expected actual_version=2, got {err.actual_version}"
        assert err.actual_status == "ready", f"Expected actual_status='ready', got {err.actual_status}"
        assert err.expected_version == 1
        await session_2.rollback()


# =====================================================================
# 4. ATOMIC ROLLBACK ON TRANSITION FAILURE
# =====================================================================

@pytest.mark.asyncio
async def test_pg_atomic_rollback_on_transition_failure(pg_session: AsyncSession):
    """
    Verifies that if transition validation fails, the database transaction
    rolls back cleanly, leaving task version and status unmodified.
    """
    repo = WorkflowExecutionRepository()
    execution_id = "pg-test-rollback-01"

    execution = WorkflowExecution(
        execution_id=execution_id,
        correlation_id="corr-rb-01",
        tasks=[WorkflowTask(task_id="task-rb", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, pg_session)
    await pg_session.commit()

    # Attempt illegal status transition PENDING -> RUNNING
    with pytest.raises(InvalidTaskTransitionError):
        await repo.transition_task(
            execution_id=execution_id,
            task_id="task-rb",
            expected_status=WorkflowTaskStatus.PENDING,
            target_status=WorkflowTaskStatus.RUNNING,
            expected_version=1,
            operation_id="op-rb-invalid",
            session=pg_session,
        )

    await pg_session.rollback()

    # Query task directly to verify no partial state was committed
    stmt = select(WorkflowTaskModel).where(
        WorkflowTaskModel.execution_id == execution_id,
        WorkflowTaskModel.task_id == "task-rb",
    )
    task = (await pg_session.execute(stmt)).scalars().one()
    assert task.version == 1
    assert task.status == "pending"


# =====================================================================
# 5. IDEMPOTENT TRANSITION REPLAY & CONFLICT DETECTION
# =====================================================================

@pytest.mark.asyncio
async def test_pg_idempotency_replay_and_conflict(pg_session: AsyncSession):
    """
    Verifies that repeated transition with identical operation_id and matching payload
    safely replays without incrementing version, while conflicting payload raises
    IdempotencyPayloadMismatchError.
    """
    repo = WorkflowExecutionRepository()
    execution_id = "pg-test-idem-01"

    execution = WorkflowExecution(
        execution_id=execution_id,
        correlation_id="corr-idem-pg",
        tasks=[WorkflowTask(task_id="task-idem", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, pg_session)
    await pg_session.commit()

    # 1. Initial transition
    t1 = await repo.transition_task(
        execution_id=execution_id,
        task_id="task-idem",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-idem-pg-1",
        session=pg_session,
        payload_fingerprint="fp-pg-100",
    )
    await pg_session.commit()
    assert t1.version == 2

    # 2. Replay with identical parameters: should return task at version 2
    t2 = await repo.transition_task(
        execution_id=execution_id,
        task_id="task-idem",
        expected_status=WorkflowTaskStatus.PENDING,
        target_status=WorkflowTaskStatus.READY,
        expected_version=1,
        operation_id="op-idem-pg-1",
        session=pg_session,
        payload_fingerprint="fp-pg-100",
    )
    assert t2.version == 2

    # 3. Conflicting replay with mismatched payload fingerprint: should raise
    with pytest.raises(IdempotencyPayloadMismatchError):
        await repo.transition_task(
            execution_id=execution_id,
            task_id="task-idem",
            expected_status=WorkflowTaskStatus.PENDING,
            target_status=WorkflowTaskStatus.READY,
            expected_version=1,
            operation_id="op-idem-pg-1",
            session=pg_session,
            payload_fingerprint="fp-pg-CONFLICT",
        )


@pytest.mark.asyncio
async def test_pg_missing_idempotency_fields_cannot_bypass_conflict_validation(pg_session: AsyncSession):
    """
    Verifies that omitting recorded outcome or identity fields in PostgreSQL
    raises IdempotencyPayloadMismatchError rather than silently bypassing conflict validation.
    """
    repo = WorkflowExecutionRepository()
    execution_id = "pg-test-bypass-01"

    execution = WorkflowExecution(
        execution_id=execution_id,
        correlation_id="corr-pg-bypass-01",
        tasks=[WorkflowTask(task_id="task-bp", agent_id="agent-1", task_type="mock")],
    )
    await repo.create_execution(execution, pg_session)
    await pg_session.commit()

    # Advance to RUNNING
    await repo.transition_task(
        execution_id, "task-bp", WorkflowTaskStatus.PENDING, WorkflowTaskStatus.READY, 1, "op-bp-a", pg_session
    )
    await repo.transition_task(
        execution_id, "task-bp", WorkflowTaskStatus.READY, WorkflowTaskStatus.ASSIGNED, 2, "op-bp-b", pg_session
    )
    await repo.transition_task(
        execution_id, "task-bp", WorkflowTaskStatus.ASSIGNED, WorkflowTaskStatus.RUNNING, 3, "op-bp-c", pg_session
    )

    # Fail from RUNNING with explicit recorded error
    await repo.transition_task(
        execution_id=execution_id,
        task_id="task-bp",
        expected_status=WorkflowTaskStatus.RUNNING,
        target_status=WorkflowTaskStatus.FAILED,
        expected_version=4,
        operation_id="op-bp-fail",
        session=pg_session,
        error_message="Recorded mandatory error failure message",
    )
    await pg_session.commit()

    # Replay omitting the error_message (None) must NOT bypass conflict validation
    with pytest.raises(IdempotencyPayloadMismatchError) as exc_info:
        await repo.transition_task(
            execution_id=execution_id,
            task_id="task-bp",
            expected_status=WorkflowTaskStatus.RUNNING,
            target_status=WorkflowTaskStatus.FAILED,
            expected_version=4,
            operation_id="op-bp-fail",
            session=pg_session,
            error_message=None,  # Missing field attempt
        )
    assert "error_message" in exc_info.value.details["expectedFingerprint"]

