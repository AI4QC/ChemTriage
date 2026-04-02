"""Tests for Pattern 9: Background Process Governance."""

from __future__ import annotations

import time

import pytest

from chemconsensus.consensus.process_governor import AutoBackgrounder, StallDetector


class TestStallDetector:
    def test_initial_state(self):
        detector = StallDetector(threshold_s=10.0)
        assert not detector.is_stalled("task_1")

    @pytest.mark.asyncio
    async def test_detects_stall(self):
        detector = StallDetector(threshold_s=0.2, poll_interval_s=0.05)
        progress = {"value": 0}

        await detector.watch("task_1", lambda: progress["value"])
        assert detector.is_stalled("task_1")

    @pytest.mark.asyncio
    async def test_no_stall_when_progress_advances(self):
        import asyncio

        detector = StallDetector(threshold_s=0.5, poll_interval_s=0.05)
        progress = {"value": 0}

        async def advance_progress():
            for i in range(10):
                await asyncio.sleep(0.03)
                progress["value"] = i + 1

        # Start progress advancement alongside watching
        task = asyncio.create_task(advance_progress())

        # Watch should not detect stall because progress keeps advancing
        # Use a short watch period
        try:
            await asyncio.wait_for(
                detector.watch("task_2", lambda: progress["value"]),
                timeout=0.4,
            )
        except asyncio.TimeoutError:
            pass  # Expected — task keeps progressing, watch never returns

        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

        assert not detector.is_stalled("task_2")

    def test_clear(self):
        detector = StallDetector()
        detector._stalled_tasks.add("task_1")
        assert detector.is_stalled("task_1")
        detector.clear("task_1")
        assert not detector.is_stalled("task_1")


class TestAutoBackgrounder:
    def test_should_not_background_early(self):
        bg = AutoBackgrounder(budget_ms=1000)
        start = time.monotonic()
        assert not bg.should_background(start)

    def test_should_background_after_budget(self):
        bg = AutoBackgrounder(budget_ms=100)
        start = time.monotonic() - 0.2  # 200ms ago
        assert bg.should_background(start)
