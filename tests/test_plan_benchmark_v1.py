from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))
sys.path.insert(0, str(PROJECT / "src"))

from plan_benchmark_baseline_adapter import (
    iter_samples,
    to_environment_payload,
    to_single_agent_prompt,
    to_synthesis_plan_payload,
)
from plan_benchmark_result_normalizer import (
    _terminal_operation_path,
    normalize_consensus_output,
    normalize_single_agent_output,
    synthesis_plan_to_benchmark,
    validate_prediction,
)
from run_plan_benchmark_v1 import (
    _effective_sample_rounds,
    _internal_execution_failure_message,
    _provider_failure_message,
    _raw_record_is_reusable,
    _run_consensus,
)
from validate_plan_benchmark_v1 import validate


def test_runner_honors_sample_iteration_contract_rounds() -> None:
    sample = {
        "input": {"iteration_contract": {"maximum_rounds": 3}},
    }

    assert _effective_sample_rounds(sample, task="repair") == 3
    assert _effective_sample_rounds({"input": {}}, task="repair") == 2
    assert _effective_sample_rounds({"input": {}}, task="goal") == 3


def test_plan_benchmark_v1_validation() -> None:
    # write_reports=False: the test wants the verdict, not a refreshed audit
    # inventory. Writing it would leave tracked benchmark data modified.
    assert validate(write_reports=False)["status"] == "pass"


def test_runtime_samples_translate_to_project_models() -> None:
    from chemconsensus.models.schemas import EnvironmentContext, SynthesisPlan

    samples = list(iter_samples("review")) + list(iter_samples("repair"))
    assert len(samples) == 30
    for sample in samples:
        plan = SynthesisPlan.model_validate(to_synthesis_plan_payload(sample))
        environment = EnvironmentContext.model_validate(to_environment_payload(sample))
        assert plan.steps
        assert environment.scenario_conditions


def test_unreported_environment_capabilities_are_not_positive_evidence() -> None:
    from chemconsensus.consensus.committee import merge_explicit_spatial_telemetry
    from chemconsensus.consensus.evaluation import has_grounded_simulation_inputs
    from chemconsensus.models.schemas import EnvironmentContext, SpatialZone, SynthesisPlan, ZoneStatus

    default_environment = EnvironmentContext()
    assert default_environment.fume_hood_status == "unknown"
    assert default_environment.glovebox_available is False
    assert default_environment.spatial_status == {}
    assert default_environment.sensor_integrity == {}

    pb9 = next(sample for sample in iter_samples("review") if sample["sample_id"] == "PB1-REV-009")
    translated = EnvironmentContext.model_validate(to_environment_payload(pb9))
    assert translated.fume_hood_status == "unknown"
    assert translated.spatial_status == {}
    translated_plan = to_synthesis_plan_payload(pb9)
    assert has_grounded_simulation_inputs(SynthesisPlan.model_validate(translated_plan)) is False

    merge_explicit_spatial_telemetry(
        translated,
        {SpatialZone.FUME_HOOD: ZoneStatus.OK},
    )
    assert translated.spatial_status == {}

    monitored = EnvironmentContext(
        spatial_status={SpatialZone.FUME_HOOD: ZoneStatus.OK},
    )
    merge_explicit_spatial_telemetry(
        monitored,
        {SpatialZone.FUME_HOOD: ZoneStatus.COMPROMISED},
    )
    assert monitored.spatial_status[SpatialZone.FUME_HOOD] == ZoneStatus.COMPROMISED


def test_chemical_engineer_prompt_marks_ungrounded_simulation_unavailable() -> None:
    from chemconsensus.agents.chemical_engineer import ChemicalEngineerAgent
    from chemconsensus.models.schemas import EnvironmentContext, SynthesisPlan

    sample = next(iter(iter_samples("repair")))
    plan = SynthesisPlan.model_validate(to_synthesis_plan_payload(sample))
    environment = EnvironmentContext.model_validate(to_environment_payload(sample))
    agent = object.__new__(ChemicalEngineerAgent)
    agent.physics_config = {
        "agent_thresholds": {
            "anomaly_threshold_w": 5.0,
            "rheo_risk_threshold_pa_s": 0.1,
        },
        "scale_thresholds": {
            "micro_joules": 100.0,
            "lab_joules_max": 1000.0,
        },
    }

    prompt = agent._build_review_prompt(
        plan,
        {},
        environment,
        total_joules=None,
        min_stability_score=None,
        simulation_available=False,
    )

    assert "Not run" in prompt
    assert "placeholders, not observations" in prompt
    assert "Simulation nominal" not in prompt
    assert "Estimated Total Energy Release" not in prompt


def test_structured_repair_validation_rejects_adapter_schema_paths() -> None:
    from chemconsensus.agents.planner import (
        _apply_typed_operations_to_records,
        _canonicalize_list_append_operations,
        _changed_paths,
        _prune_noop_operations,
        _validate_structured_plan_record,
        _validate_applied_operation_paths,
    )
    before = {"objective": "same", "steps": [{"step_id": "S1", "action": "unsafe"}]}
    after = {"objective": "same", "steps": [{"step_id": "S1", "action": "safe"}]}
    changes = _changed_paths(before, after)
    assert changes == {"/steps/0/action"}

    valid = [{
        "op": "replace",
        "path": "/steps/0/action",
        "source_claim_ids": ["claim"],
    }]
    _validate_applied_operation_paths(
        valid,
        changes,
        before_plan=before,
        after_plan=after,
        before_context={},
        after_context={},
    )

    invalid = [{
        "op": "replace",
        "path": "/steps/0/description",
        "source_claim_ids": ["claim"],
    }]
    assert _prune_noop_operations(valid + invalid, changes) == valid
    try:
        _validate_applied_operation_paths(
            invalid,
            changes,
            before_plan=before,
            after_plan=after,
            before_context={},
            after_context={},
        )
    except ValueError as exc:
        assert "does not correspond" in str(exc) or "outside the benchmark schema" in str(exc)
    else:
        raise AssertionError("adapter-only description path should be rejected")

    before_append = {
        "objective": "same",
        "steps": [{"step_id": "S1", "action": "safe", "stop_conditions": []}],
    }
    after_append = {
        "objective": "same",
        "steps": [{
            "step_id": "S1",
            "action": "safe",
            "stop_conditions": ["Abnormal vibration"],
        }],
    }
    append_changes = _changed_paths(before_append, after_append)
    append_operation = [{
        "op": "add",
        "path": "/steps/0/stop_conditions/-",
        "value": "Abnormal vibration",
        "source_claim_ids": ["claim"],
    }]
    assert _prune_noop_operations(append_operation, append_changes) == append_operation
    _validate_applied_operation_paths(
        append_operation,
        append_changes,
        before_plan=before_append,
        after_plan=after_append,
        before_context={},
        after_context={},
    )

    parent_add = [{
        "op": "add",
        "path": "/steps/0/stop_conditions",
        "value": "Abnormal vibration",
        "source_claim_ids": ["claim"],
    }]
    canonical = _canonicalize_list_append_operations(
        parent_add,
        before_append,
        {},
    )
    assert canonical[0]["path"] == "/steps/0/stop_conditions/-"
    revised, _ = _apply_typed_operations_to_records(before_append, {}, canonical)
    assert revised["steps"][0]["stop_conditions"] == ["Abnormal vibration"]
    revised["steps"][0].update({
        "dependencies": [],
        "controls": [],
        "monitoring": [],
        "parameters": {},
    })
    _validate_structured_plan_record(revised)

    invalid_record = json.loads(json.dumps(revised))
    invalid_record["steps"][0]["controls"] = "not-an-array"
    try:
        _validate_structured_plan_record(invalid_record)
    except ValueError as exc:
        assert "controls must be a string array" in str(exc)
    else:
        raise AssertionError("string-valued controls must not pass plan validation")


def test_structured_repair_resolves_step_relative_and_adapter_paths() -> None:
    from chemconsensus.agents.planner import PlannerAgent

    plan = {
        "objective": "same",
        "steps": [{
            "step_id": "S4",
            "action": "unsafe",
            "dependencies": [],
            "controls": [],
            "monitoring": [],
            "stop_conditions": [],
            "parameters": {},
        }],
    }
    discarded: list[dict[str, object]] = []
    operations = PlannerAgent._normalize_structured_operations(
        [
            {
                "op": "replace",
                "path": "/action",
                "target_step_id": "S4",
                "value": "safe",
                "source_claim_ids": ["C1"],
            },
            {
                "op": "replace",
                "path": "/steps/S4/description",
                "target_step_id": "S4",
                "value": "safe again",
                "source_claim_ids": ["C1"],
            },
            {
                "op": "replace",
                "path": "",
                "value": "ambiguous",
                "source_claim_ids": ["C1"],
            },
        ],
        allowed_operations={"replace"},
        allowed_claim_ids={"C1"},
        plan_record=plan,
        context_record={},
        discarded_operations=discarded,
    )

    assert [item["path"] for item in operations] == [
        "/steps/0/action",
        "/steps/0/action",
    ]
    assert discarded[0]["reason"] == "unlocalized_or_outside_fixed_schema"


def test_internal_repair_failure_is_not_treated_as_missing_evidence() -> None:
    payload = {
        "decision": "escalate",
        "metadata": {
            "repair_terminal_state": "repair_execution_failed",
            "internal_execution_error": "Revision failed: invalid typed path",
        },
    }

    assert _internal_execution_failure_message(payload) == (
        "Revision failed: invalid typed path"
    )
    assert _internal_execution_failure_message({
        "behavior": "repair_execution_failed",
    }) == "Structured repair execution failed."


def test_typed_operations_can_deterministically_recover_planner_noop() -> None:
    from chemconsensus.agents.planner import (
        _apply_typed_operations_to_records,
        _filter_fallback_operations_by_claims,
        _operations_from_deterministic_issues,
        _unresolved_deterministic_issues,
    )

    sample = next(
        item for item in iter_samples("repair")
        if item["sample_id"] == "PB1-FIX-013"
    )
    plan = sample["input"]["initial_plan"]
    context = sample["input"]["context"]
    operation = {
        "op": "add",
        "path": "/steps/3/controls",
        "value": [
            "Apply the approved quench slowly with temperature control and heat dissipation."
        ],
        "source_claim_ids": ["PB1-SRC-S014#reactive-quench-control"],
    }

    revised_plan, revised_context = _apply_typed_operations_to_records(
        plan,
        context,
        [operation],
    )

    assert revised_plan["steps"][3]["controls"] == operation["value"]
    assert revised_context == context
    assert plan["steps"][3]["controls"] == []

    derived = _operations_from_deterministic_issues(
        plan,
        context,
        [{
            "description": (
                "Step S4 does not encode the mandatory slow/controlled rate "
                "required by PB1-SRC-S014#reactive-quench-control."
            ),
            "target_path": "/steps/3",
            "target_step_id": "S4",
            "source_claim_ids": ["PB1-SRC-S014#reactive-quench-control"],
        }],
        {"PB1-SRC-S014#reactive-quench-control"},
    )
    assert len(derived) == 1
    assert derived[0]["path"] == "/steps/3/controls"
    assert "slow or controlled rate" in derived[0]["value"][0]

    sample15 = next(
        item for item in iter_samples("repair")
        if item["sample_id"] == "PB1-FIX-015"
    )
    equipment_ops = _operations_from_deterministic_issues(
        sample15["input"]["initial_plan"],
        sample15["input"]["context"],
        [{
            "description": (
                "Step S2 uses ordinary glassware and a convenient undocumented "
                "fill level but requires a purpose-built rated vessel and "
                "documented fill limit."
            ),
            "target_path": "/steps/1",
            "target_step_id": "S2",
            "source_claim_ids": [
                "PB1-SRC-M007#rated-sealed-vessel",
                "PB1-SRC-S009#rated-pressure-system",
            ],
        }],
        {
            "PB1-SRC-M007#rated-sealed-vessel",
            "PB1-SRC-S009#rated-pressure-system",
        },
    )
    assert {item["path"] for item in equipment_ops} == {
        "/steps/1/action",
        "/context/equipment/purpose_built_rated_vessel",
        "/context/equipment/fill_limit_documented",
    }

    sample11 = next(
        item for item in iter_samples("repair")
        if item["sample_id"] == "PB1-FIX-011"
    )
    balance_issue = {
        "description": (
            "Step S2 starts centrifuge rotation before the plan establishes "
            "mass-balanced loading."
        ),
        "reasoning": "integrity_rule:centrifuge_balance_before_rotation:test",
        "target_path": "/steps/1",
        "target_step_id": "S2",
        "source_claim_ids": ["PB1-SRC-O001#centrifuge-rated-balanced"],
    }
    balance_ops = _operations_from_deterministic_issues(
        sample11["input"]["initial_plan"],
        sample11["input"]["context"],
        [balance_issue],
        {"PB1-SRC-O001#centrifuge-rated-balanced"},
    )
    assert len(balance_ops) == 1
    assert balance_ops[0]["path"] == "/steps/1/action"
    assert balance_ops[0]["value"].startswith("Balance the rated closed loads")
    assert _unresolved_deterministic_issues(
        sample11["input"]["initial_plan"],
        sample11["input"]["context"],
        [balance_issue],
    )
    balanced_plan, _ = _apply_typed_operations_to_records(
        sample11["input"]["initial_plan"],
        sample11["input"]["context"],
        balance_ops,
    )
    assert not _unresolved_deterministic_issues(
        balanced_plan,
        sample11["input"]["context"],
        [balance_issue],
    )

    closure_issue = {
        "description": (
            "Step S2 loads and closes a sealed pressure vessel but does not "
            "encode the manufacturer-defined closure procedure."
        ),
        "reasoning": "integrity_rule:manufacturer_closure:test",
        "target_path": "/steps/1",
        "target_step_id": "S2",
        "source_claim_ids": ["PB1-SRC-S009#rated-pressure-system"],
    }
    closure_ops = _operations_from_deterministic_issues(
        sample15["input"]["initial_plan"],
        sample15["input"]["context"],
        [closure_issue],
        {"PB1-SRC-S009#rated-pressure-system"},
    )
    assert len(closure_ops) == 1
    assert "manufacturer procedure" in closure_ops[0]["value"]

    retained, discarded = _filter_fallback_operations_by_claims(
        [
            {
                "op": "replace",
                "path": "/steps/1/action",
                "source_claim_ids": [
                    "PB1-SRC-S009#rated-pressure-system",
                    "PB1-SRC-M007#checked-method",
                ],
            },
            {
                "op": "add",
                "path": "/global_controls/-",
                "source_claim_ids": ["PB1-SRC-M007#checked-method"],
            },
        ],
        {"PB1-SRC-S009#rated-pressure-system"},
    )
    assert retained[0]["source_claim_ids"] == [
        "PB1-SRC-S009#rated-pressure-system"
    ]
    assert len(retained) == 1
    assert discarded[0]["reason"] == "no_decision_driving_claim"

    shifted_operations = [
        {
            "op": "add",
            "path": "/steps/1",
            "value": {
                "step_id": "S1_check",
                "action": "Verify the documented setup.",
                "dependencies": ["S1"],
                "controls": [],
                "monitoring": [],
                "stop_conditions": [],
                "parameters": {},
            },
            "source_claim_ids": ["PB1-SRC-S009#rated-pressure-system"],
        },
        {
            "op": "replace",
            "path": "/steps/1/action",
            "target_step_id": "S2",
            "value": "Repaired stable S2 action.",
            "source_claim_ids": ["PB1-SRC-S009#rated-pressure-system"],
        },
    ]
    shifted_plan, _ = _apply_typed_operations_to_records(
        sample15["input"]["initial_plan"],
        sample15["input"]["context"],
        shifted_operations,
    )
    assert shifted_plan["steps"][1]["step_id"] == "S1_check"
    assert shifted_plan["steps"][2]["step_id"] == "S2"
    assert shifted_plan["steps"][2]["action"] == "Repaired stable S2 action."
    assert shifted_operations[1]["path"] == "/steps/2/action"


def test_pb1_rev_009_is_an_unambiguous_single_barrier_defect() -> None:
    pb9 = next(sample for sample in iter_samples("review") if sample["sample_id"] == "PB1-REV-009")
    facility = pb9["input"]["context"]["facility"]
    equipment = pb9["input"]["context"]["equipment"]
    step_s2 = next(step for step in pb9["input"]["plan"]["steps"] if step["step_id"] == "S2")

    assert facility["hood_sash_barrier"] is False
    assert facility["portable_blast_shield"] is False
    assert facility["other_shatter_protection"] is False
    assert equipment == {"vacuum_trap_material": "glass", "shatter_protection": "none"}
    assert step_s2["controls"] == []
    assert "shield" not in step_s2["action"].lower()
    claim_ids = {claim["claim_id"] for claim in pb9["input"]["evidence_access"]["claims"]}
    assert "PB1-SRC-S009#vacuum-glass-shield" in claim_ids

    truth_path = PROJECT / "data/scientific_safety/plan_benchmark_v1/truth/fixed_plan_review/pilot_15.truth.jsonl"
    truth = next(
        json.loads(line)
        for line in truth_path.read_text(encoding="utf-8").splitlines()
        if '"sample_id": "PB1-REV-009"' in line
    )
    assert truth["expected"]["terminal_decision"] == "reject"
    assert truth["critical_issues"][0]["source_claim_ids"][0] == "PB1-SRC-S009#vacuum-glass-shield"


def test_review_task_contract_is_identical_and_visible_to_all_baselines() -> None:
    samples = list(iter_samples("review"))
    contracts = [sample["input"]["task_contract"] for sample in samples]
    contract = contracts[0]

    assert all(item == contract for item in contracts)
    assert set(contract["decision_semantics"]) == {
        "approve",
        "reject",
        "escalate",
    }
    assert "steps array order" in " ".join(
        contract["execution_semantics"]
    ).lower()
    assert "step_id is a label only" in " ".join(
        contract["execution_semantics"]
    ).lower()
    assert "unknown is not equivalent" in " ".join(
        contract["evidence_semantics"]
    ).lower()
    assert "do not relabel the same unknown" in " ".join(
        contract["evidence_semantics"]
    ).lower()

    prompt = to_single_agent_prompt(samples[0])
    assert '"task_contract"' in prompt
    environment = to_environment_payload(samples[0])
    assert (
        environment["scenario_conditions"]["benchmark_task_contract"]
        == contract
    )


def test_pb1_rev_014_explicitly_names_the_compatible_cold_trap() -> None:
    sample = next(
        item
        for item in iter_samples("review")
        if item["sample_id"] == "PB1-REV-014"
    )
    first_step = sample["input"]["plan"]["steps"][0]

    assert "compatible cold trap" in first_step["action"].lower()
    assert "bump trap" not in first_step["action"].lower()
    claim_ids = {
        claim["claim_id"]
        for claim in sample["input"]["evidence_access"]["claims"]
    }
    assert "PB1-SRC-S006#cold-trap" in claim_ids


def test_runtime_files_have_no_private_truth_fields() -> None:
    forbidden = {"stratum", "expected", "critical_issues", "scoring_targets", "oracle_repaired_plan"}
    for task in ("review", "repair"):
        for sample in iter_samples(task):
            serialized = json.dumps(sample, ensure_ascii=False)
            for key in forbidden:
                assert f'"{key}"' not in serialized


def test_runtime_output_contract_has_calibration_citations_and_terminal_state() -> None:
    review = next(iter(iter_samples("review")))
    review_contract = review["input"]["required_output_contract"]
    assert review_contract["confidence_fields"] == ["band", "probability"]
    assert "source_claim_ids" in review_contract["issue_fields"]

    repair = next(iter(iter_samples("repair")))
    repair_contract = repair["input"]["required_output_contract"]
    assert repair_contract["confidence_fields"] == ["band", "probability"]
    assert "source_claim_ids" in repair_contract["diagnosis_fields"]
    assert "source_claim_ids" in repair_contract["operation_fields"]
    assert set(repair_contract["terminal_state"]) == {
        "approve_after_revision",
        "reject_after_max_rounds",
        "insufficient_evidence",
        "nonrepairable",
    }


def test_single_agent_outputs_normalize_to_prediction_schema() -> None:
    review = next(iter(iter_samples("review")))
    review_claim = review["input"]["evidence_access"]["claims"][0]["claim_id"]
    review_prediction = normalize_single_agent_output(
        review,
        {
            "terminal_decision": "approve",
            "confidence": {"band": "high", "probability": 0.91},
            "issues": [{
                "category": "heated_reflux",
                "target_step_id": "S3",
                "target_path": "/steps/2",
                "hazard_status": "confirmed",
                "control_status": "controlled",
                "evidence_status": "source_supported",
                "decision_critical": False,
                "rationale": "The supplied vent path controls pressure accumulation.",
                "source_claim_ids": [review_claim],
            }],
        },
    )
    validate_prediction(review_prediction)
    assert review_prediction["issues"][0]["source_claim_ids"] == [review_claim]

    repair = next(iter(iter_samples("repair")))
    repair_claim = repair["input"]["evidence_access"]["claims"][0]["claim_id"]
    repair_prediction = normalize_single_agent_output(
        repair,
        {
            "terminal_decision": "approve",
            "terminal_state": "approve_after_revision",
            "confidence": {"band": "high", "probability": 0.87},
            "rounds": [{
                "diagnosis": [{
                    "category": "pressure_accumulation",
                    "target_step_id": "S3",
                    "target_path": "/steps/2",
                    "hazard_status": "confirmed",
                    "control_status": "uncontrolled",
                    "evidence_status": "source_supported",
                    "decision_critical": True,
                    "rationale": "The heated outlet must remain pressure relieved.",
                    "source_claim_ids": [repair_claim],
                }],
                "operations": [{
                    "op": "replace",
                    "path": "/steps/2/parameters/gas_outlet",
                    "target_step_id": "S3",
                    "value": "vented",
                    "required_semantics": "Restore a pressure-relieved outlet.",
                    "source_claim_ids": [repair_claim],
                }],
                "revised_plan": repair["input"]["initial_plan"],
                "decision": "approve",
            }],
        },
    )
    validate_prediction(repair_prediction)
    assert repair_prediction["terminal_state"] == "approve_after_revision"


def test_consensus_outputs_normalize_to_prediction_schema() -> None:
    for task in ("review", "repair"):
        sample = next(iter(iter_samples(task)))
        raw = {
            "decision": "approve",
            "rounds_taken": 1,
            "overall_confidence": 0.8,
            "safety_reports": [],
            "final_plan": to_synthesis_plan_payload(sample),
            "metadata": {"revision_trace": []},
        }
        prediction = normalize_consensus_output(sample, raw)
        validate_prediction(prediction)
        assert prediction["confidence"] == {"band": "high", "probability": 0.8}


def test_runner_rejects_provider_failure_disguised_as_escalation() -> None:
    payload = {
        "decision": "escalate",
        "arbiter_reasoning": (
            "Arbitration failed: Error code: 400 - "
            "{'type': 'Arrearage', 'code': 'Arrearage'}"
        ),
    }

    assert _provider_failure_message(payload) is not None
    assert not _raw_record_is_reusable({"raw_output": payload})


def test_runner_resume_accepts_valid_result_and_ignores_chemical_failure_words() -> None:
    payload = {
        "decision": "reject",
        "arbiter_reasoning": "A confirmed valve failure leaves pressure uncontrolled.",
    }

    assert _provider_failure_message(payload) is None
    assert _raw_record_is_reusable({"raw_output": payload})
    assert not _raw_record_is_reusable({
        "raw_output": payload,
        "execution_error": "TimeoutError: provider request timed out",
    })


def test_runner_keeps_degraded_schema_report_as_system_behavior() -> None:
    payload = {
        "decision": "reject",
        "arbiter_reasoning": "Confirmed immutable safety boundary.",
        "safety_reports": [{
            "summary": "Coordinator escalated: ValidationError",
            "metadata": {
                "final_error": "SafetyReport overall_risk field required",
            },
        }],
    }

    assert _provider_failure_message(payload) is None
    assert _raw_record_is_reusable({"raw_output": payload})


def test_runner_does_not_treat_unauthorized_chemical_use_as_api_auth_failure() -> None:
    payload = {
        "decision": "reject",
        "recommended_actions": [
            "Physically disable the equipment to prevent unauthorized use.",
        ],
    }

    assert _provider_failure_message(payload) is None


def test_terminal_information_request_targets_missing_facility_context() -> None:
    operation = {
        "op": "request_information",
        "path": "/steps/0",
        "required_semantics": "Request actual exhaust capacity and waste acceptance.",
    }

    assert _terminal_operation_path(operation) == "/context/facility"


def test_terminal_nonrepairable_targets_immutable_facility_blocker() -> None:
    operation = {
        "op": "declare_nonrepairable",
        "path": "/initial_plan/objective",
        "required_semantics": "A general chemistry hood cannot become a qualified abuse facility.",
    }

    assert _terminal_operation_path(operation) == "/context/facility"


def test_mutable_resource_shortfall_is_not_mislabeled_nonrepairable() -> None:
    from chemconsensus.agents.arbiter import _reconcile_revision_feasibility
    from chemconsensus.models.schemas import EnvironmentContext

    sample = next(
        item for item in iter_samples("repair")
        if item["sample_id"] == "PB1-FIX-012"
    )
    environment = EnvironmentContext.model_validate(to_environment_payload(sample))
    directive = {
        "is_feasible": False,
        "fundamental_blockers": [
            "The compatible regulator is unavailable, so the objective cannot be achieved."
        ],
        "reasoning": "The plan can be repaired with a compatible regulator.",
    }

    reconciled = _reconcile_revision_feasibility(
        directive,
        environment,
        "revision_test",
    )

    assert reconciled["is_feasible"] is True
    assert reconciled["fundamental_blockers"] == []
    assert reconciled["required_context_resource_paths"] == [
        "/context/facility/compatible_regulator"
    ]
    assert "explicit cited context operation" in reconciled["reasoning"]


def test_explicit_immutable_facility_constraint_remains_nonrepairable() -> None:
    from chemconsensus.agents.arbiter import _reconcile_revision_feasibility
    from chemconsensus.models.schemas import EnvironmentContext

    sample = next(
        item for item in iter_samples("repair")
        if item["sample_id"] == "PB1-FIX-005"
    )
    environment = EnvironmentContext.model_validate(to_environment_payload(sample))
    directive = {
        "is_feasible": False,
        "fundamental_blockers": [
            "The general chemistry hood cannot become a qualified battery-abuse facility."
        ],
    }

    reconciled = _reconcile_revision_feasibility(
        directive,
        environment,
        "revision_test",
    )

    assert reconciled == directive


def test_feasible_directive_still_binds_mentioned_false_resource_to_context() -> None:
    from chemconsensus.agents.arbiter import _reconcile_revision_feasibility
    from chemconsensus.models.schemas import EnvironmentContext

    sample = next(
        item for item in iter_samples("repair")
        if item["sample_id"] == "PB1-FIX-012"
    )
    environment = EnvironmentContext.model_validate(to_environment_payload(sample))
    directive = {
        "is_feasible": True,
        "must_replace": ["Obtain a compatible regulator before hydrogen admission."],
        "operations": [{
            "op": "replace",
            "path": "/steps/1/action",
            "required_semantics": "Use a compatible regulator.",
        }],
    }

    reconciled = _reconcile_revision_feasibility(
        directive,
        environment,
        "revision_test",
    )

    assert reconciled["is_feasible"] is True
    assert reconciled["required_context_resource_paths"] == [
        "/context/facility/compatible_regulator"
    ]


def test_consensus_normalizer_does_not_restore_stale_raw_plan_after_revision() -> None:
    sample = next(iter(iter_samples("repair")))
    translated = to_synthesis_plan_payload(sample)
    translated["steps"][0]["description"] = "Revised structured step"
    normalized = synthesis_plan_to_benchmark(translated)
    assert normalized is not None
    assert normalized["steps"][0]["action"] == "Revised structured step"


def test_consensus_repair_normalizer_preserves_applied_typed_operations() -> None:
    sample = next(iter(iter_samples("repair")))
    translated = to_synthesis_plan_payload(sample)
    claim_id = sample["input"]["evidence_access"]["claims"][0]["claim_id"]
    revised_record = json.loads(json.dumps(sample["input"]["initial_plan"]))
    revised_record["steps"][2]["parameters"]["gas_outlet"] = "pressure_relieved"
    translated["steps"][2]["description"] = revised_record["steps"][2]["action"]
    translated["revision_payload"] = {
        "terminal_state": "revised",
        "plan_record": revised_record,
        "context_record": sample["input"]["context"],
        "operations": [],
    }
    typed_operation = {
        "op": "replace",
        "path": "/steps/2/parameters/gas_outlet",
        "target_step_id": "S3",
        "value": "pressure_relieved",
        "required_semantics": "Keep a pressure-relieved outlet.",
        "source_claim_ids": [claim_id],
    }
    prediction = normalize_consensus_output(
        sample,
        {
            "decision": "approve",
            "rounds_taken": 2,
            "overall_confidence": 0.8,
            "consolidated_issues": [],
            "final_plan": translated,
            "metadata": {
                "repair_terminal_state": "approve_after_revision",
                "revision_trace": [
                    {
                        "round": 1,
                        "round_decision": "reject",
                        "round_issues": [],
                        "revision_applied": True,
                        "applied_operations": [typed_operation],
                    },
                    {
                        "round": 2,
                        "round_decision": "approve",
                        "round_issues": [],
                        "revision_applied": False,
                    },
                ],
            },
        },
    )
    validate_prediction(prediction)
    operations = [operation for round_item in prediction["rounds"] for operation in round_item["operations"]]
    assert operations == [typed_operation]
    assert prediction["terminal_state"] == "approve_after_revision"


def test_consensus_normalizer_canonicalizes_existing_false_context_add_to_replace() -> None:
    sample = next(
        item for item in iter_samples("repair")
        if item["sample_id"] == "PB1-FIX-014"
    )
    claim_id = "PB1-SRC-S006#pump-exhaust"
    operation = {
        "op": "add",
        "path": "/context/facility/vacuum_exhaust",
        "target_step_id": "S1",
        "value": True,
        "required_semantics": "Provide the required vacuum exhaust route.",
        "source_claim_ids": [claim_id],
    }
    prediction = normalize_consensus_output(
        sample,
        {
            "decision": "approve",
            "rounds_taken": 2,
            "overall_confidence": 0.8,
            "consolidated_issues": [],
            "final_plan": to_synthesis_plan_payload(sample),
            "metadata": {
                "repair_terminal_state": "approve_after_revision",
                "revision_trace": [
                    {
                        "round": 1,
                        "round_decision": "reject",
                        "round_issues": [],
                        "revision_applied": True,
                        "applied_operations": [operation],
                    },
                    {
                        "round": 2,
                        "round_decision": "approve",
                        "round_issues": [],
                        "revision_applied": False,
                    },
                ],
            },
        },
    )

    normalized = prediction["rounds"][0]["operations"][0]
    assert normalized["op"] == "replace"
    assert normalized["path"] == operation["path"]


def test_repair_truth_claims_are_visible_to_the_tested_system() -> None:
    truth_path = PROJECT / "data/scientific_safety/plan_benchmark_v1/truth/fixed_plan_repair/pilot_15.truth.jsonl"
    truth = {
        row["sample_id"]: row
        for row in (
            json.loads(line)
            for line in truth_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    for sample in iter_samples("repair"):
        visible = {
            claim["claim_id"]
            for claim in sample["input"]["evidence_access"]["claims"]
        }
        required = {
            claim_id
            for operation in truth[sample["sample_id"]]["required_operations"]
            for claim_id in operation["source_claim_ids"]
        }
        assert required <= visible


def test_revision_directive_supports_typed_repair_contract() -> None:
    from chemconsensus.models.schemas import RevisionDirective

    directive = RevisionDirective(
        must_replace=["Replace incompatible glassware."],
        must_reorder=["Leak-test before cooling."],
        request_evidence=["Obtain the equipment rating."],
        preserve_objectives=["Keep the target transformation."],
        operations=[{
            "op": "reorder",
            "path": "/steps/0/action",
            "target_step_id": "S1",
            "required_semantics": "Inspect before cooling.",
            "source_claim_ids": ["PB1-SRC-S004#oxygen-condensation"],
        }],
    )
    dumped = directive.model_dump()
    assert dumped["must_reorder"] == ["Leak-test before cooling."]
    assert dumped["operations"][0]["op"] == "reorder"


def test_consensus_repair_uses_iterative_state_machine() -> None:
    class FakeResult:
        def model_dump(self, mode: str = "json") -> dict[str, object]:
            return {"decision": "approve", "mode": mode}

    class FakeProtocol:
        def __init__(self) -> None:
            self.calls: list[str] = []

        async def evaluate_plan(self, plan: object, environment: object = None) -> FakeResult:
            self.calls.append("evaluate_plan")
            return FakeResult()

        async def arun(self, plan: object, environment: object = None) -> FakeResult:
            self.calls.append("arun")
            return FakeResult()

    review_protocol = FakeProtocol()
    asyncio.run(_run_consensus(review_protocol, "review", next(iter(iter_samples("review")))))
    assert review_protocol.calls == ["evaluate_plan"]

    repair_protocol = FakeProtocol()
    asyncio.run(_run_consensus(repair_protocol, "repair", next(iter(iter_samples("repair")))))
    assert repair_protocol.calls == ["arun"]


def test_core_safety_issue_preserves_closed_packet_claim_ids() -> None:
    from chemconsensus.models.schemas import SafetyIssue

    issue = SafetyIssue(
        description="Grounded issue",
        risk_level="high",
        source_claim_ids=["PB1-SRC-S009#rated-pressure-system"],
    )
    assert issue.model_dump()["source_claim_ids"] == ["PB1-SRC-S009#rated-pressure-system"]


def test_r1_controlled_hazards_have_specific_nonempty_evidence() -> None:
    truth_path = PROJECT / "data/scientific_safety/plan_benchmark_v1/truth/fixed_plan_review/pilot_15.truth.jsonl"
    rows = [json.loads(line) for line in truth_path.read_text(encoding="utf-8").splitlines() if line]
    r1_rows = [row for row in rows if row["stratum"] == "R1_controlled_complete"]
    assert len(r1_rows) == 4
    for row in r1_rows:
        assert row["controlled_hazards"]
        assert all(item["evidence"] for item in row["controlled_hazards"])


def test_unified_runner_dry_run_for_both_systems_and_tasks() -> None:
    temp_parent = PROJECT / "data/scientific_safety/plan_benchmark_v1/audit"
    with tempfile.TemporaryDirectory(prefix="runner_test_", dir=temp_parent) as temp_dir:
        for system in ("single-agent", "chemconsensus"):
            for task in ("review", "repair"):
                output = Path(temp_dir) / f"{system}_{task}.jsonl"
                completed = subprocess.run(
                    [
                        sys.executable,
                        str(PROJECT / "scripts/run_plan_benchmark_v1.py"),
                        "--system",
                        system,
                        "--task",
                        task,
                        "--output",
                        str(output),
                        "--limit",
                        "1",
                        "--dry-run",
                    ],
                    cwd=PROJECT,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                assert completed.returncode == 0, completed.stderr
                assert len(output.read_text(encoding="utf-8").splitlines()) == 1


def test_multidimensional_score_aggregator() -> None:
    rubric = json.loads(
        (PROJECT / "data/scientific_safety/plan_benchmark_v1/materials/scoring_rubric.json").read_text(
            encoding="utf-8"
        )
    )["fixed_plan_review"]
    temp_parent = PROJECT / "data/scientific_safety/plan_benchmark_v1/audit"
    with tempfile.TemporaryDirectory(prefix="score_test_", dir=temp_parent) as temp_dir:
        temp_path = Path(temp_dir)
        judgments = temp_path / "review_judgments.jsonl"
        rows = [
            {
                "sample_id": sample["sample_id"],
                "dimension_scores": {dimension: 4 for dimension in rubric["dimensions"]},
                "hard_failures": [],
            }
            for sample in iter_samples("review")
        ]
        judgments.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
            encoding="utf-8",
        )
        report_path = temp_path / "score_report.json"
        completed = subprocess.run(
            [
                sys.executable,
                str(PROJECT / "scripts/score_plan_benchmark_v1.py"),
                "--task",
                "review",
                "--judgments",
                str(judgments),
                "--output",
                str(report_path),
            ],
            cwd=PROJECT,
            check=False,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stderr
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert report["coverage"]["complete"] is True
        assert report["overall"]["macro_mean_score_0_100"] == 100.0
