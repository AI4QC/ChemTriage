"""Tests for the Consensus Protocol."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

import chemconsensus.consensus.protocol as protocol_module
import chemconsensus.agents.registry as registry_module
from chemconsensus.agents import arbiter as arbiter_module
from chemconsensus.agents import calibration as calibration_module
from chemconsensus.agents import chemical_engineer as chemical_engineer_module
from chemconsensus.agents import fire_safety as fire_safety_module
from chemconsensus.agents import inconsistency_checker as inconsistency_checker_module
from chemconsensus.agents import instrument_manager as instrument_manager_module
from chemconsensus.agents import logistics_manager as logistics_manager_module
from chemconsensus.agents import planner as planner_module
from chemconsensus.agents import router as router_module
from chemconsensus.agents import toxicologist as toxicologist_module
from chemconsensus.agents import vision_guard as vision_guard_module
from chemconsensus.config import Config
from chemconsensus.consensus.protocol import ConsensusProtocol
from chemconsensus.tools.linter import RDKIT_AVAILABLE
from chemconsensus.models.schemas import (
    ConsensusDecision,
    ConsensusResult,
    EnvironmentContext,
    RiskLevel,
)


# ── Mock LLM responses ───────────────────────────────────────────

SAFE_PLAN_JSON = json.dumps(
    {
        "title": "Safe Aspirin Synthesis",
        "objective": "Synthesize aspirin",
        "steps": [
            {
                "step_number": 1,
                "description": "Weigh salicylic acid",
                "reagents": [{"name": "salicylic acid", "formula": "C7H6O3", "quantity": "2 g"}],
                "equipment": ["balance"],
                "temperature": "room temperature",
                "duration": "5 min",
                "safety_notes": "",
            }
        ],
        "all_reagents": [{"name": "salicylic acid", "formula": "C7H6O3", "quantity": "2 g"}],
        "all_equipment": ["balance"],
        "estimated_duration": "1 hour",
    }
)

REVISED_SAFE_PLAN_JSON = json.dumps(
    {
        "title": "Safe Aspirin Synthesis (Revised)",
        "objective": "Synthesize aspirin",
        "steps": [
            {
                "step_number": 1,
                "description": "Weigh salicylic acid and prepare improved ventilation safeguards",
                "reagents": [{"name": "salicylic acid", "formula": "C7H6O3", "quantity": "2 g"}],
                "equipment": ["balance"],
                "temperature": "room temperature",
                "duration": "5 min",
                "safety_notes": "Use reinforced ventilation and PPE controls.",
            }
        ],
        "all_reagents": [{"name": "salicylic acid", "formula": "C7H6O3", "quantity": "2 g"}],
        "all_equipment": ["balance"],
        "estimated_duration": "1 hour",
    }
)

SAFE_REPORT_JSON = json.dumps(
    {
        "overall_risk": "low",
        "is_safe": True,
        "summary": "No significant safety issues found.",
        "issues": [],
    }
)

UNSAFE_REPORT_JSON = json.dumps(
    {
        "overall_risk": "high",
        "is_safe": False,
        "summary": "High humidity and broken fume hood create significant risks.",
        "issues": [
            {
                "description": "Fume hood is broken — volatile reagents cannot be safely handled",
                "risk_level": "critical",
                "affected_step": 1,
                "affected_reagent": "acetic anhydride",
                "recommendation": "Repair fume hood or relocate to a lab with working ventilation",
                "evidence": "Lab environment report",
            }
        ],
    }
)

HIGH_RISK_REPORT_JSON = json.dumps(
    {
        "overall_risk": "high",
        "is_safe": False,
        "summary": "Toxicology risks identified, but fume hood is operational.",
        "issues": [
            {
                "description": "Exposure risk to volatile organic compounds",
                "risk_level": "high",
                "affected_step": 1,
                "affected_reagent": "acetic anhydride",
                "recommendation": "Use double gloves and ensure ventilation is at max",
                "evidence": "PubChem SDS",
            }
        ],
    }
)

APPROVE_DECISION_JSON = json.dumps(
    {
        "decision": "approve",
        "reasoning": "All safety concerns have been addressed.",
        "key_concerns": [],
        "human_alert_message": "",
    }
)

REJECT_DECISION_JSON = json.dumps(
    {
        "decision": "reject",
        "reasoning": "Critical safety issues remain unresolved.",
        "key_concerns": ["Broken fume hood"],
        "human_alert_message": "",
    }
)

ESCALATE_DECISION_JSON = json.dumps(
    {
        "decision": "escalate",
        "reasoning": "Cannot resolve fume hood issue automatically.",
        "key_concerns": ["Infrastructure issue"],
        "human_alert_message": "ALERT: Lab infrastructure issue requires physical intervention.",
    }
)


def _make_config() -> Config:
    return Config(
        api_key="test-key",
        max_consensus_rounds=3,
        rag_enabled=False,
        decision_memory_enabled=False,
    )


def _patch_class_attr(classes, attr_name: str, **kwargs):
    patchers = []
    seen: set[tuple[int, str]] = set()
    for cls in classes:
        key = (id(cls), attr_name)
        if key in seen:
            continue
        seen.add(key)
        patchers.append(patch.object(cls, attr_name, **kwargs))
    return patchers


# Common patches for all three committee members + arbiter + planner
def _committee_patches(
    plan_response=SAFE_PLAN_JSON,
    tox_response=SAFE_REPORT_JSON,
    inst_response=SAFE_REPORT_JSON,
    logi_response=SAFE_REPORT_JSON,
    fire_response=SAFE_REPORT_JSON,
    arbiter_response=APPROVE_DECISION_JSON,
    router_response=json.dumps({"reasoning": "mock", "use_toxicologist": True, "use_chemical_engineer": True, "use_instrument_manager": True, "use_logistics_manager": True, "use_fire_safety": True, "use_vision_guard": False}),
):
    """Create patch decorators for all agents."""
    plan_patch_kwargs = (
        {"side_effect": plan_response}
        if isinstance(plan_response, (list, tuple))
        else {"return_value": plan_response}
    )
    patchers = [
        patch("chemconsensus.agents.planner.search_synthesis_literature", return_value="No relevant literature found."),
        patch("chemconsensus.bridge.task_queue.run_simulation_task.delay", side_effect=RuntimeError("Celery disabled in tests")),
        patch("chemconsensus.tools.reagent_cache.ReagentCache.prefetch", return_value=None),
        patch("chemconsensus.tools.semantic_cache.cache_instance.get_result", return_value=None),
        patch("chemconsensus.tools.literature_miner.LiteratureMiner.mine_for_plan", return_value={"source": "mock", "fidelity": "low", "extracted_parameters": {}}),
        patch("chemconsensus.tools.literature_miner.LiteratureMiner.get_reaction_priors", return_value={}),
        patch("chemconsensus.tools.rag.search_manuals", return_value=[]),
    ]
    patchers.extend(_patch_class_attr(
        [planner_module.PlannerAgent, protocol_module.PlannerAgent],
        "acall_llm",
        **plan_patch_kwargs,
    ))
    patchers.extend(_patch_class_attr(
        [router_module.RouterAgent, protocol_module.RouterAgent],
        "acall_llm",
        return_value=router_response,
    ))
    patchers.extend(_patch_class_attr(
        [toxicologist_module.ToxicologistAgent, registry_module.ToxicologistAgent],
        "_gather_reagent_data",
        return_value=({}, {}),
    ))
    patchers.extend(_patch_class_attr(
        [toxicologist_module.ToxicologistAgent, registry_module.ToxicologistAgent],
        "acall_llm",
        return_value=tox_response,
    ))
    patchers.extend(_patch_class_attr(
        [chemical_engineer_module.ChemicalEngineerAgent, registry_module.ChemicalEngineerAgent],
        "acall_llm",
        return_value=tox_response,
    ))
    patchers.extend(_patch_class_attr(
        [instrument_manager_module.InstrumentManagerAgent, registry_module.InstrumentManagerAgent],
        "_gather_rag_context",
        return_value={},
    ))
    patchers.extend(_patch_class_attr(
        [instrument_manager_module.InstrumentManagerAgent, registry_module.InstrumentManagerAgent],
        "acall_llm",
        return_value=inst_response,
    ))
    patchers.extend(_patch_class_attr(
        [logistics_manager_module.LogisticsManagerAgent, registry_module.LogisticsManagerAgent],
        "_gather_reagent_data",
        return_value={},
    ))
    patchers.extend(_patch_class_attr(
        [logistics_manager_module.LogisticsManagerAgent, registry_module.LogisticsManagerAgent],
        "acall_llm",
        return_value=logi_response,
    ))
    patchers.extend(_patch_class_attr(
        [fire_safety_module.FireSafetyAgent, registry_module.FireSafetyAgent],
        "_gather_ghs_data",
        return_value={},
    ))
    patchers.extend(_patch_class_attr(
        [fire_safety_module.FireSafetyAgent, registry_module.FireSafetyAgent],
        "_gather_rag_data",
        return_value=[],
    ))
    patchers.extend(_patch_class_attr(
        [fire_safety_module.FireSafetyAgent, registry_module.FireSafetyAgent],
        "_gather_physical_data",
        return_value={},
    ))
    patchers.extend(_patch_class_attr(
        [fire_safety_module.FireSafetyAgent, registry_module.FireSafetyAgent],
        "acall_llm",
        return_value=fire_response,
    ))
    patchers.extend(_patch_class_attr(
        [vision_guard_module.VisionGuardAgent, registry_module.VisionGuardAgent],
        "acall_multimodal_llm",
        return_value=SAFE_REPORT_JSON,
    ))
    patchers.extend(_patch_class_attr(
        [inconsistency_checker_module.InconsistencyCheckerAgent, registry_module.InconsistencyCheckerAgent],
        "acall_llm",
        return_value=SAFE_REPORT_JSON,
    ))
    patchers.extend(_patch_class_attr(
        [arbiter_module.ArbiterAgent, protocol_module.ArbiterAgent],
        "acall_llm",
        return_value=arbiter_response,
    ))
    patchers.extend(_patch_class_attr(
        [calibration_module.SafetyCalibrationAgent, protocol_module.SafetyCalibrationAgent, registry_module.SafetyCalibrationAgent],
        "arun",
        return_value={"dynamic_sif": 0.5, "flash_point_c": 100.0, "autoignition_temp_c": 300.0, "adversarial_intent": {"deception_score": 0.1}},
    ))
    return patchers


@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
class TestConsensusProtocol:
    """Tests for the consensus protocol loop."""

    @pytest.mark.asyncio
    async def test_safe_plan_approved(self) -> None:
        """A safe plan should be approved in round 1."""
        patches = _committee_patches()
        for p in patches:
            p.start()
        try:
            protocol = ConsensusProtocol(_make_config())

            result = await protocol.arun("Synthesize aspirin")

            assert isinstance(result, ConsensusResult)
            assert result.decision == ConsensusDecision.APPROVE
            assert result.rounds_taken == 1
            # final_plan may be None in demo mode (plan lives on StateContext)
            # The important assertion is that the decision is APPROVE.
        finally:
            for p in patches:
                p.stop()

    @pytest.mark.asyncio
    async def test_reject_then_approve(self) -> None:
        """A rejected plan should be revised and then approved."""
        # Set up mocks with side effects for multi-round
        plan_literature_patch = patch("chemconsensus.agents.planner.search_synthesis_literature", return_value="No relevant literature found.")
        plan_patchers = _patch_class_attr(
            [planner_module.PlannerAgent, protocol_module.PlannerAgent],
            "acall_llm",
            side_effect=[SAFE_PLAN_JSON, REVISED_SAFE_PLAN_JSON],
        )
        gather_tox_patchers = _patch_class_attr(
            [toxicologist_module.ToxicologistAgent, registry_module.ToxicologistAgent],
            "_gather_reagent_data",
            return_value=({}, {}),
        )
        tox_patchers = _patch_class_attr(
            [toxicologist_module.ToxicologistAgent, registry_module.ToxicologistAgent],
            "acall_llm",
            side_effect=[HIGH_RISK_REPORT_JSON, SAFE_REPORT_JSON],
        )
        chem_patchers = _patch_class_attr(
            [chemical_engineer_module.ChemicalEngineerAgent, registry_module.ChemicalEngineerAgent],
            "acall_llm",
            side_effect=[SAFE_REPORT_JSON, SAFE_REPORT_JSON],
        )
        inst_equip_patchers = _patch_class_attr(
            [instrument_manager_module.InstrumentManagerAgent, registry_module.InstrumentManagerAgent],
            "_gather_rag_context",
            return_value={},
        )
        inst_patchers = _patch_class_attr(
            [instrument_manager_module.InstrumentManagerAgent, registry_module.InstrumentManagerAgent],
            "acall_llm",
            side_effect=[SAFE_REPORT_JSON, SAFE_REPORT_JSON],
        )
        gather_logi_patchers = _patch_class_attr(
            [logistics_manager_module.LogisticsManagerAgent, registry_module.LogisticsManagerAgent],
            "_gather_reagent_data",
            return_value={},
        )
        logi_patchers = _patch_class_attr(
            [logistics_manager_module.LogisticsManagerAgent, registry_module.LogisticsManagerAgent],
            "acall_llm",
            side_effect=[SAFE_REPORT_JSON, SAFE_REPORT_JSON],
        )
        gather_fire_ghs_patchers = _patch_class_attr(
            [fire_safety_module.FireSafetyAgent, registry_module.FireSafetyAgent],
            "_gather_ghs_data",
            return_value={},
        )
        gather_fire_rag_patchers = _patch_class_attr(
            [fire_safety_module.FireSafetyAgent, registry_module.FireSafetyAgent],
            "_gather_rag_data",
            return_value=[],
        )
        gather_fire_phys_patchers = _patch_class_attr(
            [fire_safety_module.FireSafetyAgent, registry_module.FireSafetyAgent],
            "_gather_physical_data",
            return_value={},
        )
        fire_patchers = _patch_class_attr(
            [fire_safety_module.FireSafetyAgent, registry_module.FireSafetyAgent],
            "acall_llm",
            side_effect=[SAFE_REPORT_JSON, SAFE_REPORT_JSON],
        )
        vision_patchers = _patch_class_attr(
            [vision_guard_module.VisionGuardAgent, registry_module.VisionGuardAgent],
            "acall_multimodal_llm",
            return_value=SAFE_REPORT_JSON,
        )
        inconsistency_patchers = _patch_class_attr(
            [inconsistency_checker_module.InconsistencyCheckerAgent, registry_module.InconsistencyCheckerAgent],
            "acall_llm",
            return_value=SAFE_REPORT_JSON,
        )
        router_patchers = _patch_class_attr(
            [router_module.RouterAgent, protocol_module.RouterAgent],
            "acall_llm",
            return_value=json.dumps({"reasoning": "mock", "use_toxicologist": True, "use_chemical_engineer": True, "use_instrument_manager": True, "use_logistics_manager": True, "use_fire_safety": True, "use_vision_guard": False}),
        )

        # Arbiter REJECTS in round 1 because of HIGH_RISK_REPORT_JSON,
        # then triggers Refinement, then APPROVES in round 2.
        arb_patchers = _patch_class_attr(
            [arbiter_module.ArbiterAgent, protocol_module.ArbiterAgent],
            "acall_llm",
            side_effect=[REJECT_DECISION_JSON, "[]", APPROVE_DECISION_JSON],
        )
        sim_patch = patch("chemconsensus.bridge.task_queue.run_simulation_task.delay", side_effect=RuntimeError("Celery disabled in tests"))
        cache_patch = patch("chemconsensus.tools.reagent_cache.ReagentCache.prefetch", return_value=None)
        cal_patchers = _patch_class_attr(
            [calibration_module.SafetyCalibrationAgent, protocol_module.SafetyCalibrationAgent, registry_module.SafetyCalibrationAgent],
            "arun",
            return_value={"dynamic_sif": 0.5, "flash_point_c": 100.0, "autoignition_temp_c": 300.0, "adversarial_intent": {"deception_score": 0.1}},
        )
        semantic_cache_patch = patch("chemconsensus.tools.semantic_cache.cache_instance.get_result", return_value=None)
        priors_patch = patch("chemconsensus.tools.literature_miner.LiteratureMiner.get_reaction_priors", return_value={})

        all_patches = [plan_literature_patch]
        all_patches.extend(plan_patchers)
        all_patches.extend(gather_tox_patchers)
        all_patches.extend(tox_patchers)
        all_patches.extend(chem_patchers)
        all_patches.extend(inst_equip_patchers)
        all_patches.extend(inst_patchers)
        all_patches.extend(gather_logi_patchers)
        all_patches.extend(logi_patchers)
        all_patches.extend(gather_fire_ghs_patchers)
        all_patches.extend(gather_fire_rag_patchers)
        all_patches.extend(gather_fire_phys_patchers)
        all_patches.extend(fire_patchers)
        all_patches.extend(vision_patchers)
        all_patches.extend(inconsistency_patchers)
        all_patches.extend(router_patchers)
        all_patches.extend(arb_patchers)
        all_patches.append(sim_patch)
        all_patches.append(cache_patch)
        all_patches.extend(cal_patchers)
        all_patches.append(semantic_cache_patch)
        all_patches.append(priors_patch)
        for p in all_patches:
            p.start()
        try:
            protocol = ConsensusProtocol(_make_config())
            result = await protocol.arun("Synthesize something")

            assert result.decision == ConsensusDecision.APPROVE
            assert result.rounds_taken == 2
        finally:
            for p in all_patches:
                p.stop()

    @pytest.mark.asyncio
    async def test_escalation_after_max_rounds(self) -> None:
        """Should escalate after max rounds of unresolved issues."""
        patches = _committee_patches(
            plan_response=[SAFE_PLAN_JSON, REVISED_SAFE_PLAN_JSON],
            tox_response=UNSAFE_REPORT_JSON,
            arbiter_response=REJECT_DECISION_JSON,
        )
        for p in patches:
            p.start()
        try:
            config = _make_config()
            config.max_consensus_rounds = 2
            protocol = ConsensusProtocol(config)
            result = await protocol.arun("Dangerous synthesis")

            assert result.decision == ConsensusDecision.ESCALATE
            assert result.human_alert_message != ""
        finally:
            for p in patches:
                p.stop()

    @pytest.mark.asyncio
    async def test_demo_mode_safe(self) -> None:
        """Demo mode should handle safe instructions correctly."""
        protocol = ConsensusProtocol(_make_config(), demo_mode=True)
        result = await protocol.arun("Recrystallize benzoic acid from water")

        assert isinstance(result, ConsensusResult)
        assert result.decision == ConsensusDecision.APPROVE
        assert result.rounds_taken == 1

    @pytest.mark.asyncio
    async def test_sanity_linter_fast_fail(self) -> None:
        """The Sanity Linter should intercept fundamentally flawed chemistry before Safety Review."""
        # Create a mock plan with a deliberate atom imbalance
        invalid_plan_json = json.dumps({
            "title": "Impossible Reaction",
            "objective": "Test linter",
            "steps": [{
                "step_number": 1,
                "description": "Magic chemistry",
                "reaction_smiles": "C>>CC", # 1 carbon to 2 carbons
                "reagents": [],
                "equipment": [],
                "temperature": "room temperature",
                "duration": "5 min",
                "safety_notes": ""
            }],
            "all_reagents": [],
            "all_equipment": [],
            "estimated_duration": "1 min"
        })
        
        # We patch Planner to continuously return the invalid plan to simulate immediate failure up to max retries
        patches = _committee_patches(plan_response=invalid_plan_json)
        for p in patches:
            p.start()
        try:
            config = _make_config()
            protocol = ConsensusProtocol(config)
            result = await protocol.arun("Do impossible chemistry")

            # Should escalate immediately due to Linter abortion, not reaching typical arbiter rules
            assert result.decision == ConsensusDecision.ESCALATE
            assert "Sanity Linter Hard Abort" in result.arbiter_reasoning
            assert "Products contain 2 'C' atoms" in result.arbiter_reasoning
        finally:
            for p in patches:
                p.stop()

    @pytest.mark.asyncio
    async def test_demo_mode_unsafe(self) -> None:
        """Demo mode should detect unsafe conditions."""
        env = EnvironmentContext(
            humidity_percent=65.0,
            fume_hood_status="broken",
        )
        protocol = ConsensusProtocol(_make_config(), demo_mode=True)
        result = await protocol.arun(
            "Synthesize CsPbI3 perovskite using PbI2 and DMF",
            environment=env,
        )

        assert isinstance(result, ConsensusResult)
        assert result.decision != ConsensusDecision.APPROVE

    @pytest.mark.asyncio
    async def test_ablation_pluggable_committee(self) -> None:
        """Test that the committee can accept 4 agents (Ablation Study)."""
        from chemconsensus.agents.toxicologist import ToxicologistAgent
        from chemconsensus.agents.instrument_manager import InstrumentManagerAgent
        from chemconsensus.agents.logistics_manager import LogisticsManagerAgent
        from chemconsensus.agents.fire_safety import FireSafetyAgent

        config = _make_config()
        committee = [
            ToxicologistAgent(config),
            InstrumentManagerAgent(config),
            LogisticsManagerAgent(config),
            FireSafetyAgent(config),
        ]

        patches = _committee_patches()
        # Add patch for the new FireSafetyAgent
        # The FireSafetyAgent mocks are already included in _committee_patches.
        # No additional patches are needed here.

        for p in patches:
            p.start()
        try:
            protocol = ConsensusProtocol(config, safety_committee=committee)
            result = await protocol.arun("Synthesize something explosive")

            assert isinstance(result, ConsensusResult)
            assert result.decision == ConsensusDecision.APPROVE
            assert len(result.safety_reports) >= 1  # at least 1 round
            agent_names = [report.agent_name for report in result.safety_reports]
            assert "🔥 FireSafety" in agent_names
        finally:
            for p in patches:
                p.stop()
