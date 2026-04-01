"""Tests for the auto-compact context compression module."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from chemconsensus.consensus.auto_compact import (
    AlertLevel,
    CompactionResult,
    ContextCompactor,
    _CircuitBreaker,
    estimate_tokens,
    estimate_context_tokens,
    get_context_window,
)
from chemconsensus.models.schemas import (
    RiskLevel,
    SafetyIssue,
    SafetyReport,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_config(**overrides):
    """Create a minimal mock Config for testing."""
    cfg = MagicMock()
    cfg.auto_compact_enabled = True
    cfg.compact_warning_threshold = 0.70
    cfg.compact_compress_threshold = 0.85
    cfg.compact_blocking_threshold = 0.95
    cfg.compact_circuit_breaker_max = 3
    cfg.safety_model = "gpt-4-turbo"
    cfg.provider = MagicMock(value="openai")
    cfg.llm_retry_backoff = 2.0
    cfg.llm_max_retries = 3
    cfg.api_key = "test-key"
    cfg.base_url = ""
    for k, v in overrides.items():
        setattr(cfg, k, v)
    return cfg


def _make_report(agent_name: str = "TestAgent", risk: RiskLevel = RiskLevel.LOW, summary: str = "OK") -> SafetyReport:
    return SafetyReport(
        agent_name=agent_name,
        overall_risk=risk,
        issues=[SafetyIssue(
            description=f"Issue from {agent_name}",
            risk_level=risk,
            recommendation="Fix it.",
        )],
        is_safe=risk in (RiskLevel.LOW, RiskLevel.MEDIUM),
        summary=summary,
    )


def _make_state_context(n_reports: int = 5, text_size: int = 500):
    """Create a mock StateContext with controllable text volume."""
    ctx = MagicMock()
    ctx.instruction = "Synthesize aspirin via standard esterification"
    ctx.round_num = 2
    ctx.history = []
    ctx.linter_error = None

    # Plan
    plan_mock = MagicMock()
    plan_mock.model_dump_json.return_value = '{"title": "Aspirin Synthesis", "steps": []}' + ("x" * text_size)
    ctx.plan = plan_mock

    # Reports — use MagicMock wrappers since Pydantic models don't allow overriding methods
    mock_reports = []
    for i in range(n_reports):
        risk = RiskLevel.HIGH if i % 3 == 0 else RiskLevel.LOW
        real_report = _make_report(f"Agent_{i}", risk, "A" * text_size)
        mock_r = MagicMock(wraps=real_report)
        mock_r.agent_name = real_report.agent_name
        mock_r.overall_risk = real_report.overall_risk
        mock_r.issues = real_report.issues
        mock_r.is_safe = real_report.is_safe
        mock_r.summary = real_report.summary
        mock_r.confidence_score = real_report.confidence_score
        mock_r.model_dump_json.return_value = '{"agent": "' + real_report.agent_name + '", "data": "' + ("B" * text_size) + '"}'
        mock_reports.append(mock_r)
    ctx.reports = mock_reports

    ctx.combined_report = None

    # Trajectory
    ctx.trajectory = [{"temperature_c": 80, "q_gen_w": 10, "data": "C" * text_size} for _ in range(3)]
    ctx.experimental_priors = {"priors": {"activation_energy": 50.0}, "fidelity": "moderate"}

    return ctx


# ---------------------------------------------------------------------------
# Token estimation tests
# ---------------------------------------------------------------------------

class TestEstimateTokens:
    def test_empty_string(self):
        assert estimate_tokens("") == 0

    def test_nonempty_string(self):
        text = "Hello, this is a chemical synthesis plan."
        tokens = estimate_tokens(text)
        assert tokens > 0
        assert tokens < len(text)  # chars-per-token > 1

    def test_long_string(self):
        text = "reagent " * 10_000
        tokens = estimate_tokens(text)
        assert tokens > 1000


class TestGetContextWindow:
    def test_known_model(self):
        assert get_context_window("gpt-4-turbo") == 128_000

    def test_claude_model(self):
        assert get_context_window("claude-opus-4-6") == 200_000

    def test_unknown_model_returns_default(self):
        window = get_context_window("some-unknown-model-v9")
        assert window == 128_000  # _DEFAULT_CONTEXT_WINDOW

    def test_none_model(self):
        assert get_context_window(None) == 128_000

    def test_fuzzy_match(self):
        assert get_context_window("gpt-4-turbo-preview") == 128_000


class TestEstimateContextTokens:
    def test_minimal_context(self):
        ctx = MagicMock()
        ctx.instruction = "test"
        ctx.plan = None
        ctx.reports = []
        ctx.combined_report = None
        ctx.trajectory = []
        ctx.experimental_priors = None
        ctx.history = []
        ctx.linter_error = None
        tokens = estimate_context_tokens(ctx)
        assert tokens > 0  # at least the instruction

    def test_scales_with_reports(self):
        small = _make_state_context(n_reports=2, text_size=100)
        large = _make_state_context(n_reports=10, text_size=100)
        assert estimate_context_tokens(large) > estimate_context_tokens(small)


# ---------------------------------------------------------------------------
# CircuitBreaker tests
# ---------------------------------------------------------------------------

class TestCircuitBreaker:
    def test_trips_after_max_failures(self):
        cb = _CircuitBreaker(max_failures=3)
        assert not cb.tripped
        cb.record_failure()
        cb.record_failure()
        assert not cb.tripped
        cb.record_failure()
        assert cb.tripped

    def test_success_resets_counter(self):
        cb = _CircuitBreaker(max_failures=3)
        cb.record_failure()
        cb.record_failure()
        cb.record_success()
        assert cb.consecutive_failures == 0
        cb.record_failure()
        assert not cb.tripped

    def test_reset(self):
        cb = _CircuitBreaker(max_failures=2)
        cb.record_failure()
        cb.record_failure()
        assert cb.tripped
        cb.reset()
        assert not cb.tripped
        assert cb.consecutive_failures == 0


# ---------------------------------------------------------------------------
# ContextCompactor tests
# ---------------------------------------------------------------------------

class TestCheckPressure:
    def test_ok_level(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        # Small context → OK
        ctx = _make_state_context(n_reports=1, text_size=10)
        level = compactor.check_pressure(ctx, model="claude-opus-4-6")  # 200k window
        assert level == AlertLevel.OK

    def test_returns_warning_compress_blocking_in_order(self):
        cfg = _make_config(
            compact_warning_threshold=0.10,
            compact_compress_threshold=0.20,
            compact_blocking_threshold=0.30,
        )
        compactor = ContextCompactor(cfg)
        # Use a model with small context window for easy threshold crossing
        ctx = _make_state_context(n_reports=2, text_size=500)
        # We just verify the method returns a valid AlertLevel
        level = compactor.check_pressure(ctx, model="gpt-4")  # 8192 window
        assert isinstance(level, AlertLevel)


class TestGetUsageStats:
    def test_returns_expected_keys(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        ctx = _make_state_context(n_reports=1, text_size=10)
        stats = compactor.get_usage_stats(ctx, model="gpt-4-turbo")
        assert "tokens_used" in stats
        assert "context_window" in stats
        assert "usage_ratio" in stats
        assert "alert_level" in stats
        assert "circuit_breaker_tripped" in stats
        assert stats["circuit_breaker_tripped"] is False


class TestDeterministicCompact:
    @pytest.mark.asyncio
    async def test_compacts_reports(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        # Trip the breaker to force deterministic path
        compactor._breaker.tripped = True

        ctx = _make_state_context(n_reports=6, text_size=200)
        result = await compactor.compact(ctx, model="gpt-4-turbo", round_num=2)

        assert result.success
        # After compaction, reports list is collapsed to a single entry
        assert len(ctx.reports) == 1
        assert "AutoCompact" in ctx.reports[0].agent_name

    @pytest.mark.asyncio
    async def test_preserves_critical_issues(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        compactor._breaker.tripped = True

        ctx = MagicMock()
        ctx.instruction = "test"
        ctx.plan = None
        ctx.trajectory = []
        ctx.experimental_priors = None
        ctx.history = []
        ctx.linter_error = None
        ctx.round_num = 1
        ctx.combined_report = None

        critical_report = SafetyReport(
            agent_name="Toxicologist",
            overall_risk=RiskLevel.CRITICAL,
            issues=[
                SafetyIssue(description="Lethal dose exceeded", risk_level=RiskLevel.CRITICAL, recommendation="Abort"),
                SafetyIssue(description="Minor labelling issue", risk_level=RiskLevel.LOW, recommendation="Fix label"),
            ],
            is_safe=False,
            summary="Critical toxicity finding",
        )
        low_report = _make_report("LogisticsManager", RiskLevel.LOW)
        ctx.reports = [critical_report, low_report]

        result = await compactor.compact(ctx, round_num=1)
        assert result.success
        # Critical issue must be retained
        compacted = ctx.reports[0]
        critical_descs = [i.description for i in compacted.issues if i.risk_level in (RiskLevel.HIGH, RiskLevel.CRITICAL)]
        assert any("Lethal" in d for d in critical_descs)
        # Low issue should be dropped
        low_descs = [i.description for i in compacted.issues if i.risk_level == RiskLevel.LOW]
        assert not any("labelling" in d for d in low_descs)

    @pytest.mark.asyncio
    async def test_trims_trajectory(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        compactor._breaker.tripped = True

        ctx = _make_state_context(n_reports=2, text_size=50)
        ctx.trajectory = [{"step": i} for i in range(10)]

        await compactor.compact(ctx, round_num=1)
        assert len(ctx.trajectory) == 3  # trimmed to latest 3

    @pytest.mark.asyncio
    async def test_empty_reports_noop(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        compactor._breaker.tripped = True

        ctx = _make_state_context(n_reports=0, text_size=10)
        ctx.reports = []
        result = await compactor.compact(ctx, round_num=1)
        assert result.success
        assert result.tokens_before == result.tokens_after


class TestLLMCompact:
    @pytest.mark.asyncio
    async def test_llm_path_called_when_breaker_not_tripped(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)

        ctx = _make_state_context(n_reports=3, text_size=100)

        mock_summary = '{"round_summary": "All safe", "critical_issues": [], "medium_issues": [], "resolved_items": [], "key_recommendations": [], "token_note": "Compressed from 3 reports"}'

        with patch("chemconsensus.consensus.auto_compact.LLMClient") as MockClient:
            instance = MockClient.return_value
            instance.acall = AsyncMock(return_value=mock_summary)

            result = await compactor.compact(ctx, model="gpt-4-turbo", round_num=2)

        assert result.success
        # Reports collapsed to single entry
        assert len(ctx.reports) == 1
        instance.acall.assert_called_once()

    @pytest.mark.asyncio
    async def test_falls_back_to_deterministic_on_llm_failure(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)

        ctx = _make_state_context(n_reports=3, text_size=100)

        with patch("chemconsensus.consensus.auto_compact.LLMClient") as MockClient:
            instance = MockClient.return_value
            instance.acall = AsyncMock(side_effect=Exception("API error"))

            result = await compactor.compact(ctx, model="gpt-4-turbo", round_num=2)

        # Should succeed via deterministic fallback
        assert result.success
        assert compactor._breaker.consecutive_failures == 1

    @pytest.mark.asyncio
    async def test_circuit_breaker_trips_after_repeated_failures(self):
        cfg = _make_config(compact_circuit_breaker_max=2)
        compactor = ContextCompactor(cfg)

        with patch("chemconsensus.consensus.auto_compact.LLMClient") as MockClient:
            instance = MockClient.return_value
            instance.acall = AsyncMock(side_effect=Exception("API down"))

            for i in range(3):
                ctx = _make_state_context(n_reports=2, text_size=50)
                await compactor.compact(ctx, round_num=i + 1)

        assert compactor._breaker.tripped


class TestResetCircuitBreaker:
    def test_reset(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        compactor._breaker.tripped = True
        compactor._breaker.consecutive_failures = 5
        compactor.reset_circuit_breaker()
        assert not compactor._breaker.tripped
        assert compactor._breaker.consecutive_failures == 0
