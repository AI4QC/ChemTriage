"""Tests for the four-layer auto-compact context compression module."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from chemconsensus.consensus.auto_compact import (
    AlertLevel,
    CompactLayer,
    CompactionResult,
    ContextCompactor,
    RoundDigest,
    _CircuitBreaker,
    _PROMPT_OVERHEAD_MULTIPLIER,
    context_collapse,
    estimate_context_tokens,
    estimate_tokens,
    get_context_window,
    history_snip,
    micro_compact,
)
from chemconsensus.models.schemas import (
    RiskLevel,
    SafetyIssue,
    SafetyReport,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_config(**overrides):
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


def _make_report(
    agent_name: str = "TestAgent",
    risk: RiskLevel = RiskLevel.LOW,
    summary: str = "OK",
    issues: list[SafetyIssue] | None = None,
) -> SafetyReport:
    return SafetyReport(
        agent_name=agent_name,
        overall_risk=risk,
        issues=issues or [SafetyIssue(
            description=f"Issue from {agent_name}",
            risk_level=risk,
            recommendation="Fix it.",
        )],
        is_safe=risk in (RiskLevel.LOW, RiskLevel.MEDIUM),
        summary=summary,
    )


def _make_state_context(n_reports: int = 5, text_size: int = 500):
    """Create a MagicMock StateContext with controllable text volume."""
    ctx = MagicMock()
    ctx.instruction = "Synthesize aspirin via standard esterification"
    ctx.round_num = 2
    ctx.history = []
    ctx.linter_error = None
    ctx.round_digests = []

    plan_mock = MagicMock()
    plan_mock.model_dump_json.return_value = '{"title": "Aspirin"}' + ("x" * text_size)
    ctx.plan = plan_mock

    # Use MagicMock wrappers for reports (Pydantic models disallow method override)
    mock_reports = []
    for i in range(n_reports):
        risk = RiskLevel.HIGH if i % 3 == 0 else RiskLevel.LOW
        real = _make_report(f"Agent_{i}", risk, "A" * text_size)
        m = MagicMock(wraps=real)
        m.agent_name = real.agent_name
        m.overall_risk = real.overall_risk
        m.issues = list(real.issues)  # mutable copy
        m.is_safe = real.is_safe
        m.summary = real.summary
        m.confidence_score = real.confidence_score
        m.model_dump_json.return_value = '{"a":"' + ("B" * text_size) + '"}'
        mock_reports.append(m)
    ctx.reports = mock_reports
    ctx.combined_report = MagicMock()

    ctx.trajectory = [
        {"temperature_c": 80, "q_gen_w": 10, "pressure_bar": 1.0, "verbose_data": "D" * text_size}
        for _ in range(8)
    ]
    ctx.experimental_priors = {
        "priors": {"activation_energy": 50.0},
        "fidelity": "moderate",
        "raw_text": "X" * 2000,
        "raw_abstract": "Y" * 500,
    }
    return ctx


# ---------------------------------------------------------------------------
# Token estimation
# ---------------------------------------------------------------------------

class TestEstimateTokens:
    def test_empty(self):
        assert estimate_tokens("") == 0

    def test_nonempty(self):
        t = estimate_tokens("Hello, chemical synthesis plan.")
        assert 0 < t < 100

    def test_long(self):
        assert estimate_tokens("x " * 10_000) > 1000


class TestGetContextWindow:
    def test_known(self):
        assert get_context_window("gpt-4-turbo") == 128_000

    def test_claude(self):
        assert get_context_window("claude-opus-4-6") == 200_000

    def test_unknown(self):
        assert get_context_window("mystery-model") == 128_000

    def test_none(self):
        assert get_context_window(None) == 128_000

    def test_fuzzy(self):
        assert get_context_window("gpt-4-turbo-preview") == 128_000


class TestEstimateContextTokens:
    def test_minimal(self):
        ctx = MagicMock()
        ctx.instruction = "test"
        ctx.plan = None
        ctx.reports = []
        ctx.combined_report = None
        ctx.trajectory = []
        ctx.experimental_priors = None
        ctx.history = []
        ctx.round_digests = []
        ctx.linter_error = None
        t = estimate_context_tokens(ctx)
        assert t > 0

    def test_overhead_multiplier(self):
        ctx = MagicMock()
        ctx.instruction = "a" * 1000
        ctx.plan = None
        ctx.reports = []
        ctx.combined_report = None
        ctx.trajectory = []
        ctx.experimental_priors = None
        ctx.history = []
        ctx.round_digests = []
        ctx.linter_error = None
        with_overhead = estimate_context_tokens(ctx, include_overhead=True)
        without = estimate_context_tokens(ctx, include_overhead=False)
        assert with_overhead == int(without * _PROMPT_OVERHEAD_MULTIPLIER)

    def test_scales_with_reports(self):
        small = _make_state_context(n_reports=2, text_size=100)
        large = _make_state_context(n_reports=10, text_size=100)
        assert estimate_context_tokens(large) > estimate_context_tokens(small)


# ---------------------------------------------------------------------------
# CircuitBreaker
# ---------------------------------------------------------------------------

class TestCircuitBreaker:
    def test_trips_after_max(self):
        cb = _CircuitBreaker(max_failures=3)
        for _ in range(3):
            cb.record_failure()
        assert cb.tripped

    def test_success_resets(self):
        cb = _CircuitBreaker(max_failures=3)
        cb.record_failure()
        cb.record_failure()
        cb.record_success()
        assert cb.consecutive_failures == 0
        assert not cb.tripped

    def test_reset(self):
        cb = _CircuitBreaker(max_failures=2)
        cb.record_failure()
        cb.record_failure()
        assert cb.tripped
        cb.reset()
        assert not cb.tripped


# ---------------------------------------------------------------------------
# Layer 0: HISTORY_SNIP
# ---------------------------------------------------------------------------

class TestHistorySnip:
    def test_trims_trajectory_keys(self):
        ctx = MagicMock()
        ctx.trajectory = [
            {"temperature_c": 80, "q_gen_w": 10, "verbose_data": "x" * 500, "debug_log": "y" * 300},
            {"temperature_c": 90, "pressure_bar": 2.0, "internal_state": {"a": 1}},
        ]
        ctx.experimental_priors = None
        ctx.linter_error = None
        ctx.round_num = 1

        snipped = history_snip(ctx)
        assert snipped > 0
        for step in ctx.trajectory:
            assert "verbose_data" not in step
            assert "debug_log" not in step
            assert "internal_state" not in step
            assert "temperature_c" in step

    def test_strips_raw_text_from_priors(self):
        ctx = MagicMock()
        ctx.trajectory = []
        ctx.experimental_priors = {
            "priors": {"activation_energy": 50.0},
            "fidelity": "high",
            "raw_text": "X" * 5000,
            "raw_abstract": "Y" * 1000,
        }
        ctx.linter_error = None
        ctx.round_num = 1

        snipped = history_snip(ctx)
        assert snipped >= 2
        assert "raw_text" not in ctx.experimental_priors
        assert "raw_abstract" not in ctx.experimental_priors
        assert "priors" in ctx.experimental_priors

    def test_clears_stale_linter_error(self):
        ctx = MagicMock()
        ctx.trajectory = []
        ctx.experimental_priors = None
        ctx.linter_error = "Some old linter error"
        ctx.round_num = 2  # > 1 → stale

        snipped = history_snip(ctx)
        assert snipped >= 1
        assert ctx.linter_error is None

    def test_keeps_linter_error_round_1(self):
        ctx = MagicMock()
        ctx.trajectory = []
        ctx.experimental_priors = None
        ctx.linter_error = "Current linter error"
        ctx.round_num = 1

        history_snip(ctx)
        assert ctx.linter_error == "Current linter error"

    def test_noop_when_clean(self):
        ctx = MagicMock()
        ctx.trajectory = [{"temperature_c": 50}]
        ctx.experimental_priors = {"priors": {"x": 1}}
        ctx.linter_error = None
        ctx.round_num = 1
        assert history_snip(ctx) == 0


# ---------------------------------------------------------------------------
# Layer 1: MICRO_COMPACT
# ---------------------------------------------------------------------------

class TestMicroCompact:
    def test_caps_summary_length(self):
        ctx = MagicMock()
        r = MagicMock()
        r.summary = "A" * 300
        r.issues = []
        ctx.reports = [r]
        ctx.trajectory = []
        ctx.combined_report = None

        mods = micro_compact(ctx)
        assert mods > 0
        assert len(r.summary) <= 150

    def test_trims_trajectory_to_5(self):
        ctx = MagicMock()
        ctx.reports = []
        ctx.trajectory = [{"step": i} for i in range(12)]
        ctx.combined_report = None

        mods = micro_compact(ctx)
        assert mods > 0
        assert len(ctx.trajectory) == 5

    def test_drops_combined_report(self):
        ctx = MagicMock()
        ctx.reports = []
        ctx.trajectory = []
        ctx.combined_report = MagicMock()  # non-None

        mods = micro_compact(ctx)
        assert mods >= 1
        assert ctx.combined_report is None

    def test_deduplicates_issues(self):
        ctx = MagicMock()
        issue1 = MagicMock()
        issue1.description = "Temperature exceeds safe limit"
        issue1.recommendation = "OK"
        issue2 = MagicMock()
        issue2.description = "Temperature exceeds safe limit"  # duplicate
        issue2.recommendation = "OK"
        issue3 = MagicMock()
        issue3.description = "Pressure too high"
        issue3.recommendation = "OK"

        r1 = MagicMock()
        r1.summary = "Short"
        r1.issues = [issue1, issue3]
        r2 = MagicMock()
        r2.summary = "Short"
        r2.issues = [issue2]

        ctx.reports = [r1, r2]
        ctx.trajectory = []
        ctx.combined_report = None

        mods = micro_compact(ctx)
        assert mods >= 1
        # issue2 is duplicate of issue1, should be removed from r2
        assert len(r2.issues) == 0


# ---------------------------------------------------------------------------
# Layer 2: CONTEXT_COLLAPSE
# ---------------------------------------------------------------------------

class TestContextCollapse:
    def test_creates_digest(self):
        ctx = MagicMock()
        ctx.round_num = 2
        ctx.round_digests = []

        reports = [
            _make_report("Toxicologist", RiskLevel.CRITICAL, "Lethal dose"),
            _make_report("ChemEngineer", RiskLevel.LOW, "All clear"),
        ]
        ctx.reports = reports
        ctx.combined_report = MagicMock()

        digest = context_collapse(ctx, current_round=2)

        assert digest is not None
        assert digest.round_num == 2
        assert digest.report_count == 2
        assert "Toxicologist" in digest.agent_verdicts
        assert digest.overall_risk == "critical"
        assert not digest.is_safe
        assert len(digest.critical_issues) >= 1

    def test_clears_reports_after_collapse(self):
        ctx = MagicMock()
        ctx.round_num = 1
        ctx.round_digests = []
        ctx.reports = [_make_report("A", RiskLevel.LOW)]
        ctx.combined_report = MagicMock()

        context_collapse(ctx)

        assert ctx.reports == []
        assert ctx.combined_report is None
        assert len(ctx.round_digests) == 1

    def test_noop_on_empty_reports(self):
        ctx = MagicMock()
        ctx.reports = []
        ctx.round_digests = []
        assert context_collapse(ctx) is None

    def test_accumulates_digests(self):
        ctx = MagicMock()
        ctx.round_digests = []

        for rn in range(1, 4):
            ctx.round_num = rn
            ctx.reports = [_make_report(f"Agent_R{rn}", RiskLevel.MEDIUM)]
            ctx.combined_report = MagicMock()
            context_collapse(ctx, current_round=rn)

        assert len(ctx.round_digests) == 3
        assert ctx.round_digests[0].round_num == 1
        assert ctx.round_digests[2].round_num == 3


# ---------------------------------------------------------------------------
# ContextCompactor — check_pressure / get_usage_stats
# ---------------------------------------------------------------------------

class TestCheckPressure:
    def test_ok_level(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        ctx = _make_state_context(n_reports=1, text_size=10)
        ctx.round_digests = []
        level = compactor.check_pressure(ctx, model="claude-opus-4-6")
        assert level == AlertLevel.OK

    def test_returns_valid_alert_level(self):
        cfg = _make_config(
            compact_warning_threshold=0.10,
            compact_compress_threshold=0.20,
            compact_blocking_threshold=0.30,
        )
        compactor = ContextCompactor(cfg)
        ctx = _make_state_context(n_reports=2, text_size=500)
        ctx.round_digests = []
        level = compactor.check_pressure(ctx, model="gpt-4")  # 8192 window
        assert isinstance(level, AlertLevel)


class TestGetUsageStats:
    def test_returns_expected_keys(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        ctx = _make_state_context(n_reports=1, text_size=10)
        ctx.round_digests = []
        stats = compactor.get_usage_stats(ctx, model="gpt-4-turbo")
        assert set(stats.keys()) == {
            "tokens_used", "context_window", "usage_ratio",
            "alert_level", "circuit_breaker_tripped",
        }
        assert stats["circuit_breaker_tripped"] is False


# ---------------------------------------------------------------------------
# ContextCompactor — full pipeline
# ---------------------------------------------------------------------------

def _make_snip_resistant_ctx(n_reports: int = 4, text_size: int = 1000):
    """Context where Layers 0/1/2 can't drop enough to exit early.

    All trajectory keys are in the keep-set, priors have no raw_text,
    report text is heavy, and the instruction + plan are bulky enough
    that even after collapse the token estimate stays above the threshold.
    Use with model="gpt-4" (8192 window) and low thresholds.
    """
    ctx = MagicMock()
    ctx.instruction = "Z" * text_size * 3  # large instruction (never compressed)
    ctx.round_num = 2
    ctx.history = []
    ctx.linter_error = None
    ctx.round_digests = []

    plan = MagicMock()
    plan.model_dump_json.return_value = '{"p":"' + ("P" * text_size * 3) + '"}'
    ctx.plan = plan

    mock_reports = []
    for i in range(n_reports):
        risk = RiskLevel.HIGH if i % 2 == 0 else RiskLevel.LOW
        real = _make_report(f"Agent_{i}", risk, "S" * 140)
        m = MagicMock(wraps=real)
        m.agent_name = real.agent_name
        m.overall_risk = real.overall_risk
        m.issues = list(real.issues)
        m.is_safe = real.is_safe
        m.summary = real.summary
        m.confidence_score = real.confidence_score
        m.model_dump_json.return_value = '{"d":"' + ("R" * text_size) + '"}'
        mock_reports.append(m)
    ctx.reports = mock_reports
    ctx.combined_report = None

    ctx.trajectory = [{"temperature_c": 80 + i, "q_gen_w": 10} for i in range(3)]
    ctx.experimental_priors = {"priors": {"activation_energy": 50.0}, "fidelity": "high"}
    return ctx


class TestRunPipeline:
    @pytest.mark.asyncio
    async def test_layers_0_1_run_always(self):
        """Even when pressure is OK, layers 0 and 1 still clean up."""
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        ctx = _make_state_context(n_reports=2, text_size=50)
        ctx.round_digests = []
        ctx.trajectory = [{"temperature_c": 80, "verbose_data": "X" * 500}]
        ctx.experimental_priors = {"priors": {"x": 1}, "raw_text": "Y" * 1000}
        ctx.linter_error = "old"
        ctx.round_num = 2

        result = await compactor.run_pipeline(ctx, model="claude-opus-4-6")
        assert result.success
        assert CompactLayer.HISTORY_SNIP.value in result.layers_applied
        assert "raw_text" not in ctx.experimental_priors

    @pytest.mark.asyncio
    async def test_deterministic_fallback_when_breaker_tripped(self):
        # Use gpt-4 (8192 window) + big text so pipeline reaches Layer 3
        cfg = _make_config(compact_compress_threshold=0.01, compact_warning_threshold=0.005)
        compactor = ContextCompactor(cfg)
        compactor._breaker.tripped = True

        ctx = _make_snip_resistant_ctx(n_reports=4, text_size=1000)
        result = await compactor.run_pipeline(ctx, model="gpt-4", round_num=2)

        assert result.success
        assert CompactLayer.AUTO_COMPACT_DETERMINISTIC.value in result.layers_applied

    @pytest.mark.asyncio
    async def test_llm_path_with_mock(self):
        cfg = _make_config(compact_compress_threshold=0.01, compact_warning_threshold=0.005)
        compactor = ContextCompactor(cfg)

        ctx = _make_snip_resistant_ctx(n_reports=3, text_size=1000)

        mock_summary = '{"round_summary":"Safe","critical_issues":[],"medium_issues":[],"key_recommendations":[],"token_note":"ok"}'

        with patch("chemconsensus.consensus.auto_compact.LLMClient") as MockClient:
            instance = MockClient.return_value
            instance.acall = AsyncMock(return_value=mock_summary)

            result = await compactor.run_pipeline(ctx, model="gpt-4", round_num=2)

        assert result.success
        instance.acall.assert_called_once()

    @pytest.mark.asyncio
    async def test_llm_failure_falls_back_to_deterministic(self):
        cfg = _make_config(compact_compress_threshold=0.01, compact_warning_threshold=0.005)
        compactor = ContextCompactor(cfg)

        ctx = _make_snip_resistant_ctx(n_reports=3, text_size=1000)

        with patch("chemconsensus.consensus.auto_compact.LLMClient") as MockClient:
            instance = MockClient.return_value
            instance.acall = AsyncMock(side_effect=Exception("API down"))

            result = await compactor.run_pipeline(ctx, model="gpt-4", round_num=2)

        assert result.success
        assert CompactLayer.AUTO_COMPACT_DETERMINISTIC.value in result.layers_applied
        assert compactor._breaker.consecutive_failures == 1

    @pytest.mark.asyncio
    async def test_circuit_breaker_trips(self):
        cfg = _make_config(
            compact_compress_threshold=0.01,
            compact_warning_threshold=0.005,
            compact_circuit_breaker_max=2,
        )
        compactor = ContextCompactor(cfg)

        with patch("chemconsensus.consensus.auto_compact.LLMClient") as MockClient:
            instance = MockClient.return_value
            instance.acall = AsyncMock(side_effect=Exception("fail"))

            for i in range(3):
                ctx = _make_snip_resistant_ctx(n_reports=2, text_size=1000)
                await compactor.run_pipeline(ctx, model="gpt-4", round_num=i + 1)

        assert compactor._breaker.tripped


class TestCompactBackwardCompat:
    @pytest.mark.asyncio
    async def test_compact_alias_works(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        ctx = _make_state_context(n_reports=1, text_size=10)
        ctx.round_digests = []
        result = await compactor.compact(ctx, model="gpt-4-turbo")
        assert result.success


class TestResetCircuitBreaker:
    def test_reset(self):
        cfg = _make_config()
        compactor = ContextCompactor(cfg)
        compactor._breaker.tripped = True
        compactor._breaker.consecutive_failures = 5
        compactor.reset_circuit_breaker()
        assert not compactor._breaker.tripped
        assert compactor._breaker.consecutive_failures == 0


# ---------------------------------------------------------------------------
# RoundDigest structure
# ---------------------------------------------------------------------------

class TestRoundDigest:
    def test_fields(self):
        d = RoundDigest(
            round_num=1,
            agent_verdicts={"Tox": "critical", "Eng": "low"},
            critical_issues=["Lethal dose exceeded"],
            one_line_summaries=["[Tox] Bad", "[Eng] Good"],
            overall_risk="critical",
            is_safe=False,
            report_count=2,
        )
        assert d.round_num == 1
        assert len(d.critical_issues) == 1
        assert d.report_count == 2
