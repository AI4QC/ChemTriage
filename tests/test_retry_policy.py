"""Tests for Pattern 4: Auto-Diagnostics & Self-Repair."""

from __future__ import annotations

import asyncio
import time

import pytest

from chemconsensus.consensus.retry_policy import (
    DiagnosticEntry,
    DiagnosticRegistry,
    RetryPolicy,
    execute_with_retry,
)


# ── RetryPolicy Tests ──────────────────────────────────────────────────


class TestRetryPolicy:
    def test_backoff_delay_exponential(self):
        policy = RetryPolicy(backoff_base=1.0, backoff_max=30.0)
        assert policy.backoff_delay(0) == 1.0
        assert policy.backoff_delay(1) == 2.0
        assert policy.backoff_delay(2) == 4.0
        assert policy.backoff_delay(3) == 8.0

    def test_backoff_respects_max(self):
        policy = RetryPolicy(backoff_base=1.0, backoff_max=5.0)
        assert policy.backoff_delay(10) == 5.0

    def test_is_retryable_default(self):
        policy = RetryPolicy()
        assert policy.is_retryable(TimeoutError("timeout"))
        assert policy.is_retryable(ConnectionError("refused"))
        assert policy.is_retryable(OSError("disk"))
        assert not policy.is_retryable(ValueError("bad input"))
        assert not policy.is_retryable(KeyError("missing"))

    def test_is_retryable_custom(self):
        policy = RetryPolicy(retryable_exceptions=(ValueError,))
        assert policy.is_retryable(ValueError("bad"))
        assert not policy.is_retryable(TimeoutError("nope"))


# ── DiagnosticRegistry Tests ───────────────────────────────────────────


class TestDiagnosticRegistry:
    def test_record_and_retrieve(self):
        reg = DiagnosticRegistry()
        reg.record("pubchem", TimeoutError("timed out"), {"query": "aspirin"})
        entries = reg.get_recent("pubchem")
        assert len(entries) == 1
        assert entries[0].error_type == "TimeoutError"
        assert entries[0].tool_name == "pubchem"

    def test_lru_eviction(self):
        reg = DiagnosticRegistry(max_entries=5)
        for i in range(10):
            reg.record(f"tool_{i}", ValueError(f"error {i}"))
        assert reg.total_count == 5

    def test_get_recent_limit(self):
        reg = DiagnosticRegistry()
        for i in range(10):
            reg.record("tool_a", ValueError(f"error {i}"))
        recent = reg.get_recent("tool_a", limit=3)
        assert len(recent) == 3
        assert recent[-1].message == "error 9"

    def test_format_for_prompt_specific_tool(self):
        reg = DiagnosticRegistry()
        reg.record("pubchem", TimeoutError("connection timeout"))
        output = reg.format_for_prompt("pubchem")
        assert "## Recent Tool Failures" in output
        assert "pubchem" in output
        assert "TimeoutError" in output

    def test_format_for_prompt_empty(self):
        reg = DiagnosticRegistry()
        assert reg.format_for_prompt("nonexistent") == ""

    def test_format_for_prompt_all_tools(self):
        reg = DiagnosticRegistry()
        reg.record("tool_a", ValueError("err_a"))
        reg.record("tool_b", OSError("err_b"))
        output = reg.format_for_prompt()
        assert "tool_a" in output
        assert "tool_b" in output

    def test_clear_specific_tool(self):
        reg = DiagnosticRegistry()
        reg.record("tool_a", ValueError("err"))
        reg.record("tool_b", ValueError("err"))
        reg.clear("tool_a")
        assert reg.get_recent("tool_a") == []
        assert len(reg.get_recent("tool_b")) == 1

    def test_clear_all(self):
        reg = DiagnosticRegistry()
        reg.record("tool_a", ValueError("err"))
        reg.record("tool_b", ValueError("err"))
        reg.clear()
        assert reg.total_count == 0


# ── execute_with_retry Tests ───────────────────────────────────────────


class TestExecuteWithRetry:
    @pytest.mark.asyncio
    async def test_success_no_retry(self):
        call_count = 0

        async def succeed():
            nonlocal call_count
            call_count += 1
            return "ok"

        policy = RetryPolicy(max_retries=3, backoff_base=0.01)
        result = await execute_with_retry(succeed, policy)
        assert result == "ok"
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_retry_then_succeed(self):
        call_count = 0

        async def fail_twice_then_succeed():
            nonlocal call_count
            call_count += 1
            if call_count <= 2:
                raise TimeoutError(f"fail #{call_count}")
            return "recovered"

        policy = RetryPolicy(max_retries=3, backoff_base=0.01)
        registry = DiagnosticRegistry()
        result = await execute_with_retry(
            fail_twice_then_succeed, policy, registry, tool_name="flaky_tool"
        )
        assert result == "recovered"
        assert call_count == 3
        assert len(registry.get_recent("flaky_tool")) == 2

    @pytest.mark.asyncio
    async def test_exhaust_retries(self):
        async def always_fail():
            raise TimeoutError("persistent failure")

        policy = RetryPolicy(max_retries=2, backoff_base=0.01)
        registry = DiagnosticRegistry()

        with pytest.raises(TimeoutError, match="persistent failure"):
            await execute_with_retry(
                always_fail, policy, registry, tool_name="broken_tool"
            )
        assert len(registry.get_recent("broken_tool")) == 3  # initial + 2 retries

    @pytest.mark.asyncio
    async def test_non_retryable_exception_not_retried(self):
        call_count = 0

        async def bad_input():
            nonlocal call_count
            call_count += 1
            raise ValueError("invalid SMILES")

        policy = RetryPolicy(max_retries=3, backoff_base=0.01)
        with pytest.raises(ValueError):
            await execute_with_retry(bad_input, policy, tool_name="parser")
        assert call_count == 1  # Not retried

    @pytest.mark.asyncio
    async def test_on_retry_callback(self):
        retry_attempts = []

        async def on_retry(attempt, exc):
            retry_attempts.append(attempt)

        async def fail_once():
            if len(retry_attempts) == 0:
                raise TimeoutError("first fail")
            return "ok"

        policy = RetryPolicy(max_retries=2, backoff_base=0.01, on_retry=on_retry)
        result = await execute_with_retry(fail_once, policy)
        assert result == "ok"
        assert retry_attempts == [0]
