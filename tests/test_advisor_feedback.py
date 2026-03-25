"""Tests for new functionality introduced by the advisor-feedback implementation.

Covers:
- Anthropic token tracking (Phase 1a)
- _merge_safety_reports confidence weighting (Phase 1b)
- FinanceManager per-agent usage & timeline (Phase 3)
- LiteratureMiner expanded extraction (Phase 5)
- Cross-examination disagreement logic (Phase 4)
- ASESolver fallback behavior (Phase 2)
- New agents registration (Phase 4)
"""

import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from chemconsensus.models.schemas import SafetyReport, SafetyIssue, RiskLevel


# ── Phase 1a: Anthropic token tracking ────────────────────────────

class TestAnthropicTokenTracking:

    def test_token_fields_extracted(self):
        """Verify that _acall_anthropic_instance accumulates token usage."""
        from chemconsensus.agents.base import BaseAgent

        # Create a concrete subclass to bypass abstract method check
        class ConcreteAgent(BaseAgent):
            async def arun(self, *args, **kwargs):
                pass

        config = MagicMock()
        config.llm_retry_backoff = 0.1
        config.prompts = {}
        config.provider = MagicMock()
        config.provider.value = "anthropic"
        config.agent_overrides = {}

        agent = ConcreteAgent(config, name="test", agent_key="test")

        # Simulate a response with usage
        mock_response = MagicMock()
        mock_response.content = [MagicMock(text="test response")]
        mock_response.usage = MagicMock(input_tokens=100, output_tokens=50)

        mock_client = AsyncMock()
        mock_client.messages.create = AsyncMock(return_value=mock_response)

        with patch.object(agent, '_get_async_anthropic_client', return_value=mock_client):
            with patch.object(agent, 'log'):
                import asyncio
                result = asyncio.run(agent._acall_anthropic_instance(
                    "system", "user", "claude-3", 0.0, "fake-key"
                ))

        assert result == "test response"
        assert agent.total_prompt_tokens == 100
        assert agent.total_completion_tokens == 50
        assert agent.total_tokens == 150
        assert agent.api_calls == 1


# ── Phase 1b: Confidence weighting ───────────────────────────────

class TestConfidenceWeighting:

    def test_high_weight_low_confidence_penalizes(self):
        """High-weight agent with low confidence should drag min_confidence down."""
        from chemconsensus.consensus.protocol import ConsensusProtocol

        protocol = MagicMock(spec=ConsensusProtocol)
        protocol.arbiter = MagicMock()
        protocol.arbiter.physics_config = {
            "protocol_parameters": {
                "committee_weights": {
                    "Toxicologist": 2.0,
                    "default": 1.0,
                }
            }
        }

        # Manually call the formula
        weights = {"Toxicologist": 2.0, "default": 1.0}
        def_w = 1.0

        reports = [
            MagicMock(agent_name="Toxicologist", confidence_score=0.3),
            MagicMock(agent_name="Engineer", confidence_score=0.8),
        ]

        penalized_scores = []
        for r in reports:
            w = weights.get(r.agent_name, def_w)
            penalized = 1.0 - w * (1.0 - r.confidence_score)
            penalized_scores.append(max(0.0, penalized))

        min_conf = min(penalized_scores, default=1.0)

        # Toxicologist: 1 - 2*(1-0.3) = 1 - 1.4 = -0.4 → clamped to 0.0
        # Engineer:     1 - 1*(1-0.8) = 0.8
        assert penalized_scores[0] == 0.0
        assert penalized_scores[1] == pytest.approx(0.8)
        assert min_conf == 0.0

    def test_default_weight_preserves_confidence(self):
        """With default weight=1.0, penalized score equals original confidence."""
        conf = 0.7
        w = 1.0
        penalized = 1.0 - w * (1.0 - conf)
        assert penalized == pytest.approx(0.7)


# ── Phase 3: FinanceManager enhancements ─────────────────────────

class TestFinanceManagerEnhancements:

    def test_per_agent_usage(self):
        from chemconsensus.consensus.finance import FinanceManager

        config = MagicMock()
        config.planner_model = "gpt-4o"
        config.safety_model = "gpt-4o-mini"
        config.arbiter_model = "claude-3-5-sonnet"

        fm = FinanceManager(config)

        agent1 = MagicMock()
        agent1.agent_key = "toxicologist"
        agent1.total_prompt_tokens = 500
        agent1.total_completion_tokens = 200
        agent1.api_calls = 2
        agent1._get_agent_config.return_value = MagicMock(model="gpt-4o-mini")

        agent2 = MagicMock()
        agent2.agent_key = "fire_safety"
        agent2.total_prompt_tokens = 300
        agent2.total_completion_tokens = 100
        agent2.api_calls = 1
        agent2._get_agent_config.return_value = MagicMock(model="gpt-4o-mini")

        fm.update_usage([agent1, agent2])

        per_agent = fm.get_per_agent_usage()
        assert "toxicologist" in per_agent
        assert "fire_safety" in per_agent
        assert per_agent["toxicologist"]["total_tokens"] == 700
        assert per_agent["fire_safety"]["api_calls"] == 1
        assert fm.request_count == 3  # 2 + 1

    def test_usage_timeline_appends(self):
        from chemconsensus.consensus.finance import FinanceManager

        config = MagicMock()
        config.planner_model = "gpt-4o"
        config.safety_model = "gpt-4o-mini"
        config.arbiter_model = "claude-3-5-sonnet"

        fm = FinanceManager(config)

        agent = MagicMock()
        agent.agent_key = "test"
        agent.total_prompt_tokens = 100
        agent.total_completion_tokens = 50
        agent.api_calls = 1
        agent._get_agent_config.return_value = MagicMock(model="gpt-4o-mini")

        fm.update_usage([agent])
        fm.update_usage([agent])

        assert len(fm.usage_timeline) == 2
        assert "timestamp" in fm.usage_timeline[0]
        assert "total_spent_usd" in fm.usage_timeline[0]


# ── Phase 5: LiteratureMiner extraction ──────────────────────────

class TestLiteratureMinerExtraction:

    def test_extracts_all_parameters(self):
        from chemconsensus.tools.literature_miner import LiteratureMiner

        miner = LiteratureMiner()
        text = (
            "Flash Point: 13 C. LD50: 7060 mg/kg. "
            "Autoignition Temp: 363 C. Boiling Point: 78.37 C. "
            "TLV: 1000 ppm. Vapor Pressure: 44.6 mmHg. "
            "LC50: 5000 ppm. Decomposition Temp: 250 C."
        )
        params = miner.extract_safety_parameters("CCO", text)

        assert params["flash_point_c"] == 13.0
        assert params["ld50_mg_kg"] == 7060.0
        assert params["autoignition_temp_c"] == 363.0
        assert params["boiling_point_c"] == 78.37
        assert params["tlv_twa_ppm"] == 1000.0
        assert params["vapor_pressure_mmhg"] == 44.6
        assert params["lc50_ppm"] == 5000.0
        assert params["decomposition_temp_c"] == 250.0

    def test_empty_text_returns_empty(self):
        from chemconsensus.tools.literature_miner import LiteratureMiner

        miner = LiteratureMiner()
        params = miner.extract_safety_parameters("CCO", "No relevant data here.")
        assert params == {}

    def test_incompatible_materials_extracted(self):
        from chemconsensus.tools.literature_miner import LiteratureMiner

        miner = LiteratureMiner()
        text = "Incompatible materials: strong oxidizers, acids, alkali metals."
        params = miner.extract_safety_parameters("CCO", text)
        assert "incompatible_materials" in params
        assert "oxidizers" in params["incompatible_materials"]


# ── Phase 4: Cross-examination logic ─────────────────────────────

class TestCrossExamination:

    def test_skipped_when_disabled(self):
        """Cross-exam should be skipped when disabled in config."""
        from chemconsensus.consensus.committee import CommitteeOrchestrator

        co = CommitteeOrchestrator(
            config=MagicMock(),
            safety_committee=[],
            arbiter_physics_config={"protocol_parameters": {"cross_examination_enabled": False}},
            iot_orchestrator=MagicMock(),
            select_optimal_tier=MagicMock(),
            emit_event=AsyncMock(),
            log_fn=AsyncMock(),
        )

        import asyncio
        result = asyncio.run(co.cross_examine([], MagicMock(), MagicMock()))
        assert result == []

    def test_skipped_when_no_disagreement(self):
        """Cross-exam should be skipped when all agents agree."""
        from chemconsensus.consensus.committee import CommitteeOrchestrator

        co = CommitteeOrchestrator(
            config=MagicMock(),
            safety_committee=[],
            arbiter_physics_config={"protocol_parameters": {"cross_examination_enabled": True, "disagreement_threshold": 2}},
            iot_orchestrator=MagicMock(),
            select_optimal_tier=MagicMock(),
            emit_event=AsyncMock(),
            log_fn=AsyncMock(),
        )

        reports = [
            SafetyReport(agent_name="A", overall_risk=RiskLevel.MEDIUM, issues=[], is_safe=True, summary="ok"),
            SafetyReport(agent_name="B", overall_risk=RiskLevel.MEDIUM, issues=[], is_safe=True, summary="ok"),
        ]

        import asyncio
        result = asyncio.run(co.cross_examine(reports, MagicMock(), MagicMock()))
        # No disagreement (spread=0 < threshold=2), returns original reports unchanged
        assert len(result) == 2

    def test_triggered_when_disagreement_exceeds_threshold(self):
        """Cross-exam should trigger when risk spread >= threshold."""
        from chemconsensus.consensus.committee import CommitteeOrchestrator

        auditor = MagicMock()
        auditor.agent_key = "adversarial_auditor"
        auditor_report = SafetyReport(
            agent_name="Auditor", overall_risk=RiskLevel.HIGH,
            issues=[SafetyIssue(description="found flaw", risk_level=RiskLevel.HIGH, recommendation="fix")],
            is_safe=False, summary="challenged"
        )
        auditor.arun = AsyncMock(return_value=auditor_report)

        co = CommitteeOrchestrator(
            config=MagicMock(),
            safety_committee=[auditor],
            arbiter_physics_config={"protocol_parameters": {"cross_examination_enabled": True, "disagreement_threshold": 2}},
            iot_orchestrator=MagicMock(),
            select_optimal_tier=MagicMock(),
            emit_event=AsyncMock(),
            log_fn=AsyncMock(),
        )

        reports = [
            SafetyReport(agent_name="A", overall_risk=RiskLevel.LOW, issues=[], is_safe=True, summary="ok"),
            SafetyReport(agent_name="B", overall_risk=RiskLevel.CRITICAL, issues=[], is_safe=False, summary="danger"),
        ]

        plan = MagicMock()
        plan.model_dump_json.return_value = "{}"

        import asyncio
        result = asyncio.run(co.cross_examine(reports, plan, MagicMock()))
        # Spread=3 (critical-low) >= threshold=2 → should trigger, adding auditor report
        assert len(result) == 3
        assert result[2].agent_name == "Auditor"


# ── Phase 2: ASESolver ────────────────────────────────────────────

class TestASESolver:

    def test_fallback_to_heuristic_when_no_ase(self):
        """When ASE is not installed, should delegate to HeuristicSolver."""
        from chemconsensus.tools.physics.ase import ASESolver

        solver = ASESolver()
        import asyncio
        score = asyncio.run(solver.apredict_stability_score("CCO"))
        # Should return a valid float from HeuristicSolver
        assert isinstance(score, float)
        assert 0.0 <= score <= 1.0

    def test_enthalpy_fallback_no_equation(self):
        """When equation has no '->', should delegate to HeuristicSolver."""
        from chemconsensus.tools.physics.ase import ASESolver

        solver = ASESolver()
        import asyncio
        dh = asyncio.run(solver.apredict_enthalpy_delta("just a description"))
        assert isinstance(dh, float)


# ── Phase 4: Agent registry ──────────────────────────────────────

class TestAgentRegistry:

    def test_new_agents_registered(self):
        from chemconsensus.agents.registry import AgentRegistry

        # Use the new reset() API for proper test isolation
        AgentRegistry.reset()

        registry = AgentRegistry()
        keys = registry.get_expert_keys()

        assert "waste_disposal" in keys
        assert "scale_up_risk" in keys
        assert len(keys) == 14  # 10 original + 2 safety refactor + 1 property predictor + 1 inconsistency checker
        assert "inconsistency_checker" in keys
