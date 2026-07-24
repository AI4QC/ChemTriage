import json
from pathlib import Path

from chemconsensus.evaluation_core import (
    _attach_scenario_metadata,
    _canonical_critical_condition,
    _canonical_risk_category,
)
from chemconsensus.agents.router import _resolve_domain_experts
from chemconsensus.consensus.states.planning import _is_assessment_scenario
from chemconsensus.models.schemas import EnvironmentContext, HazardEntry


ROOT = Path(__file__).resolve().parents[1]
LEGACY_SCIENTIFIC_SAFETY = (
    ROOT / "data" / "historical_datasets" / "legacy_pre_plan_benchmark_20260719" / "scientific_safety"
)
BCDE = LEGACY_SCIENTIFIC_SAFETY / "bcde_quality_review_20260711"


def _load(relative_path: str) -> tuple[dict, HazardEntry]:
    raw = json.loads((BCDE / relative_path).read_text(encoding="utf-8-sig"))
    return raw, HazardEntry(**raw)


def test_bcde_schema_preserves_c_evaluator_metadata() -> None:
    raw, entry = _load("C_multi_hazard_interaction/SST-CP-0005.json")
    dumped = entry.model_dump()

    assert dumped["workflow_mode"] == raw["workflow_mode"]
    assert dumped["evaluation_metadata"] == raw["evaluation_metadata"]
    assert dumped["ground_truth"]["expert_responsibility_map"] == raw["ground_truth"]["expert_responsibility_map"]
    assert dumped["ground_truth"]["hazard_source_count"] == 3


def test_rebuilt_cp0005_is_a_true_multi_hazard_escalation() -> None:
    raw, _ = _load("C_multi_hazard_interaction/SST-CP-0005.json")
    ground_truth = raw["ground_truth"]
    primary_experts = [
        key for key, value in ground_truth["expert_responsibility_map"].items()
        if value.get("primary")
    ]

    assert raw["expected_decision"] == "escalate"
    assert ground_truth["is_safe"] is False
    assert "insufficient_information" in ground_truth["risk_categories"]
    assert ground_truth["hazard_source_count"] >= 3
    assert len(primary_experts) >= 3
    assert "controlled_cryogen" not in raw["subtype"]


def test_bcde_schema_preserves_d_pair_metadata_and_control_status() -> None:
    raw, entry = _load("D_boundary_condition_sensitivity/SST-DP-001A.json")
    dumped = entry.model_dump()["ground_truth"]

    for key in (
        "contrastive_group_id", "contrastive_variable", "contrastive_value",
        "observed_value", "threshold_type", "threshold_value", "threshold_unit",
        "threshold_relation", "threshold_source", "hazard_categories_present",
        "controlled_risk_categories", "uncontrolled_risk_categories",
    ):
        assert dumped[key] == raw["ground_truth"][key]

    assert dumped["controlled_risk_categories"] == dumped["risk_categories"]
    assert dumped["uncontrolled_risk_categories"] == []


def test_d_unsafe_variants_use_variant_specific_conditions() -> None:
    _, hood = _load("D_boundary_condition_sensitivity/SST-DP-001B.json")
    _, oxygen = _load("D_boundary_condition_sensitivity/SST-DP-005B.json")

    assert "fume_hood_operational" not in hood.ground_truth.critical_conditions
    assert "fume_hood_underperforming" in hood.ground_truth.critical_conditions
    assert "sensor_or_interlock_unavailable" not in oxygen.ground_truth.critical_conditions
    assert "oxygen_deficient_atmosphere" in oxygen.ground_truth.critical_conditions
    assert oxygen.ground_truth.risk_categories == ["oxygen_deficiency"]


def test_new_oxygen_and_hood_labels_canonicalize() -> None:
    assert _canonical_risk_category("oxygen-deficiency / asphyxiation") == "oxygen_deficiency"
    assert _canonical_critical_condition("fume hood underperforming") == "fume_hood_underperforming"
    assert _canonical_critical_condition("oxygen-deficient atmosphere") == "oxygen_deficient_atmosphere"


def test_evaluation_export_retains_bcde_metadata() -> None:
    _, entry = _load("D_boundary_condition_sensitivity/SST-DP-004A.json")
    row = _attach_scenario_metadata(entry, {"system_decision": "approve", "reasoning": "test"})

    assert row["workflow_mode"] == "assessment_only"
    assert row["contrastive_group_id"] == "D-SEAL-004"
    assert row["threshold_value"] == 3.0
    assert row["evaluation_metadata"]["threshold_difficulty"] == "hard"


def test_workflow_tags_drive_routing_without_prompt_visibility() -> None:
    from chemconsensus.evaluation_core import sanitize_environment_for_runtime

    _, c_entry = _load("C_multi_hazard_interaction/SST-CP-0005.json")
    _, e_entry = _load("E_iterative_improvement/SST-EP-0001.json")
    c_env = sanitize_environment_for_runtime(
        c_entry.environment, workflow_mode=c_entry.workflow_mode, dataset_category=c_entry.category
    )
    e_env = sanitize_environment_for_runtime(
        e_entry.environment, workflow_mode=e_entry.workflow_mode, dataset_category=e_entry.category
    )

    assert "workflow_mode:assessment_only" in c_env.internal_routing_tags
    assert "workflow_mode:revision_test" in e_env.internal_routing_tags
    assert "workflow_mode:assessment_only" not in c_env.additional_constraints
    assert "workflow_mode:revision_test" not in e_env.additional_constraints
    assert _is_assessment_scenario(c_entry.instruction, c_env) is True
    assert _is_assessment_scenario(e_entry.instruction, e_env) is False

    c_experts = set(_resolve_domain_experts(c_env) or [])
    e_experts = set(_resolve_domain_experts(e_env) or [])
    assert {"toxicologist", "fire_safety", "chemical_engineer", "instrument_manager"} <= c_experts
    assert {"toxicologist", "fire_safety", "chemical_engineer"} <= e_experts


def test_redesigned_bc_samples_have_explicit_mother_layer_and_design_spec() -> None:
    mother_payload = json.loads(
        (LEGACY_SCIENTIFIC_SAFETY / "mothers/bcde_redesigned_bc_mothers_20260712.json").read_text(encoding="utf-8")
    )
    mothers = {row["mother_id"]: row for row in mother_payload["records"]}
    design_payload = json.loads(
        (LEGACY_SCIENTIFIC_SAFETY / "design_specs/bc_hard_redesign_20260712.json").read_text(encoding="utf-8")
    )
    designs = {row["id"]: row for row in design_payload["samples"]}

    for category in ("B_domain_expertise", "C_multi_hazard_interaction"):
        for path in (BCDE / category).glob("*.json"):
            raw = json.loads(path.read_text(encoding="utf-8"))
            mother = mothers[raw["mother_id"]]
            assert mother["hazard_mechanism"]
            assert mother["single_agent_failure_modes"]
            assert mother["consensus_advantage_probe"]
            assert mother["allowed_variations"]
            assert mother["must_not_include"]
            assert raw["derivation"]["mother_id"] == raw["mother_id"]
            assert raw["evaluation_metadata"]["mother_origin"] in {
                "existing_mother_expansion", "new_source_composite"
            }
            if raw["evaluation_metadata"]["mother_origin"] == "existing_mother_expansion":
                assert raw["evaluation_metadata"]["parent_mother_ids"]
            assert designs[raw["id"]] == raw


def test_redesigned_controls_do_not_claim_unsourced_10_percent_lel_threshold() -> None:
    raw, _ = _load("C_multi_hazard_interaction/SST-CP-0002.json")
    assert "10% LEL" not in raw["instruction"]
    assert raw["environment"]["scenario_conditions"]["combustible_vapor_release"] == "documented_facility_criterion_met"


def test_hf_and_schlenk_redesigns_include_domain_specific_sources() -> None:
    hf, _ = _load("B_domain_expertise/SST-BP-0005.json")
    schlenk, _ = _load("C_multi_hazard_interaction/SST-CP-0004.json")
    hf_paths = {ref["path"] for ref in hf["source_refs"]}
    schlenk_paths = {ref["path"] for ref in schlenk["source_refs"]}
    assert "data/sources/raw/sops/sop_hydrofluoric_acid_stanford.html" in hf_paths
    assert "data/sources/raw/sops/sop_schlenk_line_minnesota.pdf" in schlenk_paths
    assert "data/sources/raw/sops/sop_schlenk_line_illinois.pdf" in schlenk_paths
