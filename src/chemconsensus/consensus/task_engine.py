"""Asynchronous Task Engine — fire-and-forget lifecycle management for I/O tasks.

Provides a lightweight abstraction for long-running, I/O-bound operations
(PubChem lookups, literature mining, safety crawling) that decouples
*submission* from *collection*.  The central Coordinator can dispatch tasks
early, continue with other work, and poll / await results later.

The engine instance is persisted on ``StateContext.task_engine`` so that
tasks submitted in one consensus round can be polled or collected in a
later round (e.g. submit a safety crawl in Round 1 REVIEW, collect it
in Round 2 REVIEW without re-fetching).

Design principles:
  - Pure asyncio, no Celery dependency for in-process tasks
  - Task lifecycle: PENDING → RUNNING → COMPLETED | FAILED | CANCELLED
  - Progress callbacks for batch operations
  - Automatic timeout enforcement
  - Batch splitting: large lists are sharded into parallel sub-tasks
  - Event hooks (on_complete / on_fail) for reactive workflows
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Generic, TypeVar

from chemconsensus.consensus.retry_policy import RetryPolicy, execute_with_retry, get_diagnostic_registry
from chemconsensus.consensus.process_governor import StallDetector

logger = logging.getLogger(__name__)

T = TypeVar("T")


# ═══════════════════════════════════════════════════════════════════════════
# Task lifecycle
# ═══════════════════════════════════════════════════════════════════════════

class TaskStatus(str, Enum):
    """Lifecycle states for an async task."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class TaskProgress:
    """Progress snapshot for a running task."""
    completed: int = 0
    total: int = 0
    message: str = ""

    @property
    def pct(self) -> float:
        if self.total <= 0:
            return 0.0
        return min(100.0, (self.completed / self.total) * 100.0)


@dataclass
class TaskHandle(Generic[T]):
    """External handle representing a submitted task.

    Callers use this to poll status, read progress, and collect the result
    once the task completes.
    """
    task_id: str
    name: str
    status: TaskStatus = TaskStatus.PENDING
    progress: TaskProgress = field(default_factory=TaskProgress)
    result: T | None = None
    error: Exception | None = None
    created_at: float = field(default_factory=time.monotonic)
    started_at: float | None = None
    finished_at: float | None = None
    on_complete: Callable[[TaskHandle], Any] | None = field(default=None, repr=False)
    on_fail: Callable[[TaskHandle], Any] | None = field(default=None, repr=False)
    _future: asyncio.Task | None = field(default=None, repr=False)

    @property
    def elapsed_s(self) -> float:
        start = self.started_at or self.created_at
        end = self.finished_at or time.monotonic()
        return end - start

    @property
    def is_terminal(self) -> bool:
        return self.status in (
            TaskStatus.COMPLETED, TaskStatus.FAILED, TaskStatus.CANCELLED,
        )


# ═══════════════════════════════════════════════════════════════════════════
# Progress reporter — passed into task coroutines
# ═══════════════════════════════════════════════════════════════════════════

class ProgressReporter:
    """Callback interface that task coroutines use to report progress.

    Usage inside a task coroutine::

        async def my_task(reporter: ProgressReporter):
            reporter.set_total(100)
            for i in range(100):
                await do_work(i)
                reporter.advance(1, f"Processed item {i}")
    """

    def __init__(self, handle: TaskHandle) -> None:
        self._handle = handle

    def set_total(self, total: int) -> None:
        self._handle.progress.total = total

    def advance(self, n: int = 1, message: str = "") -> None:
        self._handle.progress.completed += n
        if message:
            self._handle.progress.message = message

    def set_message(self, message: str) -> None:
        self._handle.progress.message = message


# ═══════════════════════════════════════════════════════════════════════════
# Core engine
# ═══════════════════════════════════════════════════════════════════════════

# Type alias for task coroutine factories.
# A task function receives a ProgressReporter and returns T.
TaskFn = Callable[[ProgressReporter], Awaitable[Any]]


class AsyncTaskEngine:
    """In-process async task engine with lifecycle tracking.

    The engine must be created and used within a running asyncio event loop.
    Persist it on ``StateContext.task_engine`` so tasks survive across
    consensus rounds.

    Typical flow::

        engine = AsyncTaskEngine()

        # 1. Submit (fire-and-forget)
        h1 = engine.submit("pubchem_batch", pubchem_batch_fn)
        h2 = engine.submit("literature_mine", literature_fn)

        # 2. Do other work while tasks run in background
        calibration = await run_calibration(plan)

        # 3. Collect results when needed (same round or later)
        pubchem_data = await engine.wait(h1.task_id, timeout=120)
        lit_data = await engine.wait(h2.task_id, timeout=60)
    """

    def __init__(
        self,
        max_concurrent: int = 10,
        retry_policy: RetryPolicy | None = None,
        stall_threshold_s: float = 45.0,
    ) -> None:
        self._tasks: dict[str, TaskHandle] = {}
        self._semaphore = asyncio.Semaphore(max_concurrent)
        # P2-B: Default retry policy for all tasks
        self._default_retry_policy = retry_policy
        # P3-A: Stall detector shared across all tasks
        self._stall_detector = StallDetector(threshold_s=stall_threshold_s)

    # ── Submission ────────────────────────────────────────────────

    def submit(
        self,
        name: str,
        coro_fn: TaskFn,
        *,
        timeout: float | None = None,
        on_complete: Callable[[TaskHandle], Any] | None = None,
        on_fail: Callable[[TaskHandle], Any] | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> TaskHandle:
        """Submit an async task for background execution.

        Must be called from within a running asyncio event loop.

        Args:
            name: Human-readable task name for logging/display.
            coro_fn: Async callable that accepts a ``ProgressReporter`` and
                returns the task result.
            timeout: Optional per-task timeout in seconds.
            on_complete: Optional callback invoked when the task completes.
            on_fail: Optional callback invoked when the task fails.

        Returns:
            A ``TaskHandle`` for polling status or awaiting the result.
        """
        task_id = f"{name}_{uuid.uuid4().hex[:8]}"
        handle: TaskHandle = TaskHandle(
            task_id=task_id, name=name,
            on_complete=on_complete, on_fail=on_fail,
        )
        self._tasks[task_id] = handle

        effective_retry = retry_policy or self._default_retry_policy
        loop = asyncio.get_running_loop()
        handle._future = loop.create_task(
            self._execute(handle, coro_fn, timeout=timeout, retry_policy=effective_retry),
        )
        return handle

    def submit_batch(
        self,
        name: str,
        items: list[Any],
        item_fn: Callable[[Any, ProgressReporter], Awaitable[Any]],
        *,
        batch_size: int = 5,
        timeout: float | None = None,
        on_complete: Callable[[TaskHandle], Any] | None = None,
        on_fail: Callable[[TaskHandle], Any] | None = None,
    ) -> TaskHandle:
        """Submit a batch operation that processes items in parallel shards.

        Args:
            name: Task name prefix.
            items: The items to process.
            item_fn: Async callable(item, reporter) → result for each item.
            batch_size: How many items to process concurrently.
            timeout: Overall timeout for the entire batch.
            on_complete: Optional callback invoked when the batch completes.
            on_fail: Optional callback invoked when the batch fails.

        Returns:
            A ``TaskHandle`` whose result is a list of per-item results.
            Failed items appear as Exception instances in the list.
        """
        async def _batch_runner(reporter: ProgressReporter) -> list[Any]:
            reporter.set_total(len(items))
            results: list[Any] = [None] * len(items)
            sem = asyncio.Semaphore(batch_size)

            async def _run_one(idx: int, item: Any) -> None:
                async with sem:
                    try:
                        results[idx] = await item_fn(item, reporter)
                    except Exception as item_exc:
                        results[idx] = item_exc
                    reporter.advance(1, f"{name}: {idx + 1}/{len(items)}")

            await asyncio.gather(
                *[_run_one(i, item) for i, item in enumerate(items)],
            )
            return results

        return self.submit(
            name, _batch_runner, timeout=timeout,
            on_complete=on_complete, on_fail=on_fail,
        )

    # ── Polling & waiting ─────────────────────────────────────────

    def get(self, task_id: str) -> TaskHandle | None:
        """Return the handle for a task, or None if not found."""
        return self._tasks.get(task_id)

    def list_tasks(
        self,
        status: TaskStatus | None = None,
    ) -> list[TaskHandle]:
        """List all tasks, optionally filtered by status."""
        tasks = list(self._tasks.values())
        if status is not None:
            tasks = [t for t in tasks if t.status == status]
        return tasks

    async def wait(
        self,
        task_id: str,
        *,
        timeout: float | None = None,
    ) -> Any:
        """Block until a task completes and return its result.

        Raises:
            KeyError: Task ID not found.
            TimeoutError: If *timeout* seconds elapse before completion.
            Exception: Re-raises the task's error if it failed.
        """
        handle = self._tasks.get(task_id)
        if handle is None:
            raise KeyError(f"Unknown task: {task_id}")

        if handle.is_terminal:
            return self._unwrap(handle)

        if handle._future is None:
            raise RuntimeError(f"Task {task_id} has no backing future")

        try:
            await asyncio.wait_for(
                asyncio.shield(handle._future), timeout=timeout,
            )
        except asyncio.TimeoutError:
            raise TimeoutError(
                f"Task {task_id} ({handle.name}) did not complete "
                f"within {timeout}s (progress: {handle.progress.pct:.0f}%)",
            )

        return self._unwrap(handle)

    async def wait_all(
        self,
        task_ids: list[str] | None = None,
        *,
        timeout: float | None = None,
    ) -> dict[str, Any]:
        """Wait for multiple tasks and return {task_id: result}.

        Failed tasks map to their exception instead of raising.
        """
        ids = task_ids or list(self._tasks.keys())
        results: dict[str, Any] = {}

        futures = []
        for tid in ids:
            h = self._tasks.get(tid)
            if h and h._future and not h.is_terminal:
                futures.append(h._future)

        if futures:
            await asyncio.wait(
                futures,
                timeout=timeout,
                return_when=asyncio.ALL_COMPLETED,
            )

        for tid in ids:
            h = self._tasks.get(tid)
            if h is None:
                results[tid] = KeyError(f"Unknown task: {tid}")
            elif h.status == TaskStatus.COMPLETED:
                results[tid] = h.result
            elif h.status == TaskStatus.FAILED:
                results[tid] = h.error
            else:
                results[tid] = TimeoutError(f"Task {tid} still {h.status.value}")

        return results

    def cancel(self, task_id: str) -> bool:
        """Request cancellation of a running task.

        Returns True if the cancellation was requested. The actual status
        transition happens in ``_execute`` when it catches CancelledError.
        """
        handle = self._tasks.get(task_id)
        if handle is None or handle.is_terminal:
            return False
        if handle._future and not handle._future.done():
            handle._future.cancel()
            return True
        return False

    def get_summary(self) -> list[dict[str, Any]]:
        """Return a summary of all tasks for observability."""
        return [
            {
                "task_id": h.task_id,
                "name": h.name,
                "status": h.status.value,
                "progress_pct": round(h.progress.pct, 1),
                "progress_msg": h.progress.message,
                "elapsed_s": round(h.elapsed_s, 2),
                "error": str(h.error)[:200] if h.error else None,
            }
            for h in self._tasks.values()
        ]

    def cleanup(self, *, keep_terminal: bool = False) -> int:
        """Remove completed/failed/cancelled tasks from the registry.

        Returns the number of tasks removed.
        """
        to_remove = [
            tid for tid, h in self._tasks.items()
            if h.is_terminal and not keep_terminal
        ]
        for tid in to_remove:
            del self._tasks[tid]
        return len(to_remove)

    # ── Internal execution ────────────────────────────────────────

    async def _execute(
        self,
        handle: TaskHandle,
        coro_fn: TaskFn,
        *,
        timeout: float | None = None,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        """Run the task coroutine, managing lifecycle transitions.

        This is the single authority for all status transitions — cancel()
        only requests cancellation via future.cancel(); the actual CANCELLED
        status is set here when CancelledError is caught.

        P2-B: Wraps execution with retry logic when a RetryPolicy is provided.
        P3-A: Spawns a stall detector watcher alongside the main task.
        """
        async with self._semaphore:
            handle.status = TaskStatus.RUNNING
            handle.started_at = time.monotonic()
            reporter = ProgressReporter(handle)

            # P3-A: Spawn stall detector alongside main work
            stall_task: asyncio.Task | None = None
            try:
                stall_task = asyncio.get_running_loop().create_task(
                    self._stall_detector.watch(
                        handle.task_id,
                        lambda: handle.progress.completed,
                    ),
                )
            except Exception:
                pass  # Non-critical — proceed without stall detection

            try:
                async def _run_once() -> Any:
                    if timeout:
                        return await asyncio.wait_for(coro_fn(reporter), timeout=timeout)
                    return await coro_fn(reporter)

                # P2-B: Retry wrapper if policy is provided
                if retry_policy:
                    registry = get_diagnostic_registry()
                    handle.result = await execute_with_retry(
                        _run_once, retry_policy,
                        registry=registry, tool_name=handle.name,
                    )
                else:
                    handle.result = await _run_once()

                handle.status = TaskStatus.COMPLETED
                _fire_hook(handle.on_complete, handle)
            except asyncio.CancelledError:
                handle.status = TaskStatus.CANCELLED
                logger.info("Task %s cancelled.", handle.task_id)
            except Exception as exc:
                handle.status = TaskStatus.FAILED
                handle.error = exc
                logger.warning("Task %s failed: %s", handle.task_id, exc)
                _fire_hook(handle.on_fail, handle)
            finally:
                handle.finished_at = time.monotonic()
                # Clean up stall detector
                if stall_task and not stall_task.done():
                    stall_task.cancel()
                self._stall_detector.clear(handle.task_id)

    @staticmethod
    def _unwrap(handle: TaskHandle) -> Any:
        """Extract result or re-raise error from a terminal handle."""
        if handle.status == TaskStatus.COMPLETED:
            return handle.result
        if handle.status == TaskStatus.FAILED:
            raise handle.error  # type: ignore[misc]
        if handle.status == TaskStatus.CANCELLED:
            raise asyncio.CancelledError(f"Task {handle.task_id} was cancelled")
        raise RuntimeError(f"Task {handle.task_id} is not terminal: {handle.status}")


def _fire_hook(
    hook: Callable[[TaskHandle], Any] | None,
    handle: TaskHandle,
) -> None:
    """Invoke a user-supplied event hook, swallowing exceptions."""
    if hook is None:
        return
    try:
        result = hook(handle)
        if asyncio.iscoroutine(result):
            asyncio.get_running_loop().create_task(result)
    except Exception as exc:
        logger.warning("Task hook for %s raised: %s", handle.task_id, exc)


# ═══════════════════════════════════════════════════════════════════════════
# Convenience: batch PubChem prefetch adapter
# ═══════════════════════════════════════════════════════════════════════════

_PUBCHEM_STAGGER_S = 0.12
"""Per-item stagger delay to avoid contention on the global PubChem mutex.

PubChem's ``pubchem.py`` enforces a 0.5 s minimum between API calls via a
``threading.Lock``.  Launching N threads simultaneously means N-1 threads
block on the lock.  A small stagger spreads thread acquisition over time,
reducing wasted thread-pool slots.
"""


def pubchem_batch_prefetch(
    reagent_names: list[str],
    engine: AsyncTaskEngine,
    *,
    cache: Any = None,
    batch_size: int = 5,
    timeout: float = 180.0,
) -> TaskHandle:
    """Submit a parallelised PubChem prefetch as a managed task.

    Instead of the serial ``ReagentCache.prefetch(names)`` loop, this shards
    the names into concurrent lookups bounded by ``batch_size``, with a small
    stagger delay to avoid contention on PubChem's global rate-limit mutex.

    Args:
        reagent_names: Reagent names to prefetch.
        engine: The task engine to submit to.
        cache: A ``ReagentCache`` instance. Required.
        batch_size: Max concurrent PubChem lookups.
        timeout: Overall timeout for the entire batch.

    Returns a TaskHandle; call ``engine.wait(handle.task_id)`` to collect.
    """
    if cache is None:
        raise ValueError("ReagentCache instance is required for pubchem_batch_prefetch")

    async def _fetch_one(name: str, reporter: ProgressReporter) -> Any:
        # Stagger to reduce mutex contention in pubchem.py
        idx = reagent_names.index(name)
        stagger = (idx % batch_size) * _PUBCHEM_STAGGER_S
        if stagger > 0:
            await asyncio.sleep(stagger)
        return await asyncio.to_thread(cache.get_or_fetch, name)

    return engine.submit_batch(
        "pubchem_prefetch",
        items=reagent_names,
        item_fn=_fetch_one,
        batch_size=batch_size,
        timeout=timeout,
    )


def literature_mining_task(
    plan: Any,
    config: Any,
    engine: AsyncTaskEngine,
    *,
    timeout: float = 60.0,
) -> TaskHandle:
    """Submit literature mining as a managed async task."""

    async def _mine(reporter: ProgressReporter) -> Any:
        from chemconsensus.tools.literature_miner import LiteratureMiner
        miner = LiteratureMiner(config)
        reporter.set_message("Mining literature for plan...")
        result = await miner.mine_for_plan(plan)
        reporter.set_message("Literature mining complete")
        return result

    return engine.submit("literature_mining", _mine, timeout=timeout)
