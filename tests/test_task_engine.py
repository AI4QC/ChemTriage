"""Tests for the AsyncTaskEngine — task lifecycle, progress, batching, cancellation, hooks."""

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from chemconsensus.consensus.task_engine import (
    AsyncTaskEngine,
    TaskStatus,
    TaskHandle,
    TaskProgress,
    ProgressReporter,
    pubchem_batch_prefetch,
    literature_mining_task,
    _fire_hook,
)


# ═══════════════════════════════════════════════════════════════════════════
# TaskProgress
# ═══════════════════════════════════════════════════════════════════════════

class TestTaskProgress:
    def test_pct_zero_total(self):
        p = TaskProgress(completed=5, total=0)
        assert p.pct == 0.0

    def test_pct_normal(self):
        p = TaskProgress(completed=3, total=10)
        assert p.pct == pytest.approx(30.0)

    def test_pct_capped_at_100(self):
        p = TaskProgress(completed=15, total=10)
        assert p.pct == 100.0


# ═══════════════════════════════════════════════════════════════════════════
# TaskHandle
# ═══════════════════════════════════════════════════════════════════════════

class TestTaskHandle:
    def test_is_terminal(self):
        h = TaskHandle(task_id="t1", name="test")
        assert not h.is_terminal
        h.status = TaskStatus.COMPLETED
        assert h.is_terminal
        h.status = TaskStatus.FAILED
        assert h.is_terminal
        h.status = TaskStatus.CANCELLED
        assert h.is_terminal

    def test_elapsed_running(self):
        import time
        h = TaskHandle(task_id="t1", name="test")
        h.started_at = time.monotonic() - 2.0
        assert h.elapsed_s >= 1.5  # allow some slack


# ═══════════════════════════════════════════════════════════════════════════
# ProgressReporter
# ═══════════════════════════════════════════════════════════════════════════

class TestProgressReporter:
    def test_set_total_and_advance(self):
        h = TaskHandle(task_id="t1", name="test")
        r = ProgressReporter(h)
        r.set_total(10)
        assert h.progress.total == 10
        r.advance(3, "step 3")
        assert h.progress.completed == 3
        assert h.progress.message == "step 3"
        r.advance(2)
        assert h.progress.completed == 5

    def test_set_message(self):
        h = TaskHandle(task_id="t1", name="test")
        r = ProgressReporter(h)
        r.set_message("working...")
        assert h.progress.message == "working..."


# ═══════════════════════════════════════════════════════════════════════════
# AsyncTaskEngine — core lifecycle
# ═══════════════════════════════════════════════════════════════════════════

class TestAsyncTaskEngine:
    @pytest.mark.asyncio
    async def test_submit_and_wait_success(self):
        engine = AsyncTaskEngine()

        async def my_task(reporter: ProgressReporter):
            reporter.set_total(1)
            reporter.advance(1, "done")
            return 42

        handle = engine.submit("test_task", my_task)
        assert handle.name == "test_task"
        assert handle.status == TaskStatus.PENDING or handle.status == TaskStatus.RUNNING

        result = await engine.wait(handle.task_id, timeout=5.0)
        assert result == 42
        assert handle.status == TaskStatus.COMPLETED
        assert handle.progress.completed == 1

    @pytest.mark.asyncio
    async def test_submit_and_wait_failure(self):
        engine = AsyncTaskEngine()

        async def failing_task(reporter: ProgressReporter):
            raise ValueError("boom")

        handle = engine.submit("fail_task", failing_task)

        with pytest.raises(ValueError, match="boom"):
            await engine.wait(handle.task_id, timeout=5.0)

        assert handle.status == TaskStatus.FAILED
        assert "boom" in str(handle.error)

    @pytest.mark.asyncio
    async def test_wait_timeout(self):
        engine = AsyncTaskEngine()

        async def slow_task(reporter: ProgressReporter):
            await asyncio.sleep(10)
            return "late"

        handle = engine.submit("slow_task", slow_task)

        with pytest.raises(TimeoutError, match="did not complete"):
            await engine.wait(handle.task_id, timeout=0.1)

        # Cleanup
        engine.cancel(handle.task_id)

    @pytest.mark.asyncio
    async def test_task_level_timeout(self):
        engine = AsyncTaskEngine()

        async def slow_task(reporter: ProgressReporter):
            await asyncio.sleep(10)
            return "late"

        handle = engine.submit("slow_task", slow_task, timeout=0.1)
        # Wait a bit for the internal timeout to trigger
        await asyncio.sleep(0.3)
        assert handle.status == TaskStatus.FAILED
        assert isinstance(handle.error, asyncio.TimeoutError)

    @pytest.mark.asyncio
    async def test_cancel(self):
        engine = AsyncTaskEngine()

        async def long_task(reporter: ProgressReporter):
            await asyncio.sleep(10)

        handle = engine.submit("long", long_task)
        await asyncio.sleep(0.05)
        assert engine.cancel(handle.task_id) is True
        # Give _execute time to catch CancelledError and set status
        await asyncio.sleep(0.1)
        assert handle.status == TaskStatus.CANCELLED
        assert handle.finished_at is not None

    @pytest.mark.asyncio
    async def test_cancel_terminal_returns_false(self):
        engine = AsyncTaskEngine()

        async def quick_task(reporter: ProgressReporter):
            return "done"

        handle = engine.submit("quick", quick_task)
        await engine.wait(handle.task_id, timeout=5.0)
        assert engine.cancel(handle.task_id) is False

    @pytest.mark.asyncio
    async def test_get_and_list(self):
        engine = AsyncTaskEngine()

        async def task_a(r: ProgressReporter):
            return "a"

        async def task_b(r: ProgressReporter):
            return "b"

        h1 = engine.submit("a", task_a)
        h2 = engine.submit("b", task_b)

        assert engine.get(h1.task_id) is h1
        assert engine.get("nonexistent") is None

        all_tasks = engine.list_tasks()
        assert len(all_tasks) == 2

        await engine.wait(h1.task_id, timeout=5.0)
        completed = engine.list_tasks(status=TaskStatus.COMPLETED)
        assert any(t.task_id == h1.task_id for t in completed)

        await engine.wait(h2.task_id, timeout=5.0)

    @pytest.mark.asyncio
    async def test_wait_unknown_task(self):
        engine = AsyncTaskEngine()
        with pytest.raises(KeyError, match="Unknown task"):
            await engine.wait("nonexistent")

    @pytest.mark.asyncio
    async def test_wait_all(self):
        engine = AsyncTaskEngine()

        async def task_ok(r: ProgressReporter):
            return "ok"

        async def task_err(r: ProgressReporter):
            raise RuntimeError("bad")

        h1 = engine.submit("ok", task_ok)
        h2 = engine.submit("err", task_err)

        results = await engine.wait_all(timeout=5.0)
        assert results[h1.task_id] == "ok"
        assert isinstance(results[h2.task_id], RuntimeError)

    @pytest.mark.asyncio
    async def test_cleanup(self):
        engine = AsyncTaskEngine()

        async def task(r: ProgressReporter):
            return 1

        h = engine.submit("x", task)
        await engine.wait(h.task_id, timeout=5.0)
        assert len(engine.list_tasks()) == 1
        removed = engine.cleanup()
        assert removed == 1
        assert len(engine.list_tasks()) == 0

    @pytest.mark.asyncio
    async def test_get_summary(self):
        engine = AsyncTaskEngine()

        async def task(r: ProgressReporter):
            r.set_total(5)
            r.advance(5, "all done")
            return "result"

        h = engine.submit("summary_test", task)
        await engine.wait(h.task_id, timeout=5.0)

        summary = engine.get_summary()
        assert len(summary) == 1
        assert summary[0]["name"] == "summary_test"
        assert summary[0]["status"] == "completed"
        assert summary[0]["progress_pct"] == 100.0
        assert summary[0]["error"] is None

    @pytest.mark.asyncio
    async def test_concurrency_limit(self):
        """Verify that max_concurrent is respected."""
        engine = AsyncTaskEngine(max_concurrent=2)
        running_count = 0
        max_observed = 0

        async def counting_task(r: ProgressReporter):
            nonlocal running_count, max_observed
            running_count += 1
            max_observed = max(max_observed, running_count)
            await asyncio.sleep(0.1)
            running_count -= 1
            return True

        handles = [engine.submit(f"t{i}", counting_task) for i in range(5)]
        await engine.wait_all(timeout=10.0)

        assert max_observed <= 2

    @pytest.mark.asyncio
    async def test_already_terminal_wait(self):
        """Waiting on an already-completed task returns immediately."""
        engine = AsyncTaskEngine()

        async def task(r: ProgressReporter):
            return "instant"

        h = engine.submit("fast", task)
        result1 = await engine.wait(h.task_id, timeout=5.0)
        # Second wait should return immediately
        result2 = await engine.wait(h.task_id, timeout=5.0)
        assert result1 == result2 == "instant"


# ═══════════════════════════════════════════════════════════════════════════
# Event hooks
# ═══════════════════════════════════════════════════════════════════════════

class TestEventHooks:
    @pytest.mark.asyncio
    async def test_on_complete_fires(self):
        engine = AsyncTaskEngine()
        hook_called = {}

        def on_done(handle: TaskHandle):
            hook_called["id"] = handle.task_id
            hook_called["status"] = handle.status.value

        async def task(r: ProgressReporter):
            return "ok"

        h = engine.submit("hook_test", task, on_complete=on_done)
        await engine.wait(h.task_id, timeout=5.0)
        assert hook_called["status"] == "completed"

    @pytest.mark.asyncio
    async def test_on_fail_fires(self):
        engine = AsyncTaskEngine()
        hook_called = {}

        def on_err(handle: TaskHandle):
            hook_called["id"] = handle.task_id
            hook_called["error"] = str(handle.error)

        async def task(r: ProgressReporter):
            raise RuntimeError("explode")

        h = engine.submit("hook_fail", task, on_fail=on_err)
        with pytest.raises(RuntimeError):
            await engine.wait(h.task_id, timeout=5.0)
        assert "explode" in hook_called["error"]

    @pytest.mark.asyncio
    async def test_hook_exception_swallowed(self):
        """A broken hook must not crash the engine."""
        engine = AsyncTaskEngine()

        def bad_hook(handle: TaskHandle):
            raise ValueError("hook is broken")

        async def task(r: ProgressReporter):
            return "ok"

        h = engine.submit("hook_broken", task, on_complete=bad_hook)
        result = await engine.wait(h.task_id, timeout=5.0)
        assert result == "ok"

    def test_fire_hook_with_none(self):
        """_fire_hook with None hook is a no-op."""
        h = TaskHandle(task_id="t", name="t")
        _fire_hook(None, h)  # Should not raise


# ═══════════════════════════════════════════════════════════════════════════
# Cancel race condition fix
# ═══════════════════════════════════════════════════════════════════════════

class TestCancelRace:
    @pytest.mark.asyncio
    async def test_cancel_finished_at_set_by_execute(self):
        """finished_at should be set exactly once by _execute, not by cancel()."""
        engine = AsyncTaskEngine()

        async def long_task(r: ProgressReporter):
            await asyncio.sleep(10)

        h = engine.submit("cancel_race", long_task)
        await asyncio.sleep(0.05)

        # cancel() only requests cancellation, doesn't set finished_at
        engine.cancel(h.task_id)
        await asyncio.sleep(0.15)

        assert h.status == TaskStatus.CANCELLED
        assert h.finished_at is not None
        assert h.started_at is not None
        # finished_at should be >= started_at
        assert h.finished_at >= h.started_at


# ═══════════════════════════════════════════════════════════════════════════
# Batch submission
# ═══════════════════════════════════════════════════════════════════════════

class TestBatchSubmit:
    @pytest.mark.asyncio
    async def test_submit_batch(self):
        engine = AsyncTaskEngine()

        async def double(item: int, reporter: ProgressReporter) -> int:
            return item * 2

        handle = engine.submit_batch(
            "double_batch",
            items=[1, 2, 3, 4, 5],
            item_fn=double,
            batch_size=3,
        )

        result = await engine.wait(handle.task_id, timeout=5.0)
        assert result == [2, 4, 6, 8, 10]
        assert handle.progress.completed == 5
        assert handle.progress.total == 5

    @pytest.mark.asyncio
    async def test_batch_with_failures(self):
        """Individual batch item failures are captured as exceptions in results."""
        engine = AsyncTaskEngine()

        async def maybe_fail(item: int, reporter: ProgressReporter) -> int:
            if item == 3:
                raise ValueError("item 3 fails")
            return item * 10

        handle = engine.submit_batch(
            "partial_batch",
            items=[1, 2, 3, 4],
            item_fn=maybe_fail,
            batch_size=4,
        )

        result = await engine.wait(handle.task_id, timeout=5.0)
        assert result[0] == 10
        assert result[1] == 20
        assert isinstance(result[2], ValueError)
        assert result[3] == 40
        # Progress tracks all items including failures
        assert handle.progress.completed == 4

    @pytest.mark.asyncio
    async def test_empty_batch(self):
        engine = AsyncTaskEngine()

        async def noop(item: int, reporter: ProgressReporter):
            return item

        handle = engine.submit_batch("empty", items=[], item_fn=noop)
        result = await engine.wait(handle.task_id, timeout=5.0)
        assert result == []

    @pytest.mark.asyncio
    async def test_batch_progress_tracking(self):
        engine = AsyncTaskEngine()

        async def slow_item(item: int, reporter: ProgressReporter) -> int:
            await asyncio.sleep(0.05)
            return item

        handle = engine.submit_batch(
            "progress_batch",
            items=list(range(10)),
            item_fn=slow_item,
            batch_size=5,
        )

        await engine.wait(handle.task_id, timeout=10.0)
        assert handle.progress.total == 10
        assert handle.progress.completed == 10


# ═══════════════════════════════════════════════════════════════════════════
# Cross-round persistence
# ═══════════════════════════════════════════════════════════════════════════

class TestCrossRoundPersistence:
    @pytest.mark.asyncio
    async def test_engine_survives_across_calls(self):
        """Simulate engine persisted on StateContext across two 'rounds'."""
        engine = AsyncTaskEngine()

        # Round 1: submit a slow task
        async def slow_task(r: ProgressReporter):
            await asyncio.sleep(0.2)
            return "round1_result"

        h = engine.submit("cross_round", slow_task)

        # Round 1 ends, engine persists (on StateContext in real code)
        # Simulate doing other work
        await asyncio.sleep(0.05)
        assert not h.is_terminal

        # Round 2: collect the result
        result = await engine.wait(h.task_id, timeout=5.0)
        assert result == "round1_result"
        assert h.status == TaskStatus.COMPLETED

    @pytest.mark.asyncio
    async def test_stale_tasks_cleaned_between_rounds(self):
        """cleanup() removes terminal tasks but engine stays alive."""
        engine = AsyncTaskEngine()

        async def task(r: ProgressReporter):
            return "done"

        h1 = engine.submit("r1", task)
        await engine.wait(h1.task_id, timeout=5.0)

        # Cleanup between rounds
        engine.cleanup()
        assert len(engine.list_tasks()) == 0

        # Engine still works for new tasks
        h2 = engine.submit("r2", task)
        result = await engine.wait(h2.task_id, timeout=5.0)
        assert result == "done"


# ═══════════════════════════════════════════════════════════════════════════
# Convenience adapters
# ═══════════════════════════════════════════════════════════════════════════

class TestPubchemBatchPrefetch:
    @pytest.mark.asyncio
    async def test_pubchem_batch_prefetch(self):
        engine = AsyncTaskEngine()

        mock_cache = MagicMock()
        mock_cache.get_or_fetch = MagicMock(side_effect=lambda name: {"name": name, "cid": 123})

        handle = pubchem_batch_prefetch(
            ["ethanol", "methanol", "acetone"],
            engine, cache=mock_cache, batch_size=2, timeout=10.0,
        )
        result = await engine.wait(handle.task_id, timeout=10.0)

        assert len(result) == 3
        assert mock_cache.get_or_fetch.call_count == 3
        assert handle.progress.completed == 3

    @pytest.mark.asyncio
    async def test_pubchem_batch_empty_list(self):
        engine = AsyncTaskEngine()
        mock_cache = MagicMock()

        handle = pubchem_batch_prefetch(
            [], engine, cache=mock_cache, timeout=5.0,
        )
        result = await engine.wait(handle.task_id, timeout=5.0)
        assert result == []

    @pytest.mark.asyncio
    async def test_pubchem_batch_requires_cache(self):
        engine = AsyncTaskEngine()
        with pytest.raises(ValueError, match="ReagentCache instance is required"):
            pubchem_batch_prefetch(["ethanol"], engine)

    @pytest.mark.asyncio
    async def test_pubchem_is_sync_function(self):
        """pubchem_batch_prefetch should be a sync function, not async."""
        import inspect
        assert not inspect.iscoroutinefunction(pubchem_batch_prefetch)


class TestLiteratureMiningTask:
    @pytest.mark.asyncio
    async def test_literature_mining_task(self):
        engine = AsyncTaskEngine()
        mock_config = MagicMock()
        mock_plan = MagicMock()

        mock_miner = MagicMock()
        mock_miner.mine_for_plan = AsyncMock(return_value={"priors": [1, 2, 3]})

        with patch.dict("sys.modules", {}):
            with patch(
                "chemconsensus.tools.literature_miner.LiteratureMiner",
                return_value=mock_miner,
                create=True,
            ):
                handle = literature_mining_task(
                    mock_plan, mock_config, engine, timeout=10.0,
                )
                result = await engine.wait(handle.task_id, timeout=10.0)

        assert result == {"priors": [1, 2, 3]}
        mock_miner.mine_for_plan.assert_awaited_once_with(mock_plan)

    @pytest.mark.asyncio
    async def test_literature_is_sync_function(self):
        """literature_mining_task should be a sync function, not async."""
        import inspect
        assert not inspect.iscoroutinefunction(literature_mining_task)
