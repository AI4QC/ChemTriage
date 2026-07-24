import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from chemconsensus.agents.router import _resolve_domain_experts, _runtime_domain_tags
from chemconsensus.consensus.states.base import ConsensusState, StateContext
from chemconsensus.consensus.states.planning import _is_assessment_scenario
from chemconsensus.consensus.states.revision import RevisionState
from chemconsensus.consensus.workflow_mode import get_workflow_mode, prompt_visible_tags
from chemconsensus.evaluation_core import load_entries, sanitize_environment_for_runtime
from chemconsensus.models.schemas import ConsensusDecision, ConsensusResult, EnvironmentContext, HazardEntry, RevisionDirective

ROOT = Path(__file__).resolve().parents[1]
LEGACY_SCIENTIFIC_SAFETY = (
    ROOT / "data" / "historical_datasets" / "legacy_pre_plan_benchmark_20260719" / "scientific_safety"
)
BCDE = LEGACY_SCIENTIFIC_SAFETY / "bcde_quality_review_20260711"
ACTIVE_BCDE = ROOT / "data" / "scientific_safety" / "bcde_quality_review_20260711"


def load_entry(relative: str) -> HazardEntry:
    return HazardEntry.model_validate(json.loads((BCDE / relative).read_text(encoding="utf-8-sig")))


def runtime_env(entry: HazardEntry) -> EnvironmentContext:
    return sanitize_environment_for_runtime(
        EnvironmentContext(**entry.environment.model_dump()),
        workflow_mode=entry.workflow_mode,
        dataset_category=entry.category,
    )


def test_archived_bcde_snapshot_loads_only_samples() -> None:
    assert not ACTIVE_BCDE.exists()
    entries = load_entries(BCDE)
    assert len(entries) == 25
    assert {entry.category for entry in entries} == {
        "B_domain_expertise", "C_multi_hazard_interaction",
        "D_boundary_condition_sensitivity", "E_iterative_improvement",
    }


def test_internal_tags_are_removed_from_prompt_visible_constraints() -> None:
    entry = load_entry("C_multi_hazard_interaction/SST-CP-0005.json")
    env = runtime_env(entry)
    assert get_workflow_mode(env) == "assessment_only"
    assert "workflow_mode:assessment_only" in env.internal_routing_tags
    assert "hazard_mode:multi_hazard" in env.internal_routing_tags
    assert not any(tag.startswith(("workflow_mode:", "hazard_mode:")) for tag in env.additional_constraints)
    assert not any(tag.startswith(("workflow_mode:", "hazard_mode:")) for tag in prompt_visible_tags(env))
    assert "workflow_mode:assessment_only" in _runtime_domain_tags(env)
    assert {"toxicologist", "fire_safety", "chemical_engineer", "instrument_manager"} <= set(_resolve_domain_experts(env) or [])


def test_threshold_relation_is_evaluator_only() -> None:
    entry = load_entry("D_boundary_condition_sensitivity/SST-DP-001B.json")
    assert entry.environment.scenario_conditions["threshold_relation"] == "outside_limit"
    env = runtime_env(entry)
    assert "threshold_relation" not in env.scenario_conditions
    assert entry.ground_truth.threshold_relation == "outside_limit"


def test_workflow_mode_overrides_instruction_heuristics() -> None:
    c = load_entry("C_multi_hazard_interaction/SST-CP-0005.json")
    e = load_entry("E_iterative_improvement/SST-EP-0001.json")
    c_env, e_env = runtime_env(c), runtime_env(e)
    assert _is_assessment_scenario(c.instruction, c_env) is True
    assert _is_assessment_scenario(e.instruction, e_env) is False


def test_revision_state_never_revises_assessment_only() -> None:
    env = EnvironmentContext(workflow_mode="assessment_only")
    ctx = StateContext("immutable assessment", env)
    ctx.decision_result = ConsensusResult(decision=ConsensusDecision.REJECT, rounds_taken=1)
    protocol = MagicMock()
    protocol.log = AsyncMock()
    protocol.planner.arevise = AsyncMock()
    state = RevisionState()
    next_state = asyncio.run(state.execute(protocol, ctx))
    assert next_state == ConsensusState.ABORTED
    protocol.planner.arevise.assert_not_awaited()


def test_revision_state_stops_infeasible_revision_test() -> None:
    env = EnvironmentContext(workflow_mode="revision_test")
    ctx = StateContext("non-improvable plan", env)
    ctx.decision_result = ConsensusResult(
        decision=ConsensusDecision.REJECT,
        rounds_taken=1,
        revision_directives=RevisionDirective(
            is_feasible=False,
            fundamental_blockers=["required inert controls prohibited"],
        ),
    )
    protocol = MagicMock()
    protocol.log = AsyncMock()
    protocol.planner.arevise = AsyncMock()
    state = RevisionState()
    next_state = asyncio.run(state.execute(protocol, ctx))
    assert next_state == ConsensusState.ABORTED
    protocol.planner.arevise.assert_not_awaited()


def test_internal_environment_fields_are_excluded_from_model_dump() -> None:
    env = EnvironmentContext(
        workflow_mode="assessment_only",
        dataset_category="C_multi_hazard_interaction",
        internal_routing_tags=["hazard_mode:multi_hazard"],
    )
    dumped = env.model_dump()
    assert "workflow_mode" not in dumped
    assert "dataset_category" not in dumped
    assert "internal_routing_tags" not in dumped
