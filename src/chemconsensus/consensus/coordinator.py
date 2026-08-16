"""Coordinator: smart retry and task-classified scheduling for committee agents.

Phase 1 — RetryCoordinator
    When an agent fails in ``_run_agent``, the coordinator classifies the
    failure and decides the recovery strategy:
      - CONTINUE: same agent, same context, simple retry (transient errors)
      - SPAWN_FRESH: same agent, fresh context with adjusted parameters
        (parse errors → lower temperature; model limits → swap model)
      - ESCALATE: unrecoverable, emit a degraded SafetyReport

    This replaces the old "catch-all → return fallback report" pattern with
    dynamic, failure-aware recovery.

Phase 2 — TaskScheduler
    Classifies ReviewState subtasks into three categories with different
    concurrency policies:
      - READ:   pure data fetching (RAG, literature, PubChem) → fully parallel
      - WRITE:  mutating operations (plan revision, linter fix) → serial
      - VERIFY: independent validation (synergy check, inconsistency) → parallel, isolated
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Awaitable, TypeVar

from chemconsensus.agents.base import AgentError
from chemconsensus.agents.llm_client import LLMClientError
from chemconsensus.config import Config
from chemconsensus.randomness import current_rng
from chemconsensus.models.schemas import (
    RiskLevel,
    SafetyIssue,
    SafetyReport,
)

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
# Phase 1 — RetryCoordinator
# ═══════════════════════════════════════════════════════════════════════════

class RetryAction(str, Enum):
    """Recovery strategy chosen by the coordinator."""
    CONTINUE = "continue"       # same agent, same params, retry
    SPAWN_FRESH = "spawn_fresh" # same agent, adjusted params
    ESCALATE = "escalate"       # give up, return degraded report


class FailureCategory(str, Enum):
    """Classified failure type."""
    TRANSIENT = "transient"         # timeout, rate limit, connection error
    PARSE_ERROR = "parse_error"     # JSON parse / response format failure
    MODEL_REFUSAL = "model_refusal" # model refused (safety filter, empty content)
    BUDGET_EXCEEDED = "budget"      # cost budget wall hit
    UNKNOWN = "unknown"             # unclassified


@dataclass
class RetryDecision:
    """The coordinator's decision for a single agent failure."""
    action: RetryAction
    category: FailureCategory
    adjustments: dict[str, Any] = field(default_factory=dict)
    reason: str = ""


def classify_failure(exc: Exception) -> FailureCategory:
    """Classify an exception into a FailureCategory.

    Examines the exception type and message to determine the root cause.
    """
    exc_name = type(exc).__name__
    exc_msg = str(exc).lower()

    # Transient network / rate-limit errors
    transient_keywords = [
        "timeout", "rate_limit", "ratelimit", "connection",
        "transient", "503", "502", "429", "retry",
    ]
    if any(kw in exc_name.lower() or kw in exc_msg for kw in transient_keywords):
        return FailureCategory.TRANSIENT

    # JSON parse errors
    if isinstance(exc, AgentError) and "parse json" in exc_msg:
        return FailureCategory.PARSE_ERROR
    if "json" in exc_msg and ("parse" in exc_msg or "decode" in exc_msg):
        return FailureCategory.PARSE_ERROR

    # Model refusal (empty content, refused) — require co-occurrence to avoid
    # false positives on unrelated errors containing "empty" or "content" alone.
    if "refused" in exc_msg or "refusal" in exc_msg:
        return FailureCategory.MODEL_REFUSAL
    if "empty" in exc_msg and "content" in exc_msg:
        return FailureCategory.MODEL_REFUSAL

    # Budget wall
    if "budget" in exc_msg or "BudgetExceeded" in exc_name:
        return FailureCategory.BUDGET_EXCEEDED

    return FailureCategory.UNKNOWN


def decide_retry(
    category: FailureCategory,
    attempt: int,
    max_retries: int = 2,
    agent_key: str = "",
    current_model: str | None = None,
    config: Config | None = None,
) -> RetryDecision:
    """Given a failure category and attempt count, decide the recovery action.

    Rules:
      - TRANSIENT + attempts left → CONTINUE (simple retry)
      - PARSE_ERROR attempt 1 → SPAWN_FRESH (lower temperature)
      - PARSE_ERROR attempt 2 → SPAWN_FRESH (swap to a stronger model)
      - MODEL_REFUSAL → SPAWN_FRESH (swap model)
      - BUDGET_EXCEEDED → always ESCALATE (no point retrying)
      - UNKNOWN + attempts left → CONTINUE once, then ESCALATE
      - All categories: exceed max_retries → ESCALATE
    """
    if category == FailureCategory.BUDGET_EXCEEDED:
        return RetryDecision(
            action=RetryAction.ESCALATE,
            category=category,
            reason="Budget wall hit — cannot retry.",
        )

    if attempt >= max_retries:
        return RetryDecision(
            action=RetryAction.ESCALATE,
            category=category,
            reason=f"Max retries ({max_retries}) exhausted for {category.value}.",
        )

    if category == FailureCategory.TRANSIENT:
        return RetryDecision(
            action=RetryAction.CONTINUE,
            category=category,
            reason=f"Transient error, retry {attempt + 1}/{max_retries}.",
        )

    if category == FailureCategory.PARSE_ERROR:
        if attempt == 0:
            return RetryDecision(
                action=RetryAction.SPAWN_FRESH,
                category=category,
                adjustments={"temperature": 0.2},
                reason="JSON parse failed — retrying with lower temperature.",
            )
        else:
            # Second attempt: try a different model
            fallback_model = _get_fallback_model(current_model, config)
            return RetryDecision(
                action=RetryAction.SPAWN_FRESH,
                category=category,
                adjustments={"model": fallback_model, "temperature": 0.1},
                reason=f"Parse still failing — switching to {fallback_model}.",
            )

    if category == FailureCategory.MODEL_REFUSAL:
        fallback_model = _get_fallback_model(current_model, config)
        return RetryDecision(
            action=RetryAction.SPAWN_FRESH,
            category=category,
            adjustments={"model": fallback_model},
            reason=f"Model refused — switching to {fallback_model}.",
        )

    # UNKNOWN
    return RetryDecision(
        action=RetryAction.CONTINUE,
        category=category,
        reason=f"Unknown error, retry {attempt + 1}/{max_retries}.",
    )


def _get_fallback_model(current_model: str | None, config: Config | None) -> str:
    """Pick a provider-compatible fallback model.

    OpenAI-compatible gateways such as Bailian cannot be assumed to serve
    Anthropic/OpenAI model identifiers. Prefer models explicitly configured for
    the active provider and retry the current model when no alternate exists.
    """
    configured: list[str] = []
    if config is not None:
        for field_name in (
            "lite_model", "safety_model", "planner_model", "arbiter_model",
            "router_model", "toxicologist_model", "chemical_engineer_model",
            "instrument_manager_model",
        ):
            model = str(getattr(config, field_name, "") or "").strip()
            if model and model not in configured:
                configured.append(model)

    provider = str(getattr(getattr(config, "provider", None), "value", getattr(config, "provider", "")) or "").lower()
    compatible_gateway = provider in {"bailian", "deepseek", "openai_compatible"}
    fallback_chain = list(configured)
    if not compatible_gateway:
        for model in ("claude-sonnet-4-6", "gpt-4-turbo", "claude-haiku-4-5-20251001"):
            if model not in fallback_chain:
                fallback_chain.append(model)

    for model in fallback_chain:
        if model != current_model:
            return model
    return current_model or (fallback_chain[0] if fallback_chain else "gpt-4-turbo")


T = TypeVar("T")


async def coordinated_run_agent(
    agent: Any,
    label: str,
    run_fn: Callable[..., Awaitable[T]],
    run_kwargs: dict[str, Any],
    config: Config | None = None,
    max_retries: int = 2,
    current_model: str | None = None,
    log_fn: Callable[..., Any] | None = None,
    degraded_factory: Callable[[str, Exception, list[dict[str, Any]]], T] | None = None,
) -> T:
    """Execute an agent with coordinator-managed retry logic.

    Args:
        agent: The agent instance.
        label: Human-readable name for logging.
        run_fn: The async callable that runs the agent (e.g. agent.arun).
        run_kwargs: Keyword arguments for run_fn.
        config: Global config for model fallback resolution.
        max_retries: Maximum retry attempts before escalation.
        current_model: The model currently assigned to this agent.
        log_fn: Optional async log function.
        degraded_factory: Optional callable(label, exc, attempts) → T to build
            a custom degraded response. Defaults to ``_degraded_report`` which
            returns a SafetyReport.

    Returns:
        The agent's real output or a degraded fallback built by degraded_factory.
    """
    async def _log(msg: str, **kw: Any) -> None:
        if log_fn is not None:
            result = log_fn(msg, **kw)
            if asyncio.iscoroutine(result):
                await result
        else:
            logger.info(msg)

    attempts: list[dict[str, Any]] = []

    for attempt in range(max_retries + 1):
        try:
            result = await run_fn(**run_kwargs)
            # Record success for observability
            if attempts:
                if hasattr(result, "metadata") and result.metadata is not None:
                    result.metadata["coordinator_retries"] = len(attempts)
                elif hasattr(result, "metadata"):
                    result.metadata = {"coordinator_retries": len(attempts)}
            return result

        except Exception as exc:
            category = classify_failure(exc)
            decision = decide_retry(
                category=category,
                attempt=attempt,
                max_retries=max_retries,
                agent_key=getattr(agent, "agent_key", label),
                current_model=current_model or run_kwargs.get("model"),
                config=config,
            )

            attempts.append({
                "attempt": attempt,
                "error": str(exc)[:200],
                "category": category.value,
                "action": decision.action.value,
                "reason": decision.reason,
            })

            if decision.action == RetryAction.ESCALATE:
                await _log(
                    f"  [Coordinator] {label}: ESCALATE after {attempt + 1} attempts — {decision.reason}",
                    style="red",
                )
                _factory = degraded_factory or _degraded_report
                return _factory(label, exc, attempts)

            if decision.action == RetryAction.CONTINUE:
                agent_key = str(getattr(agent, "agent_key", "unknown"))
                wait = min(2.0 * (2 ** attempt), 10.0) * (
                    0.5 + current_rng(f"retry:{agent_key}").random()
                )
                await _log(
                    f"  [Coordinator] {label}: CONTINUE in {wait:.1f}s — {decision.reason}",
                    style="yellow",
                )
                await asyncio.sleep(wait)
                continue

            if decision.action == RetryAction.SPAWN_FRESH:
                # Apply adjustments to kwargs
                for key, val in decision.adjustments.items():
                    run_kwargs[key] = val
                await _log(
                    f"  [Coordinator] {label}: SPAWN_FRESH — {decision.reason}",
                    style="yellow",
                )
                continue

    # Should not reach here, but safety net
    _factory = degraded_factory or _degraded_report
    return _factory(label, Exception("Max retries exhausted"), attempts)


def _degraded_report(
    label: str,
    exc: Exception,
    attempts: list[dict[str, Any]],
) -> SafetyReport:
    """Build a degraded SafetyReport with full retry history."""
    return SafetyReport(
        agent_name=label,
        overall_risk=RiskLevel.HIGH,
        issues=[SafetyIssue(
            description=(
                f"Agent {label} failed after {len(attempts)} attempt(s): {exc}"
            )[:300],
            risk_level=RiskLevel.HIGH,
            recommendation="Manual secondary review required for this safety domain.",
        )],
        is_safe=False,
        summary=f"Coordinator escalated: {type(exc).__name__}",
        metadata={
            "coordinator_attempts": attempts,
            "final_error": str(exc)[:200],
        },
    )


# ═══════════════════════════════════════════════════════════════════════════
# Phase 2 — TaskScheduler
# ═══════════════════════════════════════════════════════════════════════════

class TaskCategory(str, Enum):
    """Concurrency category for ReviewState subtasks."""
    READ = "read"       # Pure data fetching → fully parallel
    WRITE = "write"     # Mutating operations → serial
    VERIFY = "verify"   # Independent validation → parallel, isolated


@dataclass
class ScheduledTask:
    """A task with its concurrency classification."""
    name: str
    category: TaskCategory
    coro_factory: Callable[[], Awaitable[Any]]
    result: Any = None
    error: Exception | None = None
    duration_s: float = 0.0


class TaskScheduler:
    """Executes classified tasks with appropriate concurrency policies.

    Usage::

        scheduler = TaskScheduler()
        scheduler.add("literature_mining", TaskCategory.READ, mine_coro_factory)
        scheduler.add("simulation", TaskCategory.READ, sim_coro_factory)
        scheduler.add("plan_revision", TaskCategory.WRITE, revise_coro_factory)
        scheduler.add("synergy_check", TaskCategory.VERIFY, synergy_coro_factory)
        results = await scheduler.execute()

    Execution order:
      1. All READ tasks run in parallel.
      2. All WRITE tasks run serially (in insertion order).
      3. All VERIFY tasks run in parallel (after WRITEs complete).
    """

    def __init__(self, log_fn: Callable[..., Any] | None = None):
        self._tasks: list[ScheduledTask] = []
        self._log = log_fn or (lambda msg, **kw: logger.info(msg))

    def add(
        self,
        name: str,
        category: TaskCategory,
        coro_factory: Callable[[], Awaitable[Any]],
    ) -> None:
        """Register a task for scheduled execution."""
        self._tasks.append(ScheduledTask(
            name=name,
            category=category,
            coro_factory=coro_factory,
        ))

    async def execute(self, timeout: float | None = None) -> dict[str, Any]:
        """Run all registered tasks according to their concurrency policies.

        Returns a dict mapping task name → result (or None on error).
        """
        reads = [t for t in self._tasks if t.category == TaskCategory.READ]
        writes = [t for t in self._tasks if t.category == TaskCategory.WRITE]
        verifies = [t for t in self._tasks if t.category == TaskCategory.VERIFY]

        await self._log(
            f"  [Scheduler] Dispatching: {len(reads)} READ (parallel), "
            f"{len(writes)} WRITE (serial), {len(verifies)} VERIFY (parallel).",
            style="dim",
        )

        # Phase 1: READ — fully parallel
        if reads:
            await self._run_parallel(reads, timeout=timeout)

        # Phase 2: WRITE — serial
        for task in writes:
            await self._run_single(task, timeout=timeout)

        # Phase 3: VERIFY — parallel
        if verifies:
            await self._run_parallel(verifies, timeout=timeout)

        return {t.name: t.result for t in self._tasks}

    def get_summary(self) -> list[dict[str, Any]]:
        """Return execution summary for all tasks."""
        return [
            {
                "name": t.name,
                "category": t.category.value,
                "success": t.error is None,
                "duration_s": round(t.duration_s, 3),
                "error": str(t.error)[:100] if t.error else None,
            }
            for t in self._tasks
        ]

    # ---------------------------------------------------------------- internal

    async def _run_parallel(
        self,
        tasks: list[ScheduledTask],
        timeout: float | None = None,
    ) -> None:
        """Run tasks concurrently."""
        async def _wrapped(task: ScheduledTask) -> None:
            t0 = time.monotonic()
            try:
                if timeout:
                    task.result = await asyncio.wait_for(
                        task.coro_factory(), timeout=timeout,
                    )
                else:
                    task.result = await task.coro_factory()
            except Exception as exc:
                task.error = exc
                logger.warning("[Scheduler] %s failed: %s", task.name, exc)
            finally:
                task.duration_s = time.monotonic() - t0

        await asyncio.gather(*[_wrapped(t) for t in tasks])

    async def _run_single(
        self,
        task: ScheduledTask,
        timeout: float | None = None,
    ) -> None:
        """Run a single task."""
        t0 = time.monotonic()
        try:
            if timeout:
                task.result = await asyncio.wait_for(
                    task.coro_factory(), timeout=timeout,
                )
            else:
                task.result = await task.coro_factory()
        except Exception as exc:
            task.error = exc
            logger.warning("[Scheduler] %s failed: %s", task.name, exc)
        finally:
            task.duration_s = time.monotonic() - t0
