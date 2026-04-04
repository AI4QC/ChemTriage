"""Tests for Phase C advanced consensus patterns (8 modules)."""

import asyncio
import pytest
from unittest.mock import MagicMock, AsyncMock, patch


# ── MicroCompact ──────────────────────────────────────────────────

class TestMicroCompact:
    def test_compact_trajectory_short(self):
        """Trajectory shorter than keep_last should pass through unchanged."""
        from chemconsensus.consensus.micro_compact import compact_trajectory
        traj = [{"step": 1, "temperature_c": 25}]
        assert compact_trajectory(traj, keep_last=3) == traj

    def test_compact_trajectory_long(self):
        """Trajectory longer than keep_last should produce summary + tail."""
        from chemconsensus.consensus.micro_compact import compact_trajectory
        traj = [
            {"step": i, "temperature_c": 20 + i, "q_gen_w": i * 10}
            for i in range(10)
        ]
        result = compact_trajectory(traj, keep_last=3)
        assert len(result) == 4  # 1 summary + 3 kept
        assert result[0]["step"] == "summary"
        assert result[0]["original_steps"] == 7
        assert result[0]["max_temperature_c"] == 26  # steps 0-6, max = 20+6

    def test_compact_pubchem_payload(self):
        """Should strip PubChem payload to safety-critical fields only."""
        from chemconsensus.consensus.micro_compact import compact_pubchem_payload
        payload = {
            "name": "Acetone",
            "cas": "67-64-1",
            "ghs_hazard_codes": ["H225"],
            "molecular_formula": "C3H6O",
            "signal_word": "Danger",
            "irrelevant_field": "should be dropped",
            "some_blob": {"nested": "data"},
        }
        result = compact_pubchem_payload(payload)
        assert "name" in result
        assert "cas" in result
        assert "ghs_hazard_codes" in result
        assert "irrelevant_field" not in result
        assert "some_blob" not in result

    def test_compact_reports_to_digests(self):
        """Should reduce SafetyReport-like objects to one-line digests."""
        from chemconsensus.consensus.micro_compact import compact_reports_to_digests
        report = MagicMock()
        report.agent_name = "Toxicologist"
        report.overall_risk = "HIGH"
        report.summary = "Acetone is flammable"
        report.issues = [MagicMock(), MagicMock()]
        digests = compact_reports_to_digests([report])
        assert len(digests) == 1
        assert digests[0]["agent"] == "Toxicologist"
        assert digests[0]["issues"] == 2

    def test_run_micro_compact(self):
        """Should compact StateContext fields in place."""
        from chemconsensus.consensus.micro_compact import run_micro_compact
        ctx = MagicMock()
        ctx.trajectory = [{"step": i, "temperature_c": i} for i in range(10)]
        ctx.experimental_priors = None
        ctx.round_digests = []
        ctx.history = ["r1", "r2", "r3", "r4"]

        result = run_micro_compact(ctx)
        assert "trajectory" in result.fields_compacted
        assert "history" in result.fields_compacted
        assert len(ctx.history) == 2


# ── ConcurrencyPartitioner ───────────────────────────────────────

class TestConcurrencyPartitioner:
    def test_classify_read_only(self):
        from chemconsensus.consensus.concurrency_partition import classify_agent
        assert classify_agent("toxicologist") is True
        assert classify_agent("ethical_reviewer") is True

    def test_classify_mutating(self):
        from chemconsensus.consensus.concurrency_partition import classify_agent
        assert classify_agent("planner") is False
        assert classify_agent("arbiter") is False

    def test_classify_unknown_defaults_read_only(self):
        from chemconsensus.consensus.concurrency_partition import classify_agent
        assert classify_agent("some_new_agent") is True

    def test_partition_all_read_only(self):
        from chemconsensus.consensus.concurrency_partition import (
            ConcurrencyPartitioner, AgentCall,
        )
        calls = [
            AgentCall(agent_key="toxicologist", coro_factory=AsyncMock(), is_read_only=True),
            AgentCall(agent_key="fire_safety", coro_factory=AsyncMock(), is_read_only=True),
        ]
        p = ConcurrencyPartitioner()
        batches = p.partition(calls)
        assert len(batches) == 1
        assert batches[0].parallel is True
        assert len(batches[0].calls) == 2

    def test_partition_mixed(self):
        from chemconsensus.consensus.concurrency_partition import (
            ConcurrencyPartitioner, AgentCall,
        )
        calls = [
            AgentCall(agent_key="toxicologist", coro_factory=AsyncMock(), is_read_only=True),
            AgentCall(agent_key="planner", coro_factory=AsyncMock(), is_read_only=False),
            AgentCall(agent_key="fire_safety", coro_factory=AsyncMock(), is_read_only=True),
        ]
        p = ConcurrencyPartitioner()
        batches = p.partition(calls)
        assert len(batches) == 3
        assert batches[0].parallel is True
        assert batches[1].parallel is False
        assert batches[2].parallel is True

    @pytest.mark.asyncio
    async def test_execute(self):
        from chemconsensus.consensus.concurrency_partition import (
            ConcurrencyPartitioner, AgentCall,
        )

        async def make_a():
            return "result_a"

        async def make_b():
            return "result_b"

        calls = [
            AgentCall(agent_key="toxicologist", coro_factory=make_a, is_read_only=True),
            AgentCall(agent_key="fire_safety", coro_factory=make_b, is_read_only=True),
        ]
        p = ConcurrencyPartitioner()
        completed = await p.execute(calls)
        assert all(c.result is not None for c in completed)
        assert completed[0].result == "result_a"
        assert completed[1].result == "result_b"


# ── ToolHooks ────────────────────────────────────────────────────

class TestToolHooks:
    @pytest.mark.asyncio
    async def test_pre_hook_runs(self):
        from chemconsensus.tools.tool_hooks import HookRegistry, HookResult
        registry = HookRegistry()

        def my_hook(tool_name, tool_input):
            return HookResult(messages=["checked"])

        registry.register_pre_hook("sandbox_*", my_hook)
        result = await registry.run_pre_hooks("sandbox_run", {"cmd": "ls"})
        assert not result.blocked
        assert "checked" in result.messages

    @pytest.mark.asyncio
    async def test_pre_hook_blocks(self):
        from chemconsensus.tools.tool_hooks import HookRegistry, HookResult
        registry = HookRegistry()

        def blocking_hook(tool_name, tool_input):
            return HookResult(blocked=True, reason="forbidden")

        registry.register_pre_hook("*", blocking_hook)
        result = await registry.run_pre_hooks("any_tool", {})
        assert result.blocked
        assert result.reason == "forbidden"

    @pytest.mark.asyncio
    async def test_post_hook_runs(self):
        from chemconsensus.tools.tool_hooks import HookRegistry, HookResult
        registry = HookRegistry()

        def audit_hook(tool_name, tool_input, tool_output):
            return HookResult(messages=[f"audited {tool_output}"])

        registry.register_post_hook("*", audit_hook)
        result = await registry.run_post_hooks("sandbox_run", {}, "ok")
        assert "audited ok" in result.messages

    @pytest.mark.asyncio
    async def test_hook_timeout(self):
        import asyncio
        from chemconsensus.tools.tool_hooks import HookRegistry, HookResult

        registry = HookRegistry()

        async def slow_hook(tool_name, tool_input):
            await asyncio.sleep(10)
            return HookResult()

        registry.register_pre_hook("*", slow_hook, timeout_s=0.1)
        result = await registry.run_pre_hooks("test", {})
        assert not result.blocked
        assert any("timed out" in m for m in result.messages)

    @pytest.mark.asyncio
    async def test_pattern_matching(self):
        from chemconsensus.tools.tool_hooks import HookRegistry, HookResult
        registry = HookRegistry()

        def hook(tool_name, tool_input):
            return HookResult(messages=["matched"])

        registry.register_pre_hook("sandbox_*", hook)
        # Should match
        r1 = await registry.run_pre_hooks("sandbox_run", {})
        assert r1.messages == ["matched"]
        # Should not match
        r2 = await registry.run_pre_hooks("rag_query", {})
        assert r2.messages == []


# ── PostCompactCleanup ───────────────────────────────────────────

class TestPostCompactCleanup:
    def test_clears_plan_hashes_on_full_compact(self):
        from chemconsensus.consensus.post_compact_cleanup import run_post_compact_cleanup
        ctx = MagicMock()
        ctx.plan_history_hashes = {"hash1", "hash2", "hash3"}
        ctx.plan = MagicMock()
        ctx.plan.model_dump_json.return_value = '{"steps": []}'
        ctx.round_digests = []
        ctx.task_engine = None
        ctx.linter_error = "some error"
        ctx.linter_routing_flags = ["flag1"]

        cleared = run_post_compact_cleanup(ctx, is_full_compact=True)
        assert "plan_history_hashes" in cleared
        assert len(ctx.plan_history_hashes) == 1  # only current hash kept
        assert "linter_state" in cleared
        assert ctx.linter_error is None

    def test_trims_round_digests(self):
        from chemconsensus.consensus.post_compact_cleanup import run_post_compact_cleanup
        ctx = MagicMock()
        ctx.plan_history_hashes = set()
        ctx.plan = None
        ctx.round_digests = ["d1", "d2", "d3", "d4", "d5"]
        ctx.task_engine = None

        cleared = run_post_compact_cleanup(ctx, is_full_compact=False)
        assert "round_digests" in cleared
        assert len(ctx.round_digests) == 2

    def test_no_op_when_nothing_to_clean(self):
        from chemconsensus.consensus.post_compact_cleanup import run_post_compact_cleanup
        ctx = MagicMock()
        ctx.plan_history_hashes = set()
        ctx.plan = None
        ctx.round_digests = []
        ctx.task_engine = None

        cleared = run_post_compact_cleanup(ctx, is_full_compact=False)
        assert cleared == []


# ── ForkedAgent ──────────────────────────────────────────────────

class TestForkedAgent:
    def test_from_parent(self):
        from chemconsensus.agents.forked_agent import ForkedAgent
        from chemconsensus.config import LLMProvider

        parent = MagicMock()
        parent.config = MagicMock()
        parent.config.provider = LLMProvider.ANTHROPIC
        parent._get_agent_config.return_value = MagicMock(
            model="claude-3", provider=LLMProvider.ANTHROPIC,
        )

        forked = ForkedAgent.from_parent(parent, label="test_fork")
        assert forked.model == "claude-3"
        assert forked.provider == LLMProvider.ANTHROPIC
        assert forked.label == "test_fork"

    def test_run_forked_query_convenience(self):
        """run_forked_query should create a ForkedAgent and call run."""
        from chemconsensus.agents.forked_agent import ForkedAgent
        from chemconsensus.config import LLMProvider

        config = MagicMock()
        config.provider = LLMProvider.OPENAI
        config.prompt_cache_enabled = False
        config.cost_tracking_enabled = False
        config.max_budget_usd = 100.0

        agent = ForkedAgent(
            config=config,
            system_prompt="test",
            model="gpt-4o",
            provider=LLMProvider.OPENAI,
            label="test",
        )
        assert agent.model == "gpt-4o"
        assert agent.total_tokens == 0


# ── AgentSummariser ──────────────────────────────────────────────

class TestAgentSummariser:
    def test_start_and_get_summary(self):
        from chemconsensus.consensus.agent_summary import AgentSummariser
        config = MagicMock()
        summariser = AgentSummariser(config, interval_s=999)
        # Before tracking, no summary
        assert summariser.get_summary("toxicologist") == ""
        # After start_tracking, initial summary is set
        # (we can't actually start the loop without a running event loop)
        summariser._summaries["toxicologist"] = "Analysing acetone toxicity"
        assert summariser.get_summary("toxicologist") == "Analysing acetone toxicity"

    def test_get_all_summaries(self):
        from chemconsensus.consensus.agent_summary import AgentSummariser
        config = MagicMock()
        s = AgentSummariser(config)
        s._summaries = {"a": "doing A", "b": "doing B"}
        assert s.get_all_summaries() == {"a": "doing A", "b": "doing B"}


# ── MemoryExtractor ──────────────────────────────────────────────

class TestMemoryExtractor:
    def test_build_session_summary_empty(self):
        from chemconsensus.consensus.memory_extractor import _build_session_summary
        ctx = MagicMock()
        ctx.plan = None
        ctx.decision_result = None
        ctx.reports = []
        ctx.round_num = 1
        result = _build_session_summary(ctx)
        assert "Rounds: 1" in result

    def test_build_session_summary_with_reports(self):
        from chemconsensus.consensus.memory_extractor import _build_session_summary
        report = MagicMock()
        report.agent_name = "Toxicologist"
        report.overall_risk = "HIGH"
        report.summary = "Acetone is flammable"
        report.issues = []

        ctx = MagicMock()
        ctx.plan = None
        ctx.decision_result = None
        ctx.reports = [report]
        ctx.round_num = 2

        result = _build_session_summary(ctx)
        assert "Toxicologist" in result
        assert "Acetone is flammable" in result

    @pytest.mark.asyncio
    async def test_persist_no_facts(self):
        from chemconsensus.consensus.memory_extractor import persist_extracted_knowledge
        count = await persist_extracted_knowledge([])
        assert count == 0


# ── MagicDocs ────────────────────────────────────────────────────

class TestMagicDocs:
    def test_scan_finds_magic_docs(self, tmp_path):
        from chemconsensus.tools.magic_docs import MagicDocManager
        # Create a magic doc
        doc = tmp_path / "safety.md"
        doc.write_text("# MAGIC DOC: Safety Patterns\n\nSome content here.\n")
        # Create a non-magic doc
        (tmp_path / "readme.md").write_text("# README\nNormal doc.\n")

        mgr = MagicDocManager(search_dirs=[tmp_path])
        docs = mgr.scan()
        assert "Safety Patterns" in docs
        assert len(docs) == 1
        assert docs["Safety Patterns"] == doc

    def test_scan_no_magic_docs(self, tmp_path):
        from chemconsensus.tools.magic_docs import MagicDocManager
        (tmp_path / "normal.md").write_text("# Normal\nHello.\n")
        mgr = MagicDocManager(search_dirs=[tmp_path])
        assert mgr.scan() == {}

    def test_extract_findings(self):
        from chemconsensus.tools.magic_docs import _extract_findings
        report = MagicMock()
        report.agent_name = "FireSafety"
        report.overall_risk = "HIGH"
        report.summary = "Flash point below room temperature"
        report.issues = []

        ctx = MagicMock()
        ctx.reports = [report]
        ctx.decision_result = MagicMock()
        ctx.decision_result.decision = "ESCALATE"

        findings = _extract_findings(ctx, round_num=2)
        assert "FireSafety" in findings
        assert "ESCALATE" in findings
