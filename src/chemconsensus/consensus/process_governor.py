"""Background Process Governance (P3-A).

Borrowed from AI assistant's ``LocalShellTask.tsx`` stall watchdog,
``ShellCommand.ts`` auto-backgrounding, and ``killShellTasks.ts``
process tree cleanup.

Provides:
  - ``StallDetector``: monitors task progress, flags stalled tasks
  - ``ProcessTreeKiller``: kills a process and all its children
  - ``AutoBackgrounder``: promotes long-running tasks to background
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)


class StallDetector:
    """Monitors task progress and detects stalls.

    A task is considered stalled if its progress counter has not advanced
    for ``threshold_s`` seconds. Based on AI assistant's
    ``startStallWatchdog()`` which checks output growth every 5 seconds
    and fires a notification after 45 seconds of no growth.
    """

    def __init__(
        self,
        threshold_s: float = 45.0,
        poll_interval_s: float = 5.0,
    ) -> None:
        self.threshold_s = threshold_s
        self.poll_interval_s = poll_interval_s
        self._stalled_tasks: set[str] = set()

    async def watch(self, task_id: str, progress_fn: callable) -> None:
        """Monitor a task's progress. Marks as stalled if no advancement.

        Args:
            task_id: Unique task identifier.
            progress_fn: Callable returning (completed: int, total: int)
                         or any object with a ``.completed`` attribute.
        """
        last_progress = -1
        last_advance_time = time.monotonic()

        while True:
            await asyncio.sleep(self.poll_interval_s)

            try:
                progress = progress_fn()
                current = getattr(progress, "completed", progress) if not isinstance(progress, (int, float)) else progress
            except Exception:
                current = last_progress

            if current != last_progress:
                last_progress = current
                last_advance_time = time.monotonic()
                self._stalled_tasks.discard(task_id)
            elif time.monotonic() - last_advance_time > self.threshold_s:
                if task_id not in self._stalled_tasks:
                    logger.warning("Task '%s' stalled: no progress for %.0fs", task_id, self.threshold_s)
                    self._stalled_tasks.add(task_id)
                return  # Exit watch loop once stall detected

    def is_stalled(self, task_id: str) -> bool:
        return task_id in self._stalled_tasks

    def clear(self, task_id: str) -> None:
        self._stalled_tasks.discard(task_id)


class ProcessTreeKiller:
    """Kills a process and all its descendant processes.

    Inspired by AI assistant's ``treeKill`` utility which ensures no orphan
    processes survive after task cancellation. Sends SIGTERM first, then
    SIGKILL after a grace period.
    """

    def __init__(self, grace_period_s: float = 3.0) -> None:
        self.grace_period_s = grace_period_s

    async def kill_tree(self, pid: int) -> int:
        """Kill a process tree. Returns number of processes killed.

        Uses ``psutil`` if available, falls back to ``os.kill`` for the
        main process only.
        """
        killed = 0

        try:
            import psutil
            parent = psutil.Process(pid)
            children = parent.children(recursive=True)

            # SIGTERM all children first
            for child in children:
                try:
                    child.terminate()
                    killed += 1
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            # SIGTERM parent
            try:
                parent.terminate()
                killed += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

            # Grace period then SIGKILL survivors
            await asyncio.sleep(self.grace_period_s)
            for proc in [parent] + children:
                try:
                    if proc.is_running():
                        proc.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

        except ImportError:
            # Fallback: kill just the main process
            try:
                os.kill(pid, signal.SIGTERM)
                killed += 1
                await asyncio.sleep(self.grace_period_s)
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            except ProcessLookupError:
                pass

        except Exception as exc:
            logger.error("Failed to kill process tree (pid=%d): %s", pid, exc)

        return killed


@dataclass
class AutoBackgrounder:
    """Promotes long-running tasks to background execution.

    Based on AI assistant's ``ASSISTANT_BLOCKING_BUDGET_MS = 15_000``
    which auto-backgrounds tasks after 15 seconds of blocking.
    """

    budget_ms: int = 15000

    def should_background(self, start_time: float) -> bool:
        """True if the task has been running longer than the budget."""
        elapsed_ms = (time.monotonic() - start_time) * 1000
        return elapsed_ms > self.budget_ms
