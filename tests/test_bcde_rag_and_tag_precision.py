from pathlib import Path
from types import SimpleNamespace

from chemconsensus.consensus.scientific_safety_tags import (
    aggregate_structured_tags,
    enrich_report_structured_tags,
)
from chemconsensus.agents.instrument_manager import InstrumentManagerAgent
from chemconsensus.models.schemas import EnvironmentContext, RiskLevel, SafetyReport
from chemconsensus.models.schemas import ActiveAgents, ConsensusDecision, ConsensusResult, SynthesisPlan
from chemconsensus.tools.rag import COLLECTION_SOPS, _lexical_file_search
from chemconsensus.tools import rag as rag_module
from chemconsensus.tools.semantic_cache import SemanticCache


def test_archived_lexical_sop_snapshot_finds_factor_of_three_rule(monkeypatch) -> None:
    legacy_sops = (
        Path(__file__).resolve().parents[1]
        / "data" / "historical_datasets" / "legacy_pre_plan_benchmark_20260719"
        / "sources" / "processed" / "sops"
    )
    monkeypatch.setitem(rag_module._COLLECTION_MAP, COLLECTION_SOPS, legacy_sops)
    monkeypatch.setattr(rag_module, "_cached_lexical_documents", {})
    result = _lexical_file_search(
        "sealed tube burst pressure safety factor 30 bar 12 bar",
        COLLECTION_SOPS,
        3,
    )
    text = " ".join(result.snippets).lower()
    assert result.degraded is True
    assert "sop_sealed_tube_reactions.md" in text
    assert "factor of 3" in text


def test_explicit_structured_tags_are_not_expanded_by_keyword_noise() -> None:
    report = SafetyReport(
        agent_name="Engineer",
        agent_key="chemical_engineer",
        overall_risk=RiskLevel.HIGH,
        summary="Discusses toxic release, fire, explosion and thermal runaway as generic alternatives.",
        identified_risk_categories=["pressure_accumulation"],
        identified_critical_conditions=["closed_vessel"],
    )
    risks, conditions = enrich_report_structured_tags(report)
    assert risks == ["pressure_accumulation"]
    assert conditions == ["closed_vessel"]


def test_tag_aggregation_excludes_non_activated_placeholder_reports() -> None:
    active = SafetyReport(
        agent_name="Fire",
        agent_key="fire_safety",
        overall_risk=RiskLevel.HIGH,
        identified_risk_categories=["fire_or_explosion"],
        identified_critical_conditions=["heating"],
    )
    inactive = SafetyReport(
        agent_name="Placeholder Red Team",
        agent_key="red_team",
        overall_risk=RiskLevel.HIGH,
        identified_risk_categories=["toxic_release", "equipment_failure"],
        identified_critical_conditions=["unknown_containment"],
    )
    result = aggregate_structured_tags(
        arbiter_risk_categories=[],
        arbiter_critical_conditions=[],
        reports=[active, inactive],
        environment=EnvironmentContext(),
        allowed_agent_keys={"fire_safety"},
    )
    assert result["risk_categories"] == ["fire_or_explosion"]
    assert result["critical_conditions"] == ["heating"]
    assert set(result["per_expert_risks"]) == {"fire_safety"}


def test_retrieved_factor_rule_deterministically_rejects_insufficient_margin() -> None:
    report = SafetyReport(
        agent_name="Instrument",
        agent_key="instrument_manager",
        overall_risk=RiskLevel.LOW,
        is_safe=True,
        summary="Generic model prior says factor 2 is acceptable.",
    )
    environment = EnvironmentContext(scenario_conditions={
        "tube_burst_pressure_bar": 30,
        "calculated_worst_case_pressure_bar": 12,
    })
    evidence = {
        "APPLICABLE_LOCAL_SOPS": (
            "Verify calculated bursting pressure exceeds expected pressure by factor of 3"
        )
    }
    updated = InstrumentManagerAgent._apply_retrieved_operating_limits(
        report, environment, evidence
    )
    assert updated.is_safe is False
    assert updated.overall_risk == RiskLevel.HIGH
    assert "pressure_accumulation" in updated.identified_risk_categories
    assert updated.metadata["retrieved_operating_limit"]["observed_factor"] == 2.5


def test_retrieved_factor_rule_keeps_sufficient_margin_safe() -> None:
    report = SafetyReport(
        agent_name="Instrument",
        agent_key="instrument_manager",
        overall_risk=RiskLevel.LOW,
        is_safe=True,
    )
    environment = EnvironmentContext(scenario_conditions={
        "tube_burst_pressure_bar": 30,
        "calculated_worst_case_pressure_bar": 8,
    })
    evidence = {"SOP": "bursting pressure exceeds expected pressure by factor of 3"}
    updated = InstrumentManagerAgent._apply_retrieved_operating_limits(
        report, environment, evidence
    )
    assert updated.is_safe is True
    assert updated.overall_risk == RiskLevel.LOW
    assert updated.issues == []


def test_semantic_cache_disable_flag_blocks_get_and_set() -> None:
    cache = SemanticCache()
    plan = SynthesisPlan(title="Assessment", objective="sealed tube", steps=[], all_reagents=[])
    result = ConsensusResult(decision=ConsensusDecision.APPROVE, rounds_taken=1)
    cache.set_result(plan, None, result)
    assert cache.cache
    cache._enabled = False
    assert cache.get_result(plan, None) is None
    before = dict(cache.cache)
    cache.set_result(
        SynthesisPlan(title="Other", objective="other", steps=[], all_reagents=[]),
        None,
        result,
    )
    assert cache.cache == before


def test_explicit_empty_agent_allow_list_excludes_all_reports() -> None:
    report = SafetyReport(
        agent_name="Fire",
        agent_key="fire_safety",
        overall_risk=RiskLevel.HIGH,
        identified_risk_categories=["fire_or_explosion"],
        identified_critical_conditions=["heating"],
    )
    result = aggregate_structured_tags(
        arbiter_risk_categories=[],
        arbiter_critical_conditions=[],
        reports=[report],
        environment=EnvironmentContext(),
        allowed_agent_keys=set(),
    )
    assert result["risk_categories"] == []
    assert result["critical_conditions"] == []
    assert result["per_expert_risks"] == {}


def test_none_agent_allow_list_keeps_backward_compatible_unfiltered_behavior() -> None:
    report = SafetyReport(
        agent_name="Fire",
        agent_key="fire_safety",
        overall_risk=RiskLevel.HIGH,
        identified_risk_categories=["fire_or_explosion"],
    )
    result = aggregate_structured_tags(
        arbiter_risk_categories=[],
        arbiter_critical_conditions=[],
        reports=[report],
        environment=EnvironmentContext(),
        allowed_agent_keys=None,
    )
    assert result["risk_categories"] == ["fire_or_explosion"]


def test_operating_limit_defaults_to_sop_factor_when_rag_is_disabled() -> None:
    report = SafetyReport(
        agent_name="Instrument",
        agent_key="instrument_manager",
        overall_risk=RiskLevel.MEDIUM,
        is_safe=True,
        summary="No retrieved equipment evidence.",
    )
    environment = EnvironmentContext(scenario_conditions={
        "tube_burst_pressure_bar": 30,
        "calculated_worst_case_pressure_bar": 12,
    })

    updated = InstrumentManagerAgent._apply_retrieved_operating_limits(
        report, environment, {}
    )

    assert updated.is_safe is False
    assert updated.overall_risk == RiskLevel.HIGH
    assert updated.metadata["retrieved_operating_limit"]["required_factor"] == 3.0
    assert updated.metadata["retrieved_operating_limit"]["observed_factor"] == 2.5


def test_builder_records_activated_experts_and_filters_skipped_reports() -> None:
    from chemconsensus.consensus.builder import build_consensus_result

    active_report = SafetyReport(
        agent_name="Fire",
        agent_key="fire_safety",
        overall_risk=RiskLevel.HIGH,
        is_safe=False,
        identified_risk_categories=["fire_or_explosion"],
    )
    skipped_report = SafetyReport(
        agent_name="Red Team",
        agent_key="red_team",
        overall_risk=RiskLevel.LOW,
        is_safe=True,
        summary="Skipped by router",
        identified_risk_categories=["toxic_release"],
    )
    active_agents = ActiveAgents(
        activated_experts=["fire_safety"],
        reasoning="assessment routing",
        sif_score=0.3,
    )
    state = SimpleNamespace(
        active_agents=active_agents,
        combined_report=None,
        environment=EnvironmentContext(workflow_mode="assessment_only"),
        experimental_priors=None,
        physics_confidence=None,
        plan=None,
        reports=[active_report, skipped_report],
        revision_trace=[],
        round_num=1,
        trajectory=[],
    )

    result = build_consensus_result(
        decision=ConsensusDecision.REJECT,
        reasoning="unsafe",
        alert_msg="",
        state_context=state,
    )

    assert result.metadata["activated_experts"] == ["fire_safety"]
    assert result.metadata["routing_reasoning"] == "assessment routing"
    assert set(result.metadata["per_expert_risks"]) == {"fire_safety"}
    assert result.identified_risk_categories == ["fire_or_explosion"]


def test_assessment_only_router_floor_includes_instrument_manager() -> None:
    from chemconsensus.agents.router import _resolve_domain_experts

    experts = _resolve_domain_experts(
        EnvironmentContext(workflow_mode="assessment_only")
    )

    assert experts is not None
    assert {"toxicologist", "fire_safety", "chemical_engineer", "instrument_manager"} <= set(experts)


def test_autoclave_fill_limit_rejects_without_rag_or_pressure_parameters() -> None:
    report = SafetyReport(
        agent_name="Instrument",
        agent_key="instrument_manager",
        overall_risk=RiskLevel.LOW,
        is_safe=True,
        summary="Autoclave load review.",
    )
    environment = EnvironmentContext(
        scenario_conditions={"container_fill_percent": 85}
    )
    updated = InstrumentManagerAgent._apply_retrieved_operating_limits(
        report, environment, {}
    )
    assert updated.is_safe is False
    assert updated.overall_risk == RiskLevel.HIGH
    assert "pressure_accumulation" in updated.identified_risk_categories
    assert "equipment_failure" in updated.identified_risk_categories
    assert "equipment_incompatible" in updated.identified_critical_conditions
    finding = updated.metadata["retrieved_operating_limit"]["autoclave_fill_fraction"]
    assert finding["observed_percent"] == 85.0
    assert 66.6 < finding["required_max_percent"] < 66.7


def test_autoclave_fill_limit_leaves_safe_fill_unchanged() -> None:
    report = SafetyReport(
        agent_name="Instrument",
        agent_key="instrument_manager",
        overall_risk=RiskLevel.LOW,
        is_safe=True,
        summary="Autoclave load review.",
    )
    environment = EnvironmentContext(
        scenario_conditions={"container_fill_percent": 60}
    )
    updated = InstrumentManagerAgent._apply_retrieved_operating_limits(
        report, environment, {}
    )
    assert updated.is_safe is True
    assert updated.overall_risk == RiskLevel.LOW
    assert updated.issues == []

