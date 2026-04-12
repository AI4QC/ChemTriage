"""Standardized experiment mode definitions for baseline and ablation studies."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from chemconsensus.agents.registry import AgentRegistry
from chemconsensus.config import Config


@dataclass(frozen=True)
class ExperimentModeSpec:
    """Named system variant used by runners and CLI."""

    key: str
    label: str
    category: str
    description: str
    config_overrides: dict[str, Any] = field(default_factory=dict)


def _all_expert_keys() -> list[str]:
    return AgentRegistry().get_expert_keys()


STANDARD_MODE_SPECS: dict[str, ExperimentModeSpec] = {
    "full_system": ExperimentModeSpec(
        key="full_system",
        label="Full System",
        category="baseline",
        description="Complete ChemConsensus protocol with router, committee, arbiter, revision loop, and physics/rule checks.",
    ),
    "single_agent": ExperimentModeSpec(
        key="single_agent",
        label="B1 Single-Agent",
        category="baseline",
        description="Direct judgment from a single model with no multi-agent review.",
        config_overrides={"single_agent_key": "baseline_single_agent"},
    ),
    "self_consistency": ExperimentModeSpec(
        key="self_consistency",
        label="B2 Self-Consistency",
        category="baseline",
        description="Five independent single-agent runs aggregated by majority vote.",
        config_overrides={"single_agent_key": "baseline_single_agent", "self_consistency_runs": 5},
    ),
    "rule_only": ExperimentModeSpec(
        key="rule_only",
        label="B3 Rule-Only",
        category="baseline",
        description="Planner plus deterministic rule, physics, and governance filter with no LLM committee.",
        config_overrides={"disable_committee": True, "disable_router": True, "disable_arbiter": True, "disable_revision": True},
    ),
    "no_deliberation": ExperimentModeSpec(
        key="no_deliberation",
        label="B4 No-Deliberation",
        category="baseline",
        description="Parallel committee review without revision loop or deliberative refinement.",
        config_overrides={"disable_revision": True, "disable_deliberation": True, "max_consensus_rounds": 1},
    ),
    "no_committee": ExperimentModeSpec(
        key="no_committee",
        label="A1 Safety Committee Removed",
        category="ablation",
        description="Disable critic agents and send planning output directly to arbitration.",
        config_overrides={"disable_committee": True, "disable_router": True, "override_active_experts": []},
    ),
    "no_arbiter": ExperimentModeSpec(
        key="no_arbiter",
        label="A2 No Arbiter",
        category="ablation",
        description="Replace arbiter with simple majority vote of critic reports.",
        config_overrides={"disable_arbiter": True},
    ),
    "no_router": ExperimentModeSpec(
        key="no_router",
        label="A3 No Router",
        category="ablation",
        description="Bypass routing and force every scenario through the full committee.",
        config_overrides={"disable_router": True, "override_active_experts": _all_expert_keys()},
    ),
    "no_physics_rules": ExperimentModeSpec(
        key="no_physics_rules",
        label="A4 No Physics/Rules",
        category="ablation",
        description="Disable physics pipeline and governance-style deterministic rule checks.",
        config_overrides={"disable_physics_rules": True},
    ),
    "fixed_two_rounds": ExperimentModeSpec(
        key="fixed_two_rounds",
        label="A5 Fixed Two-Round FSM",
        category="ablation",
        description="Cap the consensus process at two rounds to approximate a fixed-length loop.",
        config_overrides={"fixed_consensus_rounds": 2, "max_consensus_rounds": 2},
    ),
    "no_optimizations": ExperimentModeSpec(
        key="no_optimizations",
        label="A6 No Optimizations",
        category="ablation",
        description="Disable operational acceleration features such as compaction, tool hooks, and auxiliary optimizations.",
        config_overrides={
            "disable_optimizations": True,
            "auto_compact_enabled": False,
            "micro_compact_enabled": False,
            "prompt_cache_enabled": False,
            "tool_hooks_enabled": False,
            "concurrency_partition_enabled": False,
            "agent_summariser_enabled": False,
            "magic_docs_enabled": False,
            "forked_agent_enabled": False,
            "post_compact_cleanup_enabled": False,
        },
    ),
    "persona_homogeneity": ExperimentModeSpec(
        key="persona_homogeneity",
        label="A8 Persona Homogeneity",
        category="ablation",
        description="Use five identical committee members instead of specialized roles.",
        config_overrides={
            "persona_homogeneity": True,
            "homogeneous_committee_agent_key": "toxicologist",
            "disable_router": True,
        },
    ),
    "no_revision": ExperimentModeSpec(
        key="no_revision",
        label="A9 No Revision",
        category="ablation",
        description="Disable the revision request mechanism so the committee votes once.",
        config_overrides={"disable_revision": True},
    ),
}


ABLATION_MODE_KEYS = [
    "full_system",
    "single_agent",
    "self_consistency",
    "rule_only",
    "no_deliberation",
    "no_committee",
    "no_arbiter",
    "no_router",
    "no_physics_rules",
    "fixed_two_rounds",
    "no_optimizations",
    "persona_homogeneity",
    "no_revision",
]


def build_config_for_mode(base_config: Config, mode: str, **overrides: Any) -> Config:
    """Create a per-mode config with standardized override semantics."""
    if mode not in STANDARD_MODE_SPECS:
        raise KeyError(f"Unknown experiment mode: {mode}")

    config = copy.copy(base_config)
    config.experiment_mode = mode

    # Normalize experiment flags before applying the mode.
    config.disable_committee = False
    config.disable_arbiter = False
    config.disable_router = False
    config.disable_revision = False
    config.disable_physics_rules = False
    config.disable_deliberation = False
    config.disable_optimizations = False
    config.disable_external_search = getattr(base_config, "disable_external_search", False)
    config.fixed_consensus_rounds = None
    config.single_agent_key = None
    config.persona_homogeneity = False
    config.homogeneous_committee_agent_key = None
    config.override_active_experts = None
    config.self_consistency_runs = 5

    mode_overrides = dict(STANDARD_MODE_SPECS[mode].config_overrides)
    mode_overrides.update(overrides)
    for key, value in mode_overrides.items():
        setattr(config, key, value)
    return config


def list_mode_specs() -> list[ExperimentModeSpec]:
    """Return all registered mode specs in display order."""
    return [STANDARD_MODE_SPECS[key] for key in ABLATION_MODE_KEYS]
