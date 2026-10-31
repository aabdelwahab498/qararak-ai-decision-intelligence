import asyncio
import logging
import os
import uuid
from typing import Dict, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.orchestration.repository import WorkflowExecutionRepository
from app.orchestration.runner import DurableWorkflowRunner

logger = logging.getLogger("orchestration.worker")


class WorkflowBackgroundWorker:
    """
    Minimal, PostgreSQL-backed asynchronous background worker for Central Orchestrator.
    - Atomically claims workflow executions from PostgreSQL using row locks (FOR UPDATE SKIP LOCKED).
    - Prevents two workers from claiming the same workflow simultaneously.
    - Binds explicit worker ownership and maintains periodic lease renewals (heartbeats).
    - Protects active worker leases: other workers cannot prematurely reconcile active executions.
    - Runs workflow executions independently of the originating HTTP requests.
    - Enforces bounded worker concurrency via asyncio Semaphore.
    - Reconciles orphaned/abandoned executions upon restart without automatically retrying uncertain tasks.
    - Gracefully shuts down without falsely marking unfinished work as completed.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        runner: DurableWorkflowRunner,
        repository: Optional[WorkflowExecutionRepository] = None,
        worker_id: Optional[str] = None,
        max_concurrency: int = 4,
        lease_duration_seconds: float = 30.0,
        heartbeat_interval_seconds: float = 5.0,
    ):
        self._session_factory = session_factory
        self._runner = runner
        self._repo = repository or WorkflowExecutionRepository()
        self._worker_id = worker_id or f"worker-{uuid.uuid4().hex[:8]}"
        self._max_concurrency = max(1, max_concurrency)
        self._lease_duration = lease_duration_seconds
        self._heartbeat_interval = heartbeat_interval_seconds
        self._semaphore = asyncio.Semaphore(self._max_concurrency)
        self._active_tasks: Dict[str, asyncio.Task] = {}
        self._polling_task: Optional[asyncio.Task] = None
        self._shutdown_event = asyncio.Event()

    @property
    def worker_id(self) -> str:
        return self._worker_id

    async def execute_claimed(
        self,
        execution_id: str,
        timeout_override: Optional[float] = None,
    ) -> bool:
        """
        Executes a workflow execution that has been claimed by this worker.
        Maintains periodic lease renewals (heartbeats) and bounded concurrency.
        """
        logger.info(
            "Worker '%s' executing claimed execution '%s'...",
            self._worker_id,
            execution_id,
        )

        heartbeat_cancel = asyncio.Event()

        async def _heartbeat_loop():
            try:
                while not heartbeat_cancel.is_set():
                    await asyncio.sleep(self._heartbeat_interval)
                    if heartbeat_cancel.is_set():
                        break
                    async with self._session_factory() as session:
                        await self._repo.renew_lease(
                            execution_id=execution_id,
                            worker_id=self._worker_id,
                            session=session,
                            lease_duration_seconds=self._lease_duration,
                        )
                        await session.commit()
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.debug("Heartbeat lease renewal failed for %s: %s", execution_id, e)

        hb_task = asyncio.create_task(_heartbeat_loop(), name=f"heartbeat-{execution_id}")

        async with self._semaphore:
            try:
                await self._runner.execute_existing(
                    execution_id=execution_id,
                    timeout_override=timeout_override,
                    worker_id=self._worker_id,
                )
                return True
            except asyncio.CancelledError:
                logger.warning(
                    "Worker execution '%s' was cancelled during application shutdown",
                    execution_id,
                )
                raise
            except Exception as e:
                logger.exception(
                    "Error executing workflow '%s' in background worker '%s': %s",
                    execution_id,
                    self._worker_id,
                    e,
                )
                return False
            finally:
                heartbeat_cancel.set()
                hb_task.cancel()
                try:
                    await hb_task
                except (asyncio.CancelledError, Exception):
                    pass

    async def claim_and_execute(
        self,
        execution_id: str,
        timeout_override: Optional[float] = None,
    ) -> bool:
        """
        Attempts to claim and execute a specific pending workflow execution.
        Binds worker ownership and maintains lease heartbeats during execution.
        Returns True if claimed and executed, False if already claimed or not pending.
        """
        async with self._session_factory() as session:
            claimed = await self._repo.claim_execution(
                execution_id=execution_id,
                worker_id=self._worker_id,
                session=session,
                lease_duration_seconds=self._lease_duration,
            )
            await session.commit()

        if not claimed:
            logger.info(
                "Execution '%s' could not be claimed by worker '%s' (already claimed or not pending)",
                execution_id,
                self._worker_id,
            )
            return False

        return await self.execute_claimed(execution_id, timeout_override=timeout_override)

    def submit_execution(
        self,
        execution_id: str,
        timeout_override: Optional[float] = None,
    ) -> asyncio.Task:
        """
        Schedules execution processing independently in the background.
        Returns the spawned asyncio.Task.
        """
        task = asyncio.create_task(
            self.claim_and_execute(execution_id, timeout_override=timeout_override),
            name=f"worker-task-{execution_id}",
        )
        self._active_tasks[execution_id] = task

        def _cleanup(t: asyncio.Task) -> None:
            self._active_tasks.pop(execution_id, None)

        task.add_done_callback(_cleanup)
        return task

    async def poll_and_claim_next(self, timeout_override: Optional[float] = None) -> Optional[str]:
        """
        Polls PostgreSQL for the next available pending execution and executes it.
        Uses FOR UPDATE SKIP LOCKED to prevent lock contention between parallel workers.
        """
        async with self._session_factory() as session:
            exec_model = await self._repo.claim_next_pending(
                worker_id=self._worker_id,
                session=session,
                lease_duration_seconds=self._lease_duration,
            )
            await session.commit()

        if not exec_model:
            return None

        execution_id = exec_model.id
        task = asyncio.create_task(
            self.execute_claimed(execution_id, timeout_override=timeout_override),
            name=f"worker-task-{execution_id}",
        )
        self._active_tasks[execution_id] = task

        def _cleanup(t: asyncio.Task) -> None:
            self._active_tasks.pop(execution_id, None)

        task.add_done_callback(_cleanup)
        return execution_id

    async def run_polling_loop(self, poll_interval: float = 1.0) -> None:
        """Runs a continuous polling loop until shutdown_event is set."""
        logger.info(
            "Worker '%s' entering continuous polling loop (interval=%.1fs)...",
            self._worker_id,
            poll_interval,
        )
        while not self._shutdown_event.is_set():
            try:
                claimed_id = await self.poll_and_claim_next()
                if not claimed_id:
                    try:
                        await asyncio.wait_for(self._shutdown_event.wait(), timeout=poll_interval)
                        break
                    except asyncio.TimeoutError:
                        pass
            except Exception as e:
                logger.exception("Error in worker polling loop: %s", e)
                await asyncio.sleep(poll_interval)

    def start_polling_loop(self, poll_interval: float = 1.0) -> asyncio.Task:
        """Starts the polling loop as a background asyncio.Task."""
        if self._polling_task is None or self._polling_task.done():
            self._shutdown_event.clear()
            self._polling_task = asyncio.create_task(
                self.run_polling_loop(poll_interval=poll_interval),
                name=f"worker-poll-{self._worker_id}",
            )
        return self._polling_task

    def stop_polling_loop(self) -> None:
        """Signals the continuous polling loop to stop."""
        self._shutdown_event.set()
        if self._polling_task and not self._polling_task.done():
            self._polling_task.cancel()

    async def reconcile_orphaned_executions(self, lease_grace_seconds: float = 0.0) -> int:
        """
        Scans for executions left in 'running' status (e.g., from previous process crash).
        SAFE OWNERSHIP:
        - Will NOT reconcile an execution if another active worker holds an unexpired lease.
        - Safely reconciles truly orphaned in-flight tasks as FAILED with is_ambiguous_outcome=True.
        - CRITICAL SAFETY: NEVER automatically retries uncertain tasks.
        Returns the count of reconciled executions.
        """
        async with self._session_factory() as session:
            running_execs = await self._repo.get_executions_by_status("running", session)
            exec_ids = [e.id for e in running_execs]

        reconciled_count = 0
        for eid in exec_ids:
            async with self._session_factory() as session:
                reconciled = await self._repo.reconcile_orphaned_execution(
                    execution_id=eid,
                    session=session,
                    current_worker_id=self._worker_id,
                    lease_grace_seconds=lease_grace_seconds,
                )
                await session.commit()
                if reconciled:
                    reconciled_count += 1

        return reconciled_count

    async def shutdown(self, timeout: float = 5.0) -> None:
        """
        Gracefully waits for active executions up to timeout seconds.
        Cancels remaining tasks without falsely marking them completed.
        """
        self.stop_polling_loop()
        if not self._active_tasks:
            return

        tasks = list(self._active_tasks.values())
        done, pending = await asyncio.wait(tasks, timeout=timeout)
        for t in pending:
            t.cancel()


async def main():
    """Standalone worker process entrypoint: python -m app.orchestration.worker"""
    from app.core.database import AsyncSessionLocal
    from app.agents.dispatcher import get_agent_dispatcher
    from app.agents.registry import get_agent_registry
    from app.orchestration.dispatch_adapter import OrchestratorDispatchAdapter

    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    logger.info("Starting Central Orchestrator background worker process...")

    registry = get_agent_registry()
    dispatcher = get_agent_dispatcher()
    adapter = OrchestratorDispatchAdapter(dispatcher=dispatcher)
    repo = WorkflowExecutionRepository()
    runner = DurableWorkflowRunner(
        session_factory=AsyncSessionLocal,
        repository=repo,
        dispatch_adapter=adapter,
        registry=registry,
    )
    worker = WorkflowBackgroundWorker(
        session_factory=AsyncSessionLocal,
        runner=runner,
        repository=repo,
    )

    reconciled = await worker.reconcile_orphaned_executions()
    logger.info("Startup reconciliation complete: %d orphaned executions reconciled.", reconciled)

    max_polls = int(os.getenv("WORKER_MAX_POLLS", "0"))
    try:
        if max_polls > 0:
            for _ in range(max_polls):
                await worker.poll_and_claim_next()
                await asyncio.sleep(0.5)
        else:
            await worker.run_polling_loop(poll_interval=1.0)
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Worker process received shutdown signal. Exiting gracefully...")
        await worker.shutdown(timeout=3.0)


if __name__ == "__main__":
    import sys
    if sys.platform == "win32":
        try:
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        except Exception:
            pass
        try:
            asyncio.run(main(), loop_factory=asyncio.SelectorEventLoop)
        except TypeError:
            asyncio.run(main())
    else:
        asyncio.run(main())
