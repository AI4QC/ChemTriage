"""Tests for the Coordinator: smart retry and task-classified scheduling."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from chemconsensus.consensus.coordinator import (
    FailureCategory,
    RetryAction,
    RetryDecision,
    TaskCategory,
    TaskScheduler,
    ScheduledTask,
    classify_failure,
    coordinated_run_agent,
    decide_retry,
    _get_fallback_model,
)
from chemconsensus.agents.base import AgentError
from chemconsensus.agents.llm_client import LLMClientError
from chemconsensus.models.schemas import RiskLevel, SafetyReport, SafetyIssue


# ═══════════════════════════════════════════════════════════════════════════
# Phase 1 — classify_failure
# ═══════════════════════════════════════════════════════════════════════════

class TestClassifyFailure:
    def test_timeout(self):
        assert classify_failure(TimeoutError("timed out")) == FailureCategory.TRANSIENT

    def test_rate_limit(self):
        exc = Exception("RateLimitError: too many requests (429)")
        assert classify_failure(exc) == FailureCategory.TRANSIENT

    def test_connection_error(self):
        exc = ConnectionError("Connection refused")
        assert classify_failure(exc) == FailureCategory.TRANSIENT

    def test_json_parse_from_agent_error(self):
        exc = AgentError("Failed to parse JSON from LLM response")
        assert classify_failure(exc) == FailureCategory.PARSE_ERROR

    def test_json_decode_generic(self):
        exc = Exception("json.JSONDecodeError: Expecting value")
        assert classify_failure(exc) == FailureCategory.PARSE_ERROR

    def test_model_refusal(self):
        exc = LLMClientError("LLM returned empty content (stop_reason='end_turn') — request may have been refused")
        assert classify_failure(exc) == FailureCategory.MODEL_REFUSAL

    def test_budget_exceeded(self):
        exc = Exception("BudgetExceededError: $10.00 limit reached")
        assert classify_failure(exc) == FailureCategory.BUDGET_EXCEEDED

    def test_model_refusal_refused_keyword(self):
        exc = Exception("Model refused to generate output")
        assert classify_failure(exc) == FailureCategory.MODEL_REFUSAL

    def test_no_false_positive_on_content_alone(self):
        """'content' alone should NOT trigger MODEL_REFUSAL."""
        exc = ValueError("invalid content-type header")
        assert classify_failure(exc) != FailureCategory.MODEL_REFUSAL

    def test_no_false_positive_on_empty_alone(self):
        """'empty' alone should NOT trigger MODEL_REFUSAL."""
        exc = ValueError("empty list provided")
        assert classify_failure(exc) != FailureCategory.MODEL_REFUSAL

    def test_unknown(self):
        exc = ValueError("something unexpected")
        assert classify_failure(exc) == FailureCategory.UNKNOWN


# ═══════════════════════════════════════════════════════════════════════════
# Phase 1 — decide_retry
# ═══════════════════════════════════════════════════════════════════════════

class TestDecideRetry:
    def test_budget_always_escalates(self):
        d = decide_retry(FailureCategory.BUDGET_EXCEEDED, attempt=0, max_retries=5)
        assert d.action == RetryAction.ESCALATE

    def test_transient_continues(self):
        d = decide_retry(FailureCategory.TRANSIENT, attempt=0, max_retries=2)
        assert d.action == RetryAction.CONTINUE

    def test_transient_escalates_after_max(self):
        d = decide_retry(FailureCategory.TRANSIENT, attempt=2, max_retries=2)
        assert d.action == RetryAction.ESCALATE

    def test_parse_error_first_attempt_lowers_temp(self):
        d = decide_retry(FailureCategory.PARSE_ERROR, attempt=0, max_retries=2)
        assert d.action == RetryAction.SPAWN_FRESH
        assert d.adjustments.get("temperature") == 0.2

    def test_parse_error_second_attempt_swaps_model(self):
        d = decide_retry(
            FailureCategory.PARSE_ERROR, attempt=1, max_retries=2,
            current_model="gpt-4-turbo",
        )
        assert d.action == RetryAction.SPAWN_FRESH
        assert "model" in d.adjustments
        assert d.adjustments["model"] != "gpt-4-turbo"

    def test_model_refusal_swaps_model(self):
        d = decide_retry(
            FailureCategory.MODEL_REFUSAL, attempt=0, max_retries=2,
            current_model="gpt-4-turbo",
        )
        assert d.action == RetryAction.SPAWN_FRESH
        assert d.adjustments["model"] != "gpt-4-turbo"

    def test_unknown_continues_once(self):
        d = decide_retry(FailureCategory.UNKNOWN, attempt=0, max_retries=2)
        assert d.action == RetryAction.CONTINUE


class TestGetFallbackModel:
    def test_picks_different_model(self):
        assert _get_fallback_model("gpt-4-turbo", None) != "gpt-4-turbo"

    def test_picks_first_if_current_unknown(self):
        result = _get_fallback_model("mystery-model", None)
        assert result == "claude-sonnet-4-6"

    def test_uses_lite_model_from_config(self):
        cfg = MagicMock()
        cfg.lite_model = "my-special-lite"
        result = _get_fallback_model("claude-sonnet-4-6", cfg)
        assert result != "claude-sonnet-4-6"


# ═══════════════════════════════════════════════════════════════════════════
# Phase 1 — coordinated_run_agent
# ═══════════════════════════════════════════════════════════════════════════

def _ok_report(name: str = "TestAgent") -> SafetyReport:
    return SafetyReport(
        agent_name=name, overall_risk=RiskLevel.LOW,
        issues=[], is_safe=True, summary="All clear",
    )


class TestCoordinatedRunAgent:
    @pytest.mark.asyncio
    async def test_success_first_try(self):
        agent = MagicMock()
        agent.agent_key = "test"
        run_fn = AsyncMock(return_value=_ok_report())

        result = await coordinated_run_agent(
            agent=agent, label="TestAgent",
            run_fn=run_fn, run_kwargs={},
        )
        assert result.is_safe
        run_fn.assert_called_once()

    @pytest.mark.asyncio
    async def test_retries_on_transient_error(self):
        agent = MagicMock()
        agent.agent_key = "test"
        call_count = 0

        async def flaky_fn(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count < 2:
                raise TimeoutError("Connection timed out")
            return _ok_report()

        result = await coordinated_run_agent(
            agent=agent, label="TestAgent",
            run_fn=flaky_fn, run_kwargs={},
            max_retries=2,
        )
        assert result.is_safe
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_spawn_fresh_on_parse_error(self):
        agent = MagicMock()
        agent.agent_key = "test"
        received_kwargs: list[dict] = []

        async def parse_fail_then_ok(**kwargs):
            received_kwargs.append(dict(kwargs))
            if len(received_kwargs) == 1:
                raise AgentError("Failed to parse JSON from LLM response")
            return _ok_report()

        result = await coordinated_run_agent(
            agent=agent, label="TestAgent",
            run_fn=parse_fail_then_ok,
            run_kwargs={"model": "gpt-4-turbo"},
            max_retries=2,
        )
        assert result.is_safe
        # Second call should have lowered temperature
        assert received_kwargs[1].get("temperature") == 0.2

    @pytest.mark.asyncio
    async def test_escalates_after_max_retries(self):
        agent = MagicMock()
        agent.agent_key = "test"

        async def always_fail(**kwargs):
            raise TimeoutError("always fails")

        result = await coordinated_run_agent(
            agent=agent, label="TestAgent",
            run_fn=always_fail, run_kwargs={},
            max_retries=2,
            log_fn=AsyncMock(),
        )
        assert not result.is_safe
        assert result.overall_risk == RiskLevel.HIGH
        assert "coordinator_attempts" in result.metadata

    @pytest.mark.asyncio
    async def test_custom_degraded_factory(self):
        """degraded_factory should be called instead of _degraded_report."""
        agent = MagicMock()
        agent.agent_key = "test"

        async def always_fail(**kwargs):
            raise TimeoutError("always fails")

        custom_result = {"custom": True, "label": ""}

        def my_factory(label, exc, attempts):
            custom_result["label"] = label
            return custom_result

        result = await coordinated_run_agent(
            agent=agent, label="TestAgent",
            run_fn=always_fail, run_kwargs={},
            max_retries=0,
            log_fn=AsyncMock(),
            degraded_factory=my_factory,
        )
        assert result is custom_result
        assert result["label"] == "TestAgent"

    @pytest.mark.asyncio
    async def test_budget_error_escalates_immediately(self):
        agent = MagicMock()
        agent.agent_key = "test"

        async def budget_fail(**kwargs):
            raise Exception("BudgetExceededError: limit reached")

        result = await coordinated_run_agent(
            agent=agent, label="TestAgent",
            run_fn=budget_fail, run_kwargs={},
            max_retries=5,
            log_fn=AsyncMock(),
        )
        assert not result.is_safe
        assert len(result.metadata["coordinator_attempts"]) == 1  # no retries


# ═══════════════════════════════════════════════════════════════════════════
# Phase 2 — TaskScheduler
# ═══════════════════════════════════════════════════════════════════════════

class TestTaskScheduler:
    @pytest.mark.asyncio
    async def test_read_tasks_run_in_parallel(self):
        """READ tasks should overlap in time."""
        scheduler = TaskScheduler(log_fn=AsyncMock())
        execution_log: list[tuple[str, str]] = []

        async def slow_read(name: str):
            execution_log.append((name, "start"))
            await asyncio.sleep(0.05)
            execution_log.append((name, "end"))
            return f"{name}_result"

        scheduler.add("read_a", TaskCategory.READ, lambda: slow_read("read_a"))
        scheduler.add("read_b", TaskCategory.READ, lambda: slow_read("read_b"))

        results = await scheduler.execute()

        assert results["read_a"] == "read_a_result"
        assert results["read_b"] == "read_b_result"
        # Both should have started before either ended (parallel)
        starts = [i for i, (_, ev) in enumerate(execution_log) if ev == "start"]
        ends = [i for i, (_, ev) in enumerate(execution_log) if ev == "end"]
        assert max(starts) < min(ends)

    @pytest.mark.asyncio
    async def test_write_tasks_run_serially(self):
        """WRITE tasks should not overlap."""
        scheduler = TaskScheduler(log_fn=AsyncMock())
        execution_log: list[tuple[str, str]] = []

        async def write_task(name: str):
            execution_log.append((name, "start"))
            await asyncio.sleep(0.05)
            execution_log.append((name, "end"))
            return f"{name}_done"

        scheduler.add("write_a", TaskCategory.WRITE, lambda: write_task("write_a"))
        scheduler.add("write_b", TaskCategory.WRITE, lambda: write_task("write_b"))

        results = await scheduler.execute()

        assert results["write_a"] == "write_a_done"
        assert results["write_b"] == "write_b_done"
        # write_a must end before write_b starts (serial)
        assert execution_log == [
            ("write_a", "start"), ("write_a", "end"),
            ("write_b", "start"), ("write_b", "end"),
        ]

    @pytest.mark.asyncio
    async def test_execution_order_read_write_verify(self):
        """READ runs first, then WRITE, then VERIFY."""
        scheduler = TaskScheduler(log_fn=AsyncMock())
        order: list[str] = []

        async def track(name: str):
            order.append(name)
            return name

        scheduler.add("read_1", TaskCategory.READ, lambda: track("read_1"))
        scheduler.add("write_1", TaskCategory.WRITE, lambda: track("write_1"))
        scheduler.add("verify_1", TaskCategory.VERIFY, lambda: track("verify_1"))

        await scheduler.execute()

        assert order.index("read_1") < order.index("write_1")
        assert order.index("write_1") < order.index("verify_1")

    @pytest.mark.asyncio
    async def test_failed_task_doesnt_block_others(self):
        scheduler = TaskScheduler(log_fn=AsyncMock())

        async def fail():
            raise ValueError("boom")

        async def succeed():
            return "ok"

        scheduler.add("failing", TaskCategory.READ, fail)
        scheduler.add("passing", TaskCategory.READ, succeed)

        results = await scheduler.execute()

        assert results["passing"] == "ok"
        assert results["failing"] is None
        summary = scheduler.get_summary()
        failing = next(s for s in summary if s["name"] == "failing")
        assert not failing["success"]

    @pytest.mark.asyncio
    async def test_get_summary(self):
        scheduler = TaskScheduler(log_fn=AsyncMock())

        async def quick():
            return 42

        scheduler.add("task_a", TaskCategory.READ, quick)
        await scheduler.execute()

        summary = scheduler.get_summary()
        assert len(summary) == 1
        assert summary[0]["name"] == "task_a"
        assert summary[0]["success"]
        assert summary[0]["duration_s"] >= 0

    @pytest.mark.asyncio
    async def test_empty_scheduler(self):
        scheduler = TaskScheduler(log_fn=AsyncMock())
        results = await scheduler.execute()
        assert results == {}

    @pytest.mark.asyncio
    async def test_timeout(self):
        scheduler = TaskScheduler(log_fn=AsyncMock())

        async def slow():
            await asyncio.sleep(10)
            return "done"

        scheduler.add("slow_task", TaskCategory.READ, slow)
        results = await scheduler.execute(timeout=0.05)

        assert results["slow_task"] is None
        summary = scheduler.get_summary()
        assert not summary[0]["success"]
