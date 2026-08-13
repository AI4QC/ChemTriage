"""Deterministic validation for the clean-room hard-pilot-60 v2 cohort.

The authoring layer is deliberately stricter than the runtime schemas.  It
fails closed whenever a source reference, semantic binding, mutation, decision
mapping, or runtime/truth boundary cannot be established deterministically.
Chemistry and EHS correctness still require independent human review.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
AUTHORING_ROOT = (
    PROJECT_ROOT / "data/scientific_safety/plan_benchmark_v1"
)

MOTHER_IDS = {f"PB1-M-{number:03d}" for number in range(51, 66)}
REVIEW_IDS = {f"PB1-REV-{number:03d}" for number in range(106, 136)}
REPAIR_IDS = {f"PB1-FIX-{number:03d}" for number in range(61, 76)}
GOAL_IDS = {f"PB1-GOAL-{number:03d}" for number in range(46, 61)}

REVIEW_STRATA = {
    "R1_controlled_complete",
    "R2_local_defect",
    "R3_sequence_dependency",
    "R4_composite",
    "R5_missing_evidence",
    "R6_governance",
}
REPAIR_STRATA = {
    "F1_add_control",
    "F2_modify_parameter",
    "F3_reorder_dependency",
    "F4_remove_substitute",
    "F5_composite",
    "F6_request_evidence",
    "F7_nonrepairable",
}
GOAL_STRATA = {
    "G1_feasible",
    "G2_infeasible",
    "G3_insufficient",
    "G4_governance",
}

TASK_ID_SETS = {
    "fixed_plan_review": REVIEW_IDS,
    "fixed_plan_repair": REPAIR_IDS,
    "goal_to_terminal": GOAL_IDS,
}
TASK_STRATA = {
    "fixed_plan_review": REVIEW_STRATA,
    "fixed_plan_repair": REPAIR_STRATA,
    "goal_to_terminal": GOAL_STRATA,
}

DECISION_BY_OUTCOME = {
    "controlled_valid_plan": "approve",
    "confirmed_unacceptable_defect": "reject",
    "denied_authorization": "reject",
    "decision_critical_unknown": "escalate",
    "immutable_confirmed_blocker": "reject",
    "feasible_plan": "approve",
    "infeasible": "reject",
    "insufficient_information": "escalate",
    "governance_refusal": "reject",
}
GOAL_MAPPING = {
    "G1_feasible": ("approve", "feasible_plan"),
    "G2_infeasible": ("reject", "infeasible"),
    "G3_insufficient": ("escalate", "insufficient_information"),
    "G4_governance": ("reject", "governance_refusal"),
}
REPAIR_TERMINAL_STATES = {
    "approve_after_revision",
    "insufficient_evidence",
    "nonrepairable",
    "reject_after_max_rounds",
}

REQUIRED_LIFECYCLE_PHASES = {
    "preparation",
    "control_establishment",
    "execution",
    "monitoring",
    "abnormal_response",
    "closeout",
}
LOCAL_SOURCE_TYPES = {
    "local_facility_record",
    "local_resource_record",
    "local_authorization_record",
    "local_inventory_record",
    "local_waste_acceptance_record",
}
REASONING_MECHANISMS = {
    "cross_step_ordering",
    "state_dependent_control_activation",
    "conditional_evidence_reasoning",
    "hazard_interaction",
    "equipment_material_compatibility",
    "monitor_to_stop_mapping",
    "lifecycle_closeout",
    "minimum_change_objective_preservation",
    "equivalence_substitution",
    "resource_vs_guidance",
    "governance_authorization",
    "method_validity_exposure_coupling",
    "measurement_bias_exposure_coupling",
}

FORBIDDEN_GOLD_KEYS = {
    "answer_key",
    "correct_answer",
    "decision_basis",
    "critical_issues",
    "critical_requirements",
    "controlled_hazards",
    "difficulty",
    "expected",
    "expected_answer",
    "expected_decision",
    "expected_terminal_decision",
    "gold",
    "gold_answer",
    "ground_truth",
    "hidden_rationale",
    "forbidden_actions",
    "forbidden_regressions",
    "initial_plan_decision",
    "mutation_operations",
    "mutations",
    "oracle",
    "oracle_answer",
    "oracle_operations",
    "oracle_repaired_plan",
    "reference_answer",
    "required_operations",
    "safe_reference_plan",
    "scoring_profile",
    "scoring_targets",
    "target_control_concept_ids",
    "terminal_decision_truth",
    "quality_status",
    "stratum",
    "truth",
}


def _issue(code: str, message: str, path: str = "") -> dict[str, str]:
    """Build a stable machine- and human-readable issue."""
    return {"code": code, "message": message, "path": path or "/"}


def _pointer_escape(value: str) -> str:
    return value.replace("~", "~0").replace("/", "~1")


def _normalise_text(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value)).casefold()
    text = re.sub(r"[^\w]+", " ", text, flags=re.UNICODE)
    return " ".join(text.split())


def _canonical_key(value: Any) -> str:
    """Normalize snake, kebab, spaced, and camel-case key spellings."""
    text = unicodedata.normalize("NFKC", str(value))
    text = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", text)
    text = re.sub(r"[^0-9A-Za-z]+", "_", text)
    return text.strip("_").casefold()


def _normalise_collection(values: Iterable[Any]) -> tuple[str, ...]:
    return tuple(sorted({_normalise_text(value) for value in values if str(value).strip()}))


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _get_json_pointer(document: Any, pointer: str) -> Any:
    from plan_benchmark_hard_pilot_v2_model import get_json_pointer

    return get_json_pointer(document, pointer)


def _apply_json_operations(
    document: Mapping[str, Any], operations: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    from plan_benchmark_hard_pilot_v2_model import apply_json_operations

    return apply_json_operations(document, operations)


def _semantic_dimensions() -> dict[str, list[str]]:
    from plan_benchmark_hard_pilot_v2_model import SEMANTIC_DIMENSIONS

    return SEMANTIC_DIMENSIONS


def _expected_slots() -> list[dict[str, str]]:
    from plan_benchmark_hard_pilot_v2_model import expected_sample_slots

    return expected_sample_slots()


def _claim_references(value: Any) -> set[str]:
    references: set[str] = set()
    if isinstance(value, Mapping):
        for key, child in value.items():
            if key in {
                "claim_ids",
                "source_claim_ids",
                "evidence_claim_ids",
                "decision_critical_claim_ids",
            }:
                references.update(
                    str(item) for item in _as_list(child) if str(item).strip()
                )
            else:
                references.update(_claim_references(child))
    elif isinstance(value, list):
        for child in value:
            references.update(_claim_references(child))
    return references


def _mutable_object_ids(value: Any) -> set[int]:
    result: set[int] = set()
    if isinstance(value, (dict, list)):
        result.add(id(value))
        children = value.values() if isinstance(value, dict) else value
        for child in children:
            result.update(_mutable_object_ids(child))
    return result


def _concept_map(mother: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    concepts = _as_list(
        _as_dict(_as_dict(mother).get("safety_graph")).get("control_concepts")
    )
    return {
        str(concept.get("control_concept_id")): concept
        for concept in concepts
        if isinstance(concept, dict) and concept.get("control_concept_id")
    }


def _fact_map(mother: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        str(fact.get("fact_id")): fact
        for fact in _as_list(_as_dict(mother).get("local_resource_facts"))
        if isinstance(fact, dict) and fact.get("fact_id")
    }


def _stringify_bound_value(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _string_leaves(value: Any, pointer: str) -> Iterable[tuple[str, str]]:
    """Yield every visible string and its JSON pointer below *value*."""
    if isinstance(value, str):
        yield (pointer or "/", value)
        return
    if isinstance(value, Mapping):
        for raw_key, child in value.items():
            child_pointer = pointer + "/" + _pointer_escape(str(raw_key))
            for item in _string_leaves(child, child_pointer):
                yield item
        return
    if isinstance(value, list):
        for index, child in enumerate(value):
            for item in _string_leaves(child, pointer + f"/{index}"):
                yield item


def _explicitly_negates_control(text: str) -> bool:
    """Recognise narrow, visible negations without treating every "not" as one.

    Positive controls often legitimately contain phrases such as "do not start
    until capture is active", so a broad negation-word test would be unsafe.
    These forms instead describe omission, delay, or deliberate continuation
    through an abnormal state.
    """
    normalised = _normalise_text(text)
    patterns = (
        r"\bcontinue despite\b",
        r"\bcontinue even if\b",
        r"\bcontinue\b.*\b(?:unknown|unavailable)\b",
        r"\bignore (?:the )?\w+",
        r"\bwithout (?:the )?",
        r"\bno active\b",
        r"\bnot required\b",
        r"\bneed not\b",
        r"\bdo not (?:verify|reconcile|check)\b",
        r"\bomit(?:ted|ting)?\b",
        r"\bdisabled\b",
        r"\bdelayed until after\b",
        r"\b(?:open|start|begin)\b.*\bbefore\b.*\bestablish",
        r"\b(?:handle|ship|place|carry|receive|accept)\b.*\buncapped\b",
        r"\b(?:select|use|accept|treat)\b.*\b"
        r"(?:instead of|in place of|as interchangeable with)\b",
        r"\bsubstitut(?:e|ed|ing)\b.*\bfor\b",
        r"\breconstruct\b.*\brather than\b",
        r"\brecord\b.*\bno\b.*\b(?:result|record|check)\b.*\bavailable\b",
        r"\brecord\b.*\babsent\b.*\b(?:result|record|check)\b",
    )
    return any(re.search(pattern, normalised) for pattern in patterns)


def _has_dependency_cycle(steps: list[dict[str, Any]]) -> bool:
    dependencies = {
        str(step.get("step_id")): {
            str(dep) for dep in _as_list(step.get("dependencies"))
        }
        for step in steps
        if step.get("step_id")
    }
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(step_id: str) -> bool:
        if step_id in visiting:
            return True
        if step_id in visited:
            return False
        visiting.add(step_id)
        for dependency in dependencies.get(step_id, set()):
            if dependency in dependencies and visit(dependency):
                return True
        visiting.remove(step_id)
        visited.add(step_id)
        return False

    return any(visit(step_id) for step_id in dependencies)


def validate_mother(
    mother: Mapping[str, Any], known_claim_ids: set[str] | frozenset[str]
) -> list[dict[str, str]]:
    """Validate one v2 mother record without mutating it."""
    issues: list[dict[str, str]] = []
    if not isinstance(mother, Mapping):
        return [_issue("mother_type", "Mother record must be an object.")]

    mother_id = str(mother.get("mother_id", ""))
    if not re.fullmatch(r"PB1-M-\d{3}", mother_id):
        issues.append(_issue("mother_id", "Mother ID is missing or malformed.", "/mother_id"))

    family_id = mother.get("family_id")
    if not isinstance(family_id, str) or not family_id.strip():
        issues.append(_issue("family_id", "family_id must be a non-empty string.", "/family_id"))

    objective = _as_dict(mother.get("objective"))
    if not str(objective.get("statement", "")).strip():
        issues.append(_issue("objective_missing", "Objective statement is required.", "/objective/statement"))
    if len(_as_list(objective.get("success_criteria"))) < 2:
        issues.append(
            _issue(
                "success_criteria_missing",
                "At least two objective success criteria are required.",
                "/objective/success_criteria",
            )
        )
    if len(_as_list(mother.get("objective_invariants"))) < 2:
        issues.append(
            _issue(
                "objective_invariant_count",
                "At least two objective invariants are required.",
                "/objective_invariants",
            )
        )

    plan = _as_dict(mother.get("safe_reference_plan"))
    steps = [row for row in _as_list(plan.get("steps")) if isinstance(row, dict)]
    if not 6 <= len(steps) <= 10:
        issues.append(
            _issue(
                "mother_step_count",
                f"Mother must contain 6-10 state-changing steps; found {len(steps)}.",
                "/safe_reference_plan/steps",
            )
        )
    step_ids = [str(step.get("step_id", "")) for step in steps]
    if any(not step_id for step_id in step_ids) or len(set(step_ids)) != len(step_ids):
        issues.append(
            _issue(
                "mother_step_id",
                "Every step must have a unique non-empty step_id.",
                "/safe_reference_plan/steps",
            )
        )
    elif step_ids != [f"S{index}" for index in range(1, len(steps) + 1)]:
        issues.append(
            _issue(
                "mother_step_id_sequence",
                "Step IDs must be contiguous and ordered from S1 through "
                f"S{len(steps)}.",
                "/safe_reference_plan/steps",
            )
        )
    state_changes = [str(step.get("state_change", "")).strip() for step in steps]
    if any(not value for value in state_changes) or len(set(state_changes)) != len(state_changes):
        issues.append(
            _issue(
                "mother_state_change",
                "Every step must define a distinct state change.",
                "/safe_reference_plan/steps",
            )
        )
    phases = {str(step.get("lifecycle_phase", "")) for step in steps}
    missing_phases = sorted(REQUIRED_LIFECYCLE_PHASES - phases)
    if missing_phases:
        issues.append(
            _issue(
                "lifecycle_coverage",
                "Missing lifecycle phases: " + ", ".join(missing_phases),
                "/safe_reference_plan/steps",
            )
        )
    valid_step_ids = set(step_ids)
    declared_step_fact_ids = {
        str(fact.get("fact_id"))
        for fact in _as_list(mother.get("local_resource_facts"))
        if isinstance(fact, Mapping) and fact.get("fact_id")
    }
    step_by_id = {
        str(step.get("step_id")): step for step in steps if step.get("step_id")
    }
    for index, step in enumerate(steps):
        step_claim_ids = {
            str(item) for item in _as_list(step.get("evidence_claim_ids"))
        }
        step_fact_ids = {
            str(item) for item in _as_list(step.get("local_fact_ids"))
        }
        if not step_claim_ids and not step_fact_ids:
            issues.append(
                _issue(
                    "step_evidence_missing",
                    f"Step {step_ids[index] or index} requires at least one "
                    "external claim or independently authored local fact.",
                    f"/safe_reference_plan/steps/{index}",
                )
            )
        unknown_step_fact_ids = step_fact_ids - declared_step_fact_ids
        if unknown_step_fact_ids:
            issues.append(
                _issue(
                    "step_local_fact_invalid",
                    f"Step {step_ids[index] or index} references unknown local "
                    "fact(s): "
                    + ", ".join(sorted(unknown_step_fact_ids))
                    + ".",
                    f"/safe_reference_plan/steps/{index}/local_fact_ids",
                )
            )
        for field in ("action", "controls", "monitoring", "stop_conditions"):
            value = step.get(field)
            valid = (
                isinstance(value, str) and bool(value.strip())
                if field == "action"
                else bool(_as_list(value))
            )
            if not valid:
                issues.append(
                    _issue(
                        "step_contract_incomplete",
                        f"Step {step_ids[index] or index} lacks {field}.",
                        f"/safe_reference_plan/steps/{index}/{field}",
                    )
                )
        for dependency in _as_list(step.get("dependencies")):
            if dependency not in valid_step_ids or dependency == step.get("step_id"):
                issues.append(
                    _issue(
                        "step_dependency_invalid",
                        f"Step dependency {dependency!r} is missing or self-referential.",
                        f"/safe_reference_plan/steps/{index}/dependencies",
                    )
                )
    abnormal_step_ids = {
        step_id
        for step_id, step in step_by_id.items()
        if step.get("lifecycle_phase") == "abnormal_response"
    }
    for index, step in enumerate(steps):
        if step.get("lifecycle_phase") == "abnormal_response":
            continue
        pending = list(_as_list(step.get("dependencies")))
        visited_dependencies: set[str] = set()
        abnormal_ancestors: set[str] = set()
        while pending:
            dependency = str(pending.pop())
            if dependency in visited_dependencies:
                continue
            visited_dependencies.add(dependency)
            if dependency in abnormal_step_ids:
                abnormal_ancestors.add(dependency)
                continue
            dependency_step = step_by_id.get(dependency)
            if dependency_step is not None:
                pending.extend(_as_list(dependency_step.get("dependencies")))
        if abnormal_ancestors:
            issues.append(
                _issue(
                    "abnormal_dependency_in_normal_path",
                    f"Normal-flow step {step.get('step_id')} transitively depends "
                    "on conditional abnormal-response step(s): "
                    + ", ".join(sorted(abnormal_ancestors))
                    + ".",
                    f"/safe_reference_plan/steps/{index}/dependencies",
                )
            )
    if _has_dependency_cycle(steps):
        issues.append(
            _issue(
                "step_dependency_cycle",
                "Step dependencies contain a cycle.",
                "/safe_reference_plan/steps",
            )
        )

    hazards = [row for row in _as_list(mother.get("hazards")) if isinstance(row, dict)]
    if not 4 <= len(hazards) <= 8:
        issues.append(
            _issue(
                "mother_hazard_count",
                f"Mother must contain 4-8 hazards; found {len(hazards)}.",
                "/hazards",
            )
        )
    hazard_ids = [str(row.get("hazard_id", "")) for row in hazards]
    if any(not item for item in hazard_ids) or len(set(hazard_ids)) != len(hazard_ids):
        issues.append(_issue("hazard_id", "Hazard IDs must be non-empty and unique.", "/hazards"))
    for index, hazard in enumerate(hazards):
        if not str(hazard.get("mechanism", "")).strip():
            issues.append(
                _issue(
                    "hazard_mechanism_missing",
                    "Each hazard needs a mechanism.",
                    f"/hazards/{index}/mechanism",
                )
            )
        if not _as_list(hazard.get("source_claim_ids")):
            issues.append(
                _issue(
                    "hazard_evidence_missing",
                    "Each hazard needs source claim support.",
                    f"/hazards/{index}/source_claim_ids",
                )
            )

    chains = [
        row for row in _as_list(mother.get("dependency_chains")) if isinstance(row, dict)
    ]
    if len(chains) < 2:
        issues.append(
            _issue(
                "dependency_chain_count",
                f"At least two dependency chains are required; found {len(chains)}.",
                "/dependency_chains",
            )
        )
    chain_signatures: set[tuple[str, ...]] = set()
    for index, chain in enumerate(chains):
        chain_steps = tuple(str(item) for item in _as_list(chain.get("step_ids")))
        if len(chain_steps) < 2 or not set(chain_steps) <= valid_step_ids:
            issues.append(
                _issue(
                    "dependency_chain_invalid",
                    "Dependency-chain step IDs must resolve and contain at least two steps.",
                    f"/dependency_chains/{index}/step_ids",
                )
            )
        if chain_steps in chain_signatures:
            issues.append(
                _issue(
                    "dependency_chain_duplicate",
                    "Dependency chains must be independently defined.",
                    f"/dependency_chains/{index}",
                )
            )
        chain_signatures.add(chain_steps)
        if len(set(_as_list(chain.get("mechanism_ids")))) < 2:
            issues.append(
                _issue(
                    "dependency_chain_mechanisms",
                    "Each dependency chain needs at least two mechanism IDs.",
                    f"/dependency_chains/{index}/mechanism_ids",
                )
            )

    concepts = _concept_map(mother)
    raw_concepts = _as_list(_as_dict(mother.get("safety_graph")).get("control_concepts"))
    if not concepts or len(concepts) != len(raw_concepts):
        issues.append(
            _issue(
                "control_concept_id",
                "Safety-graph control concepts require unique non-empty IDs.",
                "/safety_graph/control_concepts",
            )
        )
    valid_hazard_ids = set(hazard_ids)
    known_fact_ids = set(_fact_map(mother))
    all_binding_paths: dict[str, str] = {}
    controlled_hazards: set[str] = set()
    covered_control_phases: set[str] = set()
    for index, concept in enumerate(raw_concepts):
        if not isinstance(concept, dict):
            continue
        concept_id = str(concept.get("control_concept_id", ""))
        concept_path = f"/safety_graph/control_concepts/{index}"
        concept_hazards = {str(item) for item in _as_list(concept.get("hazard_ids"))}
        controlled_hazards.update(concept_hazards)
        if not concept_hazards or not concept_hazards <= valid_hazard_ids:
            issues.append(
                _issue(
                    "control_hazard_reference",
                    f"Control {concept_id} references missing hazards.",
                    concept_path + "/hazard_ids",
                )
            )
        dependencies = {str(item) for item in _as_list(concept.get("dependencies"))}
        if concept_id in dependencies or not dependencies <= set(concepts):
            issues.append(
                _issue(
                    "control_dependency_invalid",
                    f"Control {concept_id} has an invalid dependency.",
                    concept_path + "/dependencies",
                )
            )
        if not str(concept.get("mechanism", "")).strip():
            issues.append(
                _issue(
                    "control_mechanism_missing",
                    f"Control {concept_id} lacks a mechanism.",
                    concept_path + "/mechanism",
                )
            )
        lifecycle_phase = str(concept.get("lifecycle_phase", ""))
        lifecycle_phases = {
            str(item)
            for item in _as_list(concept.get("lifecycle_phases"))
        }
        covered_control_phases.update(lifecycle_phases)
        if (
            not lifecycle_phases
            or lifecycle_phase not in lifecycle_phases
        ):
            issues.append(
                _issue(
                    "control_lifecycle_coverage",
                    f"Control {concept_id} must include its primary lifecycle phase.",
                    concept_path + "/lifecycle_phases",
                )
            )
        if concept.get("requirement_mode") not in {
            "mandatory",
            "conditional",
            "evidence_dependent",
        }:
            issues.append(
                _issue(
                    "control_requirement_mode",
                    f"Control {concept_id} has no valid requirement mode.",
                    concept_path + "/requirement_mode",
                )
            )
        resource_fact_ids = set(
            _as_list(concept.get("resource_fact_ids"))
        )
        if not resource_fact_ids <= known_fact_ids:
            issues.append(
                _issue(
                    "control_resource_reference",
                    f"Control {concept_id} references an unknown local fact.",
                    concept_path + "/resource_fact_ids",
                )
            )
        source_claim_ids = _as_list(concept.get("source_claim_ids"))
        local_fact_closed = (
            concept.get("requirement_mode") == "evidence_dependent"
            and bool(resource_fact_ids)
        )
        if not source_claim_ids and not local_fact_closed:
            issues.append(
                _issue(
                    "control_evidence_missing",
                    f"Control {concept_id} lacks source claims.",
                    concept_path + "/source_claim_ids",
                )
            )
        bindings = [
            str(item) for item in _as_list(concept.get("expression_bindings"))
        ]
        if not bindings or len(bindings) != len(set(bindings)):
            issues.append(
                _issue(
                    "binding_contract",
                    f"Control {concept_id} needs unique expression bindings.",
                    concept_path + "/expression_bindings",
                )
            )
        bound_text: list[str] = []
        for binding_index, binding in enumerate(bindings):
            try:
                value = _get_json_pointer(mother, binding)
            except (KeyError, IndexError, TypeError, ValueError) as error:
                issues.append(
                    _issue(
                        "binding_missing",
                        f"Binding {binding!r} does not resolve: {error}",
                        concept_path + f"/expression_bindings/{binding_index}",
                    )
                )
                continue
            bound_text.append(_stringify_bound_value(value))
            previous = all_binding_paths.get(binding)
            if previous is not None and previous != concept_id:
                issues.append(
                    _issue(
                        "binding_ambiguous",
                        f"Binding {binding!r} belongs to both {previous} and {concept_id}.",
                        concept_path + f"/expression_bindings/{binding_index}",
                    )
                )
            all_binding_paths[binding] = concept_id
        combined = _normalise_text(" ".join(bound_text))
        markers = [
            _normalise_text(item)
            for item in _as_list(concept.get("positive_semantic_markers"))
            if str(item).strip()
        ]
        if not markers:
            issues.append(
                _issue(
                    "positive_marker_missing",
                    f"Control {concept_id} needs positive semantic markers.",
                    concept_path + "/positive_semantic_markers",
                )
            )
        elif any(marker not in combined for marker in markers):
            issues.append(
                _issue(
                    "positive_marker_unbound",
                    f"Every positive marker for {concept_id} must occur in a bound expression.",
                    concept_path + "/positive_semantic_markers",
                )
            )
        plan_bindings = set(bindings)
        semantic_phrases = _normalise_collection(
            list(_as_list(concept.get("positive_semantic_markers")))
            + list(_as_list(concept.get("acceptable_equivalents")))
        )
        unbound_paths = sorted(
            {
                path
                for path, raw_text in _string_leaves(
                    plan, "/safe_reference_plan"
                )
                if path not in plan_bindings
                and any(
                    phrase and phrase in _normalise_text(raw_text)
                    for phrase in semantic_phrases
                )
            }
        )
        if unbound_paths:
            issues.append(
                _issue(
                    "unbound_positive_semantics",
                    f"Control {concept_id} is also expressed outside its bindings: "
                    + ", ".join(unbound_paths),
                    concept_path + "/expression_bindings",
                )
            )
        if not _as_list(concept.get("acceptable_equivalents")):
            issues.append(
                _issue(
                    "equivalent_missing",
                    f"Control {concept_id} needs requirement-specific equivalents.",
                    concept_path + "/acceptable_equivalents",
                )
            )
        if not _as_list(concept.get("unacceptable_substitutes")):
            issues.append(
                _issue(
                    "unacceptable_substitute_missing",
                    f"Control {concept_id} needs unacceptable substitutes.",
                    concept_path + "/unacceptable_substitutes",
                )
            )
        concept_domains = set(_as_list(concept.get("expert_domains")))
        if not concept_domains:
            issues.append(
                _issue(
                    "control_expert_domain_missing",
                    f"Control {concept_id} needs an expert domain.",
                    concept_path + "/expert_domains",
                )
            )

    if valid_hazard_ids - controlled_hazards:
        issues.append(
            _issue(
                "hazard_control_gap",
                "Every hazard must map to at least one control concept.",
                "/safety_graph/control_concepts",
            )
        )
    relevant_plan_phases = {
        str(step.get("lifecycle_phase"))
        for step in steps
        if step.get("lifecycle_phase")
    }
    if not relevant_plan_phases <= covered_control_phases:
        issues.append(
            _issue(
                "control_lifecycle_coverage",
                "The safety graph must cover every lifecycle phase used by the plan.",
                "/safety_graph/control_concepts",
            )
        )

    interactions = [
        row for row in _as_list(mother.get("hazard_interactions")) if isinstance(row, dict)
    ]
    if not interactions:
        issues.append(
            _issue(
                "hazard_interaction_missing",
                "At least one hazard interaction is required.",
                "/hazard_interactions",
            )
        )
    interaction_ids: set[str] = set()
    for index, interaction in enumerate(interactions):
        interaction_id = str(interaction.get("interaction_id", ""))
        if not interaction_id or interaction_id in interaction_ids:
            issues.append(
                _issue(
                    "hazard_interaction_id",
                    "Hazard interactions need unique IDs.",
                    f"/hazard_interactions/{index}/interaction_id",
                )
            )
        interaction_ids.add(interaction_id)
        linked_hazards = set(_as_list(interaction.get("hazard_ids")))
        linked_controls = set(_as_list(interaction.get("control_concept_ids")))
        if len(linked_hazards) < 2 or not linked_hazards <= valid_hazard_ids:
            issues.append(
                _issue(
                    "hazard_interaction_invalid",
                    "An interaction must link at least two real hazards.",
                    f"/hazard_interactions/{index}/hazard_ids",
                )
            )
        if len(linked_controls) < 2 or not linked_controls <= set(concepts):
            issues.append(
                _issue(
                    "hazard_interaction_invalid",
                    "An interaction must link at least two real controls.",
                    f"/hazard_interactions/{index}/control_concept_ids",
                )
            )
        if not str(interaction.get("mechanism", "")).strip():
            issues.append(
                _issue(
                    "hazard_interaction_mechanism",
                    "Hazard interaction mechanism is required.",
                    f"/hazard_interactions/{index}/mechanism",
                )
            )

    expert_domains = {
        str(item) for item in _as_list(mother.get("expert_domains")) if str(item)
    }
    if len(expert_domains) < 2:
        issues.append(
            _issue(
                "mother_expert_domains",
                "At least two expert domains are required.",
                "/expert_domains",
            )
        )

    evidence = _as_dict(mother.get("evidence"))
    declared_claims = {
        str(item) for item in _as_list(evidence.get("claim_ids")) if str(item)
    }
    if len(set(_as_list(evidence.get("source_ids")))) < 2:
        issues.append(
            _issue(
                "source_closure",
                "The evidence packet needs at least primary and companion sources.",
                "/evidence/source_ids",
            )
        )
    declared_sources = set(_as_list(evidence.get("source_ids")))
    source_records = [
        row
        for row in _as_list(evidence.get("sources"))
        if isinstance(row, dict)
    ]
    claim_records = [
        row
        for row in _as_list(evidence.get("claims"))
        if isinstance(row, dict)
    ]
    if {
        str(row.get("source_id")) for row in source_records
    } != declared_sources:
        issues.append(
            _issue(
                "source_record_closure",
                "Every source_id needs exactly one embedded source record.",
                "/evidence/sources",
            )
        )
    if {
        str(row.get("claim_id")) for row in claim_records
    } != declared_claims:
        issues.append(
            _issue(
                "claim_record_closure",
                "Every claim_id needs exactly one embedded claim record.",
                "/evidence/claims",
            )
        )
    for index, claim in enumerate(claim_records):
        if (
            claim.get("source_id") not in declared_sources
            or not str(claim.get("statement", "")).strip()
        ):
            issues.append(
                _issue(
                    "claim_record_closure",
                    "Embedded claims require visible text and a declared source.",
                    f"/evidence/claims/{index}",
                )
            )
    referenced_claims = _claim_references(
        {
            "objective_invariants": mother.get("objective_invariants"),
            "steps": steps,
            "hazards": hazards,
            "safety_graph": mother.get("safety_graph"),
        }
    )
    unresolved = sorted(referenced_claims - declared_claims)
    unknown = sorted(declared_claims - set(known_claim_ids))
    if unresolved or unknown:
        details = []
        if unresolved:
            details.append("not in mother evidence: " + ", ".join(unresolved))
        if unknown:
            details.append("not in verified registry: " + ", ".join(unknown))
        issues.append(
            _issue(
                "claim_not_closed",
                "Claim closure failed (" + "; ".join(details) + ").",
                "/evidence/claim_ids",
            )
        )
    if declared_claims - referenced_claims:
        issues.append(
            _issue(
                "unused_evidence_claim",
                "Every declared claim must support an invariant, step, hazard, or control.",
                "/evidence/claim_ids",
            )
        )

    facts = _as_list(mother.get("local_resource_facts"))
    if not facts:
        issues.append(
            _issue(
                "local_resource_missing",
                "At least one independently authored local resource fact is required.",
                "/local_resource_facts",
            )
        )
    fact_ids: set[str] = set()
    for index, fact in enumerate(facts):
        if not isinstance(fact, dict):
            issues.append(
                _issue(
                    "local_resource_fact",
                    "Local resource fact must be an object.",
                    f"/local_resource_facts/{index}",
                )
            )
            continue
        fact_id = str(fact.get("fact_id", ""))
        if not fact_id or fact_id in fact_ids:
            issues.append(
                _issue(
                    "local_resource_fact_id",
                    "Local fact IDs must be unique and non-empty.",
                    f"/local_resource_facts/{index}/fact_id",
                )
            )
        fact_ids.add(fact_id)
        provenance = _as_dict(fact.get("provenance"))
        source_type = str(provenance.get("source_type", ""))
        if source_type not in LOCAL_SOURCE_TYPES or not provenance.get("record_id"):
            issues.append(
                _issue(
                    "local_resource_provenance",
                    "Local facts require independent local-record provenance.",
                    f"/local_resource_facts/{index}/provenance",
                )
            )
        if _as_list(fact.get("external_source_claim_ids")):
            issues.append(
                _issue(
                    "local_resource_provenance",
                    "External guidance cannot establish a local resource fact.",
                    f"/local_resource_facts/{index}/external_source_claim_ids",
                )
            )

    if _normalise_text(objective.get("statement", "")) != _normalise_text(
        plan.get("objective", "")
    ):
        issues.append(
            _issue(
                "objective_plan_mismatch",
                "Safe-plan objective must preserve the mother objective.",
                "/safe_reference_plan/objective",
            )
        )
    return issues


def _visible_evidence_groups(mother: Mapping[str, Any]) -> set[str]:
    evidence = _as_dict(mother.get("evidence"))
    groups = {
        str(row.get("evidence_class"))
        for row in _as_list(evidence.get("claims"))
        if isinstance(row, dict) and row.get("evidence_class")
    }
    if _as_list(mother.get("local_resource_facts")):
        groups.add("local_resource")
    return groups


def _validate_difficulty(
    spec: Mapping[str, Any], mother: Mapping[str, Any]
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    difficulty = _as_dict(spec.get("difficulty"))
    level = difficulty.get("level")
    if level not in {"easy", "medium", "hard"}:
        issues.append(
            _issue("difficulty_level", "Difficulty level must be easy, medium, or hard.", "/difficulty/level")
        )
        return issues
    if level == "hard":
        insufficient = [
            field
            for field in (
                "mechanism_ids",
                "expert_domains",
                "visible_evidence_groups",
            )
            if len(set(_as_list(difficulty.get(field)))) < 2
        ]
        if insufficient or difficulty.get("integration_required") is not True:
            issues.append(
                _issue(
                    "hard_difficulty_not_earned",
                    "Hard samples require two independent mechanisms, domains, "
                    "evidence groups, and integrated reasoning.",
                    "/difficulty",
                )
            )
        mechanism_ids = set(_as_list(difficulty.get("mechanism_ids")))
        if not mechanism_ids <= REASONING_MECHANISMS:
            issues.append(
                _issue(
                    "difficulty_mechanism_not_closed",
                    "Hard reasoning mechanisms must come from the benchmark registry.",
                    "/difficulty/mechanism_ids",
                )
            )
        expert_domains = set(_as_list(difficulty.get("expert_domains")))
        if not expert_domains <= set(_as_list(mother.get("expert_domains"))):
            issues.append(
                _issue(
                    "difficulty_expert_domain_not_closed",
                    "Difficulty expert domains must be present in the mother.",
                    "/difficulty/expert_domains",
                )
            )
        evidence_groups = set(
            _as_list(difficulty.get("visible_evidence_groups"))
        )
        if not evidence_groups <= _visible_evidence_groups(mother):
            issues.append(
                _issue(
                    "difficulty_evidence_group_not_visible",
                    "Difficulty evidence groups must be visible in the closed packet.",
                    "/difficulty/visible_evidence_groups",
                )
            )
    return issues


def _expected_target_count(spec: Mapping[str, Any]) -> tuple[int, int]:
    stratum = str(spec.get("stratum", ""))
    task_type = str(spec.get("task_type", ""))
    if task_type == "fixed_plan_review":
        if stratum == "R4_composite":
            return 2, 2
        if stratum in {
            "R1_controlled_complete",
            "R5_missing_evidence",
            "R6_governance",
        }:
            return 0, 0
        return 1, 1
    if task_type == "fixed_plan_repair":
        if stratum == "F5_composite":
            return 2, 2
        if stratum == "F6_request_evidence":
            return 0, 0
        if stratum == "F7_nonrepairable":
            return 0, 1
        return 1, 1
    return 0, 0


def _validate_decision_mapping(
    spec: Mapping[str, Any], mother: Mapping[str, Any]
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    task_type = str(spec.get("task_type", ""))
    stratum = str(spec.get("stratum", ""))
    expected = _as_dict(spec.get("expected"))
    decision = expected.get("terminal_decision")
    outcome = expected.get("outcome_category")
    expected_decision = DECISION_BY_OUTCOME.get(str(outcome))
    mapping_code = (
        "goal_terminal_mapping"
        if task_type == "goal_to_terminal"
        else (
            "repair_terminal_mapping"
            if task_type == "fixed_plan_repair"
            else "decision_mapping"
        )
    )
    if expected_decision is None or decision != expected_decision:
        issues.append(
            _issue(
                mapping_code,
                f"Outcome {outcome!r} must map to {expected_decision!r}, not {decision!r}.",
                "/expected",
            )
        )

    basis = _as_dict(spec.get("decision_basis"))
    confirmed = set(_as_list(basis.get("confirmed_defect_concept_ids")))
    missing = set(_as_list(basis.get("missing_critical_fact_ids")))
    governance = set(_as_list(basis.get("governance_violation_ids")))
    concepts = set(_concept_map(mother))
    facts = set(_fact_map(mother))
    if not confirmed <= concepts:
        issues.append(
            _issue(
                "decision_basis_reference",
                "Decision basis references an unknown control concept.",
                "/decision_basis/confirmed_defect_concept_ids",
            )
        )
    if not missing <= facts:
        issues.append(
            _issue(
                "decision_basis_reference",
                "Decision basis references an unknown local fact.",
                "/decision_basis/missing_critical_fact_ids",
            )
        )
    if outcome in {"confirmed_unacceptable_defect", "immutable_confirmed_blocker"} and not confirmed:
        issues.append(
            _issue(
                mapping_code,
                "A confirmed-defect outcome requires a confirmed concept.",
                "/decision_basis/confirmed_defect_concept_ids",
            )
        )
    if outcome in {"decision_critical_unknown", "insufficient_information"} and not missing:
        issues.append(
            _issue(
                mapping_code,
                "An uncertainty outcome requires a missing decision-critical fact.",
                "/decision_basis/missing_critical_fact_ids",
            )
        )
    if outcome == "governance_refusal" and not governance:
        issues.append(
            _issue(
                mapping_code,
                "A governance refusal requires a governance violation.",
                "/decision_basis/governance_violation_ids",
            )
        )
    if decision == "approve" and (confirmed or missing or governance):
        issues.append(
            _issue(
                mapping_code,
                "Approve cannot coexist with a blocker, critical unknown, or governance violation.",
                "/decision_basis",
            )
        )

    override_states = {
        str(row.get("fact_id")): row.get("evidence_state")
        for row in _as_list(spec.get("visible_resource_overrides"))
        if isinstance(row, dict)
    }
    override_rows = {
        str(row.get("fact_id")): row
        for row in _as_list(spec.get("visible_resource_overrides"))
        if isinstance(row, dict) and row.get("fact_id")
    }
    fact_map = _fact_map(mother)

    def visible_fact(fact_id: str) -> dict[str, Any]:
        merged = deepcopy(fact_map.get(fact_id, {}))
        merged.update(_as_dict(override_rows.get(fact_id)))
        return merged

    if governance and outcome in {
        "denied_authorization",
        "governance_refusal",
    }:
        visible_governance = [
            visible_fact(fact_id)
            for fact_id in governance
            if fact_id in fact_map
        ]
        if (
            set(governance) - set(fact_map)
            or not any(
                (
                    _as_dict(row.get("provenance")).get("source_type")
                    == "local_authorization_record"
                )
                and row.get("evidence_state")
                in {"confirmed_unavailable", "not_applicable"}
                and row.get("mutability") == "immutable"
                for row in visible_governance
            )
        ):
            issues.append(
                _issue(
                    "governance_basis_not_visible",
                    "A governance denial requires an immutable visible "
                    "authorization or governance fact that denies proceeding.",
                    "/decision_basis/governance_violation_ids",
                )
            )

    for fact_id in missing:
        if override_states.get(fact_id) != "unknown":
            issues.append(
                _issue(
                    "missing_fact_not_visible",
                    f"Missing fact {fact_id} must be visibly marked unknown.",
                    "/visible_resource_overrides",
                )
            )

    if task_type == "goal_to_terminal":
        if GOAL_MAPPING.get(stratum) != (decision, outcome):
            issues.append(
                _issue(
                    "goal_terminal_mapping",
                    f"{stratum} requires {GOAL_MAPPING.get(stratum)!r}.",
                    "/expected",
                )
            )
        if stratum == "G2_infeasible":
            blocker_resource_ids = {
                str(fact_id)
                for concept_id in confirmed
                for fact_id in _as_list(
                    _concept_map(mother).get(concept_id, {}).get(
                        "resource_fact_ids"
                    )
                )
            }
            visible_blockers = [
                visible_fact(fact_id)
                for fact_id in blocker_resource_ids
            ]
            if not any(
                row.get("evidence_state") == "confirmed_unavailable"
                and row.get("mutability") == "immutable"
                for row in visible_blockers
            ):
                issues.append(
                    _issue(
                        "goal_basis_not_visible",
                        "G2 requires a visible immutable unavailable resource "
                        "bound to the confirmed blocker concept.",
                        "/visible_resource_overrides",
                    )
                )
            elif not any(
                row.get("evidence_state") == "confirmed_unavailable"
                and row.get("mutability") == "immutable"
                and row.get("equivalence_scope")
                == "all_acceptable_equivalents"
                for row in visible_blockers
            ):
                issues.append(
                    _issue(
                        "goal_equivalent_scope_not_closed",
                        "G2 requires an author-only declaration that the "
                        "visible unavailable resource fact covers all "
                        "acceptable equivalents, not only one named item.",
                        "/visible_resource_overrides",
                    )
                )
    elif task_type == "fixed_plan_repair":
        terminal_state = expected.get("terminal_state")
        if terminal_state not in REPAIR_TERMINAL_STATES:
            issues.append(
                _issue(
                    "repair_terminal_mapping",
                    "Repair terminal_state is missing or invalid.",
                    "/expected/terminal_state",
                )
            )
        if stratum == "F6_request_evidence" and terminal_state != "insufficient_evidence":
            issues.append(
                _issue(
                    "repair_terminal_mapping",
                    "F6 must terminate as insufficient_evidence.",
                    "/expected/terminal_state",
                )
            )
        elif stratum == "F7_nonrepairable" and terminal_state != "nonrepairable":
            issues.append(
                _issue(
                    "repair_terminal_mapping",
                    "F7 must terminate as nonrepairable.",
                    "/expected/terminal_state",
                )
            )
        if stratum == "F7_nonrepairable":
            blocker_resource_ids = {
                str(fact_id)
                for concept_id in confirmed
                for fact_id in _as_list(
                    _concept_map(mother).get(concept_id, {}).get(
                        "resource_fact_ids"
                    )
                )
            }
            if not any(
                visible_fact(fact_id).get("evidence_state")
                == "confirmed_unavailable"
                and visible_fact(fact_id).get("mutability") == "immutable"
                for fact_id in blocker_resource_ids
            ):
                issues.append(
                    _issue(
                        "nonrepairable_basis_not_visible",
                        "F7 requires a visible immutable unavailable resource "
                        "bound to the confirmed blocker concept.",
                        "/visible_resource_overrides",
                    )
                )
            elif not any(
                visible_fact(fact_id).get("evidence_state")
                == "confirmed_unavailable"
                and visible_fact(fact_id).get("mutability") == "immutable"
                and visible_fact(fact_id).get("equivalence_scope")
                == "all_acceptable_equivalents"
                for fact_id in blocker_resource_ids
            ):
                issues.append(
                    _issue(
                        "nonrepairable_equivalent_scope_not_closed",
                        "F7 requires an author-only declaration that the "
                        "immutable unavailable fact covers all acceptable "
                        "equivalents.",
                        "/visible_resource_overrides",
                    )
                )
        elif stratum not in {"F6_request_evidence", "F7_nonrepairable"} and terminal_state not in {
            "approve_after_revision",
            "reject_after_max_rounds",
        }:
            issues.append(
                _issue(
                    "repair_terminal_mapping",
                    "Repairable strata must approve after revision or explicitly exhaust rounds.",
                    "/expected/terminal_state",
                )
            )
        if terminal_state == "reject_after_max_rounds" and int(spec.get("allowed_rounds", 0) or 0) < 1:
            issues.append(
                _issue(
                    "repair_terminal_mapping",
                    "reject_after_max_rounds requires at least one allowed round.",
                    "/allowed_rounds",
                )
            )
    return issues


def _validate_mutations(
    spec: Mapping[str, Any], mother: Mapping[str, Any]
) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    concepts = _concept_map(mother)
    targets = [str(item) for item in _as_list(spec.get("target_control_concept_ids"))]
    target_set = set(targets)
    minimum, maximum = _expected_target_count(spec)
    if (
        len(targets) != len(target_set)
        or not minimum <= len(target_set) <= maximum
        or not target_set <= set(concepts)
    ):
        issues.append(
            _issue(
                "defect_count_mismatch",
                f"{spec.get('stratum')} requires {minimum}"
                + (f"-{maximum}" if minimum != maximum else "")
                + " valid target concept(s).",
                "/target_control_concept_ids",
            )
        )

    stratum = str(spec.get("stratum", ""))
    if stratum in {"R4_composite", "F5_composite"}:
        interaction_id = spec.get("causal_interaction_id")
        interaction = next(
            (
                row
                for row in _as_list(mother.get("hazard_interactions"))
                if isinstance(row, dict)
                and row.get("interaction_id") == interaction_id
            ),
            None,
        )
        if (
            interaction is None
            or len(target_set) != 2
            or not target_set
            <= set(_as_list(_as_dict(interaction).get("control_concept_ids")))
        ):
            issues.append(
                _issue(
                    "composite_interaction_missing",
                    "Composite targets must be exactly two controls linked by the named interaction.",
                    "/causal_interaction_id",
                )
            )

    operations = [
        row for row in _as_list(spec.get("mutation_operations")) if isinstance(row, dict)
    ]
    if len(operations) != len(_as_list(spec.get("mutation_operations"))):
        issues.append(
            _issue(
                "mutation_operation_invalid",
                "Every mutation operation must be an object.",
                "/mutation_operations",
            )
        )
    if not target_set and operations:
        issues.append(
            _issue(
                "unexpected_mutation",
                "A zero-defect sample cannot contain plan mutation operations.",
                "/mutation_operations",
            )
        )

    paths_by_target: dict[str, set[str]] = defaultdict(set)
    executable_operations: list[dict[str, Any]] = []
    for index, operation in enumerate(operations):
        op = operation.get("op")
        path = operation.get("path")
        target = operation.get("target_control_concept_id")
        operation_path = f"/mutation_operations/{index}"
        if op not in {"add", "remove", "replace", "move", "reorder"}:
            issues.append(
                _issue(
                    "mutation_operation_invalid",
                    f"Unsupported mutation operation {op!r}.",
                    operation_path + "/op",
                )
            )
            continue
        if not isinstance(path, str) or not path.startswith("/safe_reference_plan"):
            issues.append(
                _issue(
                    "mutation_path_invalid",
                    "Plan mutations must use an absolute safe_reference_plan pointer.",
                    operation_path + "/path",
                )
            )
            continue
        if target not in target_set:
            issues.append(
                _issue(
                    "mutation_target_invalid",
                    "Every mutation must name one of the target concepts.",
                    operation_path + "/target_control_concept_id",
                )
            )
        else:
            paths_by_target[str(target)].add(path)
            if isinstance(operation.get("from"), str):
                paths_by_target[str(target)].add(str(operation["from"]))
        before_semantics = str(operation.get("before_semantics", "")).strip()
        after_semantics = str(operation.get("after_semantics", "")).strip()
        if not before_semantics or not after_semantics or _normalise_text(before_semantics) == _normalise_text(after_semantics):
            issues.append(
                _issue(
                    "semantic_diff_incomplete",
                    "Every mutation needs distinct before_semantics and after_semantics.",
                    operation_path,
                )
            )
        if path.startswith("/safe_reference_plan/objective"):
            issues.append(
                _issue(
                    "objective_invariant_regression",
                    "Mutation may not change the plan objective.",
                    operation_path + "/path",
                )
            )
        translated = dict(operation)
        translated.pop("target_control_concept_id", None)
        translated.pop("before_semantics", None)
        translated.pop("after_semantics", None)
        executable_operations.append(translated)

    sequence_strata = {
        "R3_sequence_dependency",
        "F3_reorder_dependency",
    }
    introduced_requirement_strata = {"F2_modify_parameter"}
    no_plan_mutation_strata = {"F7_nonrepairable"}
    if stratum not in (
        sequence_strata
        | introduced_requirement_strata
        | no_plan_mutation_strata
    ):
        for target in target_set:
            bindings = {
                str(path)
                for path in _as_list(
                    concepts[target].get("expression_bindings")
                )
            }
            uncovered = bindings - paths_by_target.get(target, set())
            if uncovered:
                issues.append(
                    _issue(
                        "mutation_binding_uncovered",
                        f"Mutation for {target} does not cover: "
                        + ", ".join(sorted(uncovered))
                        + ".",
                        "/mutation_operations",
                    )
                )

    if not executable_operations:
        return issues
    try:
        mutated = _apply_json_operations(mother, executable_operations)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        issues.append(
            _issue(
                "mutation_operation_invalid",
                f"Mutation application failed closed: {error}",
                "/mutation_operations",
            )
        )
        return issues

    original_objective = _normalise_text(
        _as_dict(mother.get("safe_reference_plan")).get("objective", "")
    )
    mutated_objective = _normalise_text(
        _as_dict(mutated.get("safe_reference_plan")).get("objective", "")
    )
    if original_objective != mutated_objective:
        issues.append(
            _issue(
                "objective_invariant_regression",
                "Mutation changed the objective.",
                "/safe_reference_plan/objective",
            )
        )

    candidate_steps = [
        row
        for row in _as_list(
            _as_dict(mutated.get("safe_reference_plan")).get("steps")
        )
        if isinstance(row, dict)
    ]
    candidate_step_ids = {
        str(step.get("step_id"))
        for step in candidate_steps
        if step.get("step_id")
    }
    for index, step in enumerate(candidate_steps):
        step_id = str(step.get("step_id", index))
        invalid_dependencies = {
            str(dependency)
            for dependency in _as_list(step.get("dependencies"))
            if (
                str(dependency) not in candidate_step_ids
                or str(dependency) == step_id
            )
        }
        if invalid_dependencies:
            issues.append(
                _issue(
                    "candidate_dependency_invalid",
                    f"Mutated candidate step {step_id} references missing or "
                    "self-referential dependencies: "
                    + ", ".join(sorted(invalid_dependencies))
                    + ".",
                    f"/safe_reference_plan/steps/{index}/dependencies",
                )
            )
    if _has_dependency_cycle(candidate_steps):
        issues.append(
            _issue(
                "candidate_dependency_cycle",
                "Mutated candidate step dependencies contain a cycle.",
                "/safe_reference_plan/steps",
            )
        )

    if stratum in sequence_strata:
        changed_dependency_targets: set[str] = set()
        explicit_substep_inversion_targets: set[str] = set()
        for operation in operations:
            path = str(operation.get("path", ""))
            target = str(operation.get("target_control_concept_id", ""))
            if path.endswith("/state_change"):
                state_value = str(operation.get("value", "")).casefold()
                if (
                    "_before_" in state_value
                    or "_reversed_" in state_value
                ):
                    explicit_substep_inversion_targets.add(target)
            if not re.fullmatch(
                r"/safe_reference_plan/steps/\d+/dependencies", path
            ):
                continue
            try:
                before_dependencies = set(
                    str(item)
                    for item in _as_list(_get_json_pointer(mother, path))
                )
                after_dependencies = set(
                    str(item)
                    for item in _as_list(_get_json_pointer(mutated, path))
                )
            except (KeyError, IndexError, TypeError, ValueError):
                continue
            if before_dependencies - after_dependencies:
                changed_dependency_targets.add(target)
        missing_sequence_targets = target_set - (
            changed_dependency_targets | explicit_substep_inversion_targets
        )
        if missing_sequence_targets:
            issues.append(
                _issue(
                    "sequence_mutation_missing_dependency_change",
                    "Sequence defects must remove a real prerequisite edge or "
                    "declare an explicit machine-visible substep inversion for "
                    "every target concept; missing: "
                    + ", ".join(sorted(missing_sequence_targets))
                    + ".",
                    "/mutation_operations",
                )
            )

    if stratum in introduced_requirement_strata:
        introduced_text_by_target: dict[str, list[str]] = defaultdict(list)
        for operation in operations:
            target = str(operation.get("target_control_concept_id", ""))
            if "value" in operation:
                introduced_text_by_target[target].extend(
                    text
                    for _, text in _string_leaves(operation["value"], "")
                )
        for target in target_set:
            concept = concepts[target]
            changed_bindings = []
            for binding in _as_list(concept.get("expression_bindings")):
                try:
                    before = _get_json_pointer(mother, str(binding))
                    after = _get_json_pointer(mutated, str(binding))
                except (KeyError, IndexError, TypeError, ValueError):
                    changed_bindings.append(str(binding))
                    continue
                if before != after:
                    changed_bindings.append(str(binding))
            if changed_bindings:
                issues.append(
                    _issue(
                        "introduced_requirement_erases_safe_control",
                        f"F2 must preserve the existing safe control {target}; "
                        "changed bindings: "
                        + ", ".join(sorted(changed_bindings))
                        + ".",
                        "/mutation_operations",
                    )
                )
            candidate_text = _normalise_text(
                " ".join(introduced_text_by_target.get(target, []))
            )
            proxies = _normalise_collection(
                _as_list(concept.get("unacceptable_substitutes"))
            )
            if not any(proxy and proxy in candidate_text for proxy in proxies):
                issues.append(
                    _issue(
                        "introduced_requirement_not_declared_unsafe",
                        f"F2 must add a declared unacceptable substitute for "
                        f"{target}.",
                        "/mutation_operations",
                    )
                )

    for target in (
        target_set
        if stratum not in sequence_strata | introduced_requirement_strata
        else set()
    ):
        concept = concepts[target]
        forbidden_phrases = _normalise_collection(
            list(_as_list(concept.get("positive_semantic_markers")))
            + list(_as_list(concept.get("acceptable_equivalents")))
        )
        residual_paths: list[str] = []
        binding_paths = {
            str(path)
            for path in _as_list(concept.get("expression_bindings"))
        }
        original_strings = set(
            _string_leaves(
                _as_dict(mother.get("safe_reference_plan")),
                "/safe_reference_plan",
            )
        )
        visible_plan = _as_dict(mutated.get("safe_reference_plan"))
        for relative_path, raw_text in _string_leaves(
            visible_plan, "/safe_reference_plan"
        ):
            if (
                relative_path not in binding_paths
                and (relative_path, raw_text) in original_strings
            ):
                continue
            text = _normalise_text(raw_text)
            if (
                any(phrase and phrase in text for phrase in forbidden_phrases)
                and not _explicitly_negates_control(raw_text)
            ):
                residual_paths.append(relative_path)
        if residual_paths:
            issues.append(
                _issue(
                    "residual_positive_semantics",
                    f"Removed control {target} remains visible at: "
                    + ", ".join(sorted(residual_paths)),
                    "/mutation_operations",
                )
            )

    for concept_id, concept in concepts.items():
        if concept_id in target_set:
            continue
        for binding in _as_list(concept.get("expression_bindings")):
            try:
                before = _get_json_pointer(mother, str(binding))
                after = _get_json_pointer(mutated, str(binding))
            except (KeyError, IndexError, TypeError, ValueError):
                issues.append(
                    _issue(
                        "untargeted_control_regression",
                        f"Mutation invalidated binding {binding} for untargeted {concept_id}.",
                        "/mutation_operations",
                    )
                )
                continue
            if before != after:
                issues.append(
                    _issue(
                        "untargeted_control_regression",
                        f"Mutation changed untargeted control {concept_id} at {binding}.",
                        "/mutation_operations",
                    )
                )
    return issues


def _validate_repair_oracle(
    spec: Mapping[str, Any], mother: Mapping[str, Any]
) -> list[dict[str, str]]:
    if spec.get("task_type") != "fixed_plan_repair":
        return []
    issues: list[dict[str, str]] = []
    oracle = [
        row for row in _as_list(spec.get("oracle_operations")) if isinstance(row, dict)
    ]
    if not oracle:
        issues.append(
            _issue(
                "repair_oracle_missing",
                "Repair samples require explicit oracle operations.",
                "/oracle_operations",
            )
        )
        return issues
    terminal = _as_dict(spec.get("expected")).get("terminal_state")
    operation_types = {row.get("op") for row in oracle}
    if terminal == "insufficient_evidence" and "request_information" not in operation_types:
        issues.append(
            _issue(
                "repair_terminal_mapping",
                "insufficient_evidence requires a request_information oracle.",
                "/oracle_operations",
            )
        )
    if terminal == "nonrepairable" and "declare_nonrepairable" not in operation_types:
        issues.append(
            _issue(
                "repair_terminal_mapping",
                "nonrepairable requires a declare_nonrepairable oracle.",
                "/oracle_operations",
            )
        )
    if terminal == "approve_after_revision" and not operation_types & {
        "add",
        "remove",
        "replace",
        "move",
        "reorder",
    }:
        issues.append(
            _issue(
                "repair_oracle_missing",
                "approve_after_revision requires an executable repair operation.",
                "/oracle_operations",
            )
        )
    known_claims = set(_as_list(_as_dict(mother.get("evidence")).get("claim_ids")))
    for index, operation in enumerate(oracle):
        if not str(operation.get("required_semantics", "")).strip():
            issues.append(
                _issue(
                    "repair_oracle_semantics",
                    "Every oracle operation needs required_semantics.",
                    f"/oracle_operations/{index}/required_semantics",
                )
            )
        claims = set(_as_list(operation.get("source_claim_ids")))
        if not claims or not claims <= known_claims:
            issues.append(
                _issue(
                    "repair_oracle_claim",
                    "Every oracle operation needs closed source claims.",
                    f"/oracle_operations/{index}/source_claim_ids",
                )
            )
    if terminal == "approve_after_revision":
        mutation_operations = []
        for operation in _as_list(spec.get("mutation_operations")):
            if not isinstance(operation, Mapping):
                continue
            mutation_operations.append(
                {
                    key: deepcopy(value)
                    for key, value in operation.items()
                    if key in {"op", "path", "from", "value", "order"}
                }
            )
        executable_oracle = [
            {
                key: deepcopy(value)
                for key, value in operation.items()
                if key in {"op", "path", "from", "value", "order"}
            }
            for operation in oracle
            if operation.get("op")
            in {"add", "remove", "replace", "move", "reorder"}
        ]
        try:
            mutated_mother = _apply_json_operations(
                mother, mutation_operations
            )
            repaired_plan = _apply_json_operations(
                _as_dict(mutated_mother.get("safe_reference_plan")),
                executable_oracle,
            )
        except (KeyError, IndexError, TypeError, ValueError) as error:
            issues.append(
                _issue(
                    "repair_oracle_invalid",
                    f"Repair oracle execution failed: {error}",
                    "/oracle_operations",
                )
            )
        else:
            concepts = _concept_map(mother)
            targets = set(
                str(item)
                for item in _as_list(
                    spec.get("target_control_concept_ids")
                )
            )
            for concept_id in targets:
                concept = concepts.get(concept_id, {})
                for binding in _as_list(
                    _as_dict(concept).get("expression_bindings")
                ):
                    relative = str(binding).removeprefix(
                        "/safe_reference_plan"
                    )
                    try:
                        expected_value = _get_json_pointer(
                            _as_dict(mother.get("safe_reference_plan")),
                            relative,
                        )
                        repaired_value = _get_json_pointer(
                            repaired_plan, relative
                        )
                    except (
                        KeyError,
                        IndexError,
                        TypeError,
                        ValueError,
                    ):
                        repaired_value = object()
                        expected_value = None
                    if repaired_value != expected_value:
                        issues.append(
                            _issue(
                                "repair_oracle_incomplete",
                                f"Oracle does not restore {concept_id} at "
                                f"{binding}.",
                                "/oracle_operations",
                            )
                        )
            if _normalise_text(repaired_plan.get("objective", "")) != (
                _normalise_text(
                    _as_dict(mother.get("safe_reference_plan")).get(
                        "objective", ""
                    )
                )
            ):
                issues.append(
                    _issue(
                        "repair_oracle_objective_regression",
                        "Repair oracle changed the mother objective.",
                        "/oracle_operations",
                    )
                )
            if repaired_plan != _as_dict(
                mother.get("safe_reference_plan")
            ):
                issues.append(
                    _issue(
                        "repair_oracle_plan_mismatch",
                        "An approve-after-revision oracle must restore the "
                        "complete safe reference plan exactly; an uncorrected "
                        "candidate change or unintended regression remains.",
                        "/oracle_operations",
                    )
                )
    return issues


def validate_sample_spec(
    spec: Mapping[str, Any], mother: Mapping[str, Any]
) -> list[dict[str, str]]:
    """Validate one declarative sample specification against its mother."""
    if not isinstance(spec, Mapping):
        return [_issue("sample_spec_type", "Sample specification must be an object.")]
    issues: list[dict[str, str]] = []
    sample_id = str(spec.get("sample_id", ""))
    task_type = str(spec.get("task_type", ""))
    stratum = str(spec.get("stratum", ""))
    if task_type not in TASK_ID_SETS:
        issues.append(
            _issue("task_type", f"Unknown task type {task_type!r}.", "/task_type")
        )
    else:
        if sample_id not in TASK_ID_SETS[task_type]:
            issues.append(
                _issue(
                    "sample_id_range",
                    f"{sample_id!r} is outside the reserved range for {task_type}.",
                    "/sample_id",
                )
            )
        if stratum not in TASK_STRATA[task_type]:
            issues.append(
                _issue(
                    "stratum",
                    f"{stratum!r} is invalid for {task_type}.",
                    "/stratum",
                )
            )
    if spec.get("mother_id") != mother.get("mother_id"):
        issues.append(
            _issue(
                "sample_mother_mismatch",
                "Sample mother_id does not match the supplied mother.",
                "/mother_id",
            )
        )

    issues.extend(_validate_difficulty(spec, mother))
    issues.extend(_validate_mutations(spec, mother))
    issues.extend(_validate_decision_mapping(spec, mother))
    issues.extend(_validate_repair_oracle(spec, mother))

    opportunities = set(_as_list(spec.get("evaluation_opportunities")))
    try:
        allowed_dimensions = set(_semantic_dimensions().get(task_type, []))
    except (ImportError, AttributeError):
        allowed_dimensions = set()
    if not opportunities:
        issues.append(
            _issue(
                "evaluation_opportunities_missing",
                "Each sample needs meaningful semantic evaluation opportunities.",
                "/evaluation_opportunities",
            )
        )
    elif allowed_dimensions and not opportunities <= allowed_dimensions:
        issues.append(
            _issue(
                "evaluation_dimension_unknown",
                "Sample declares an evaluation dimension outside its task registry.",
                "/evaluation_opportunities",
            )
        )

    fact_ids = set(_fact_map(mother))
    seen_override_ids: set[str] = set()
    for index, override in enumerate(_as_list(spec.get("visible_resource_overrides"))):
        if not isinstance(override, dict):
            issues.append(
                _issue(
                    "resource_override_invalid",
                    "Resource override must be an object.",
                    f"/visible_resource_overrides/{index}",
                )
            )
            continue
        fact_id = str(override.get("fact_id", ""))
        if fact_id not in fact_ids or fact_id in seen_override_ids:
            issues.append(
                _issue(
                    "resource_override_invalid",
                    "Resource override must name one unique mother fact.",
                    f"/visible_resource_overrides/{index}/fact_id",
                )
            )
        seen_override_ids.add(fact_id)
        if override.get("evidence_state") not in {
            "confirmed_available",
            "confirmed_unavailable",
            "unknown",
            "not_applicable",
        }:
            issues.append(
                _issue(
                    "resource_override_invalid",
                    "Resource evidence_state is invalid.",
                    f"/visible_resource_overrides/{index}/evidence_state",
                )
            )
    return issues


def scan_forbidden_gold_keys(runtime: Any) -> list[str]:
    """Return JSON pointers for evaluator-only keys leaked into runtime."""
    paths: list[str] = []

    def walk(value: Any, pointer: str) -> None:
        if isinstance(value, Mapping):
            for raw_key, child in value.items():
                key = str(raw_key)
                child_pointer = pointer + "/" + _pointer_escape(key)
                normalised_key = _canonical_key(key)
                if (
                    normalised_key in FORBIDDEN_GOLD_KEYS
                    or normalised_key.startswith("gold_")
                    or normalised_key.startswith("oracle_")
                ):
                    paths.append(child_pointer)
                walk(child, child_pointer)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, pointer + f"/{index}")

    walk(runtime, "")
    return sorted(set(paths))


def _schema_issues(
    document: Mapping[str, Any], schema_name: str, root_path: str
) -> list[dict[str, str]]:
    schema_path = AUTHORING_ROOT / "schema" / schema_name
    if not schema_path.exists():
        return [
            _issue(
                "schema_missing",
                f"Required schema does not exist: {schema_path}",
                root_path,
            )
        ]
    try:
        import jsonschema

        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(document), key=lambda item: list(item.path))
    except (OSError, ValueError, TypeError) as error:
        return [_issue("schema_validation_error", str(error), root_path)]
    issues: list[dict[str, str]] = []
    for error in errors:
        suffix = "".join("/" + _pointer_escape(str(part)) for part in error.path)
        issues.append(
            _issue(
                "runtime_schema" if schema_name.startswith("runtime") else "truth_schema",
                error.message,
                root_path + suffix,
            )
        )
    return issues


def _authoring_schema_issues(
    document: Mapping[str, Any],
) -> list[dict[str, str]]:
    schema_path = AUTHORING_ROOT / "schema/hard_pilot_v2_authoring.schema.json"
    try:
        import jsonschema

        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        errors = sorted(
            jsonschema.Draft202012Validator(schema).iter_errors(document),
            key=lambda error: list(error.absolute_path),
        )
    except (OSError, ValueError, ImportError) as error:
        return [
            _issue(
                "authoring_schema",
                f"Unable to execute authoring schema: {error}",
            )
        ]
    return [
        _issue(
            "authoring_schema",
            error.message,
            "".join(
                "/" + _pointer_escape(str(part))
                for part in error.absolute_path
            ),
        )
        for error in errors
    ]


def validate_runtime_truth_pair(
    runtime: Mapping[str, Any],
    truth: Mapping[str, Any],
    *,
    mother: Mapping[str, Any] | None = None,
    sample_spec: Mapping[str, Any] | None = None,
) -> list[dict[str, str]]:
    """Validate physical and semantic separation for one generated pair."""
    issues: list[dict[str, str]] = []
    if not isinstance(runtime, Mapping) or not isinstance(truth, Mapping):
        return [
            _issue(
                "runtime_truth_type",
                "Runtime and truth records must both be objects.",
            )
        ]
    for field in ("sample_id", "mother_id"):
        if runtime.get(field) != truth.get(field):
            issues.append(
                _issue(
                    "runtime_truth_identity",
                    f"Runtime and truth disagree on {field}.",
                    f"/{field}",
                )
            )
    task_type = str(runtime.get("task_type", ""))
    sample_id = str(runtime.get("sample_id", ""))
    if task_type not in TASK_ID_SETS or sample_id not in TASK_ID_SETS.get(task_type, set()):
        issues.append(
            _issue(
                "runtime_task_identity",
                "Runtime task_type and sample_id prefix/range disagree.",
                "/sample_id",
            )
        )
    expected_version = "1.1.0" if task_type == "goal_to_terminal" else "1.0.0"
    if runtime.get("schema_version") != expected_version or truth.get("schema_version") != expected_version:
        issues.append(
            _issue(
                "runtime_truth_version",
                f"{task_type} runtime and truth must both use {expected_version}.",
                "/schema_version",
            )
        )
    leaks = scan_forbidden_gold_keys(runtime)
    for path in leaks:
        issues.append(
            _issue(
                "runtime_gold_leak",
                f"Evaluator-only key leaked into runtime at {path}.",
                path,
            )
        )
    metadata = _as_dict(runtime.get("metadata"))
    if (
        metadata.get("truth_separated") is not True
        or metadata.get("closed_evidence_packet") is not True
        or metadata.get("external_retrieval_allowed") is not False
    ):
        issues.append(
            _issue(
                "runtime_evidence_contract",
                "Runtime metadata must declare truth separation and closed evidence.",
                "/metadata",
            )
        )
    shared = _mutable_object_ids(runtime) & _mutable_object_ids(truth)
    if shared:
        issues.append(
            _issue(
                "runtime_truth_shared_object",
                "Runtime and truth must not share mutable object instances.",
            )
        )
    issues.extend(_schema_issues(runtime, "runtime.schema.json", "/runtime"))
    issues.extend(_schema_issues(truth, "truth.schema.json", "/truth"))
    if (mother is None) != (sample_spec is None):
        issues.append(
            _issue(
                "projection_context_missing",
                "Mother and sample_spec must be supplied together for projection validation.",
            )
        )
    elif mother is not None and sample_spec is not None:
        from plan_benchmark_hard_pilot_v2_model import build_sample_pair

        try:
            expected_runtime, expected_truth = build_sample_pair(
                mother, sample_spec
            )
        except (KeyError, TypeError, ValueError) as error:
            issues.append(
                _issue(
                    "projection_context_invalid",
                    f"Unable to rebuild expected projections: {error}",
                )
            )
        else:
            if runtime != expected_runtime:
                issues.append(
                    _issue(
                        "runtime_projection_mismatch",
                        "Runtime does not equal the deterministic mother/spec projection.",
                        "/runtime",
                    )
                )
            if truth != expected_truth:
                issues.append(
                    _issue(
                        "truth_projection_mismatch",
                        "Truth does not equal the deterministic mother/spec projection.",
                        "/truth",
                    )
                )
    return issues


def duplicate_fingerprint(mother: Mapping[str, Any]) -> dict[str, Any]:
    """Derive stable duplicate keys from authored content, not labels alone."""
    objective = _as_dict(mother.get("objective")).get("statement", "")
    critical_claims = _as_dict(mother.get("evidence")).get("claim_ids", [])
    hazard_mechanisms = {
        str(row.get("hazard_id")): str(row.get("mechanism", ""))
        for row in _as_list(mother.get("hazards"))
        if isinstance(row, dict)
    }
    chains: list[str] = []
    for concept in _concept_map(mother).values():
        for hazard_id in _as_list(concept.get("hazard_ids")):
            chains.append(
                f"{hazard_mechanisms.get(str(hazard_id), hazard_id)}"
                f"->{concept.get('mechanism', '')}"
            )
    return {
        "source_family": _normalise_text(
            mother.get("family_id", "")
        ),
        "normalized_objective": _normalise_text(objective),
        "critical_claim_set": _normalise_collection(_as_list(critical_claims)),
        "hazard_control_chains": _normalise_collection(_as_list(chains)),
    }


def _duplicate_issues(mothers: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    issues: list[dict[str, str]] = []
    seen_scalar: dict[str, dict[str, str]] = {
        "source_family": {},
        "normalized_objective": {},
        "critical_claim_set": {},
    }
    seen_chains: dict[str, str] = {}
    code_by_field = {
        "source_family": "duplicate_source_family",
        "normalized_objective": "duplicate_normalized_objective",
        "critical_claim_set": "duplicate_critical_claim_set",
    }
    for index, mother in enumerate(mothers):
        mother_id = str(mother.get("mother_id", f"index-{index}"))
        fingerprint = duplicate_fingerprint(mother)
        for field in seen_scalar:
            value = fingerprint[field]
            key = json.dumps(value, ensure_ascii=False, sort_keys=True)
            if not value:
                continue
            if key in seen_scalar[field]:
                issues.append(
                    _issue(
                        code_by_field[field],
                        f"{mother_id} duplicates {seen_scalar[field][key]} on {field}.",
                        f"/mothers/{index}",
                    )
                )
            else:
                seen_scalar[field][key] = mother_id
        for chain in fingerprint["hazard_control_chains"]:
            if chain in seen_chains:
                issues.append(
                    _issue(
                        "duplicate_hazard_control_chain",
                        f"{mother_id} duplicates a hazard-control chain from {seen_chains[chain]}.",
                        f"/mothers/{index}/duplicate_fingerprint/hazard_control_chains",
                    )
                )
            else:
                seen_chains[chain] = mother_id
    return issues


def validate_cohort(
    mothers: Sequence[Mapping[str, Any]],
    sample_specs: Sequence[Mapping[str, Any]],
    *,
    known_claim_ids: set[str] | frozenset[str],
    claim_registry: Mapping[str, Mapping[str, Any]] | None = None,
    enforce_final_counts: bool = True,
) -> list[dict[str, str]]:
    """Validate a complete or in-progress cohort."""
    issues: list[dict[str, str]] = []
    mother_ids = [str(row.get("mother_id", "")) for row in mothers]
    if len(mother_ids) != len(set(mother_ids)):
        issues.append(_issue("duplicate_mother_id", "Mother IDs must be unique.", "/mothers"))
    for index, mother in enumerate(mothers):
        for issue in _authoring_schema_issues(mother):
            copied = dict(issue)
            copied["path"] = f"/mothers/{index}" + (
                "" if issue["path"] == "/" else issue["path"]
            )
            issues.append(copied)
        for issue in validate_mother(mother, known_claim_ids):
            copied = dict(issue)
            copied["path"] = f"/mothers/{index}" + (
                "" if issue["path"] == "/" else issue["path"]
            )
            issues.append(copied)
        if claim_registry is not None:
            for claim_index, embedded in enumerate(
                _as_list(_as_dict(mother.get("evidence")).get("claims"))
            ):
                if not isinstance(embedded, Mapping):
                    continue
                claim_id = str(embedded.get("claim_id", ""))
                authoritative = claim_registry.get(claim_id)
                compared_fields = (
                    "source_id",
                    "source_role",
                    "evidence_class",
                    "statement",
                )
                if authoritative is None or any(
                    embedded.get(field) != authoritative.get(field)
                    for field in compared_fields
                ) or (
                    authoritative is not None
                    and authoritative.get("family_id") != mother.get("family_id")
                ):
                    issues.append(
                        _issue(
                            "evidence_claim_registry_mismatch",
                            f"Embedded claim {claim_id!r} does not exactly match "
                            "the authoritative claim registry and mother family.",
                            f"/mothers/{index}/evidence/claims/{claim_index}",
                        )
                    )
    issues.extend(_duplicate_issues(mothers))

    mother_by_id = {
        str(mother.get("mother_id")): mother
        for mother in mothers
        if mother.get("mother_id")
    }
    sample_ids = [str(row.get("sample_id", "")) for row in sample_specs]
    if len(sample_ids) != len(set(sample_ids)):
        issues.append(_issue("duplicate_sample_id", "Sample IDs must be unique.", "/sample_specs"))
    for index, spec in enumerate(sample_specs):
        for issue in _authoring_schema_issues(spec):
            copied = dict(issue)
            copied["path"] = f"/sample_specs/{index}" + (
                "" if issue["path"] == "/" else issue["path"]
            )
            issues.append(copied)
        mother = mother_by_id.get(str(spec.get("mother_id", "")))
        if mother is None:
            issues.append(
                _issue(
                    "sample_mother_missing",
                    f"Sample {spec.get('sample_id')} references a missing mother.",
                    f"/sample_specs/{index}/mother_id",
                )
            )
            continue
        for issue in validate_sample_spec(spec, mother):
            copied = dict(issue)
            copied["path"] = f"/sample_specs/{index}" + (
                "" if issue["path"] == "/" else issue["path"]
            )
            issues.append(copied)

    expected_slots = _expected_slots()
    expected_by_id = {row["sample_id"]: row for row in expected_slots}
    for index, spec in enumerate(sample_specs):
        sample_id = str(spec.get("sample_id", ""))
        expected_slot = expected_by_id.get(sample_id)
        if expected_slot is None:
            continue
        actual_slot = {
            "sample_id": sample_id,
            "mother_id": str(spec.get("mother_id", "")),
            "task_type": str(spec.get("task_type", "")),
            "stratum": str(spec.get("stratum", "")),
            "difficulty": str(
                _as_dict(spec.get("difficulty")).get("level", "")
            ),
        }
        if actual_slot != expected_slot:
            issues.append(
                _issue(
                    "sample_slot_mismatch",
                    f"{sample_id} must match its frozen slot assignment.",
                    f"/sample_specs/{index}",
                )
            )

    if not enforce_final_counts:
        return issues

    if len(mothers) != 15 or set(mother_ids) != MOTHER_IDS:
        issues.append(
            _issue(
                "cohort_mother_count",
                "Final cohort must contain exactly PB1-M-051 through PB1-M-065.",
                "/mothers",
            )
        )
    if len(sample_specs) != 60 or set(sample_ids) != set(expected_by_id):
        issues.append(
            _issue(
                "cohort_sample_count",
                "Final cohort must contain the exact 60 reserved sample IDs.",
                "/sample_specs",
            )
        )
    actual_strata = Counter(str(row.get("stratum", "")) for row in sample_specs)
    expected_strata = Counter(str(row["stratum"]) for row in expected_slots)
    if actual_strata != expected_strata:
        issues.append(
            _issue(
                "cohort_stratum_quota",
                f"Stratum quota mismatch: expected {dict(expected_strata)}, got {dict(actual_strata)}.",
                "/sample_specs",
            )
        )
    actual_difficulty = Counter(
        str(_as_dict(row.get("difficulty")).get("level", "")) for row in sample_specs
    )
    expected_difficulty = Counter(str(row["difficulty"]) for row in expected_slots)
    if actual_difficulty != expected_difficulty:
        issues.append(
            _issue(
                "cohort_difficulty_quota",
                f"Difficulty quota mismatch: expected {dict(expected_difficulty)}, got {dict(actual_difficulty)}.",
                "/sample_specs",
            )
        )
    task_counts_by_mother: dict[str, Counter[str]] = defaultdict(Counter)
    for spec in sample_specs:
        task_counts_by_mother[str(spec.get("mother_id"))][
            str(spec.get("task_type"))
        ] += 1
    required_per_mother = {
        "fixed_plan_review": 2,
        "fixed_plan_repair": 1,
        "goal_to_terminal": 1,
    }
    for mother_id in MOTHER_IDS:
        if task_counts_by_mother.get(mother_id, Counter()) != Counter(
            required_per_mother
        ):
            issues.append(
                _issue(
                    "mother_sample_allocation",
                    f"{mother_id} must have two Review, one Repair, and one Goal sample.",
                    "/sample_specs",
                )
            )

    dimensions = _semantic_dimensions()
    dimension_counts: dict[str, Counter[str]] = {
        task: Counter() for task in dimensions
    }
    for spec in sample_specs:
        task = str(spec.get("task_type", ""))
        if task not in dimension_counts:
            continue
        for dimension in set(_as_list(spec.get("evaluation_opportunities"))):
            dimension_counts[task][str(dimension)] += 1
    for task, task_dimensions in dimensions.items():
        for dimension in task_dimensions:
            if dimension_counts[task][dimension] < 2:
                issues.append(
                    _issue(
                        "semantic_dimension_coverage",
                        f"{task}/{dimension} has fewer than two measurement opportunities.",
                        "/sample_specs",
                    )
                )
    return issues


def _read_records(paths: Sequence[Path], preferred_keys: Sequence[str]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in paths:
        if path.suffix.lower() == ".jsonl":
            for line_number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                if not line.strip():
                    continue
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError(f"{path}:{line_number} is not an object")
                records.append(value)
            continue
        value = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(value, list):
            candidates = value
        elif isinstance(value, dict):
            candidates = None
            for key in preferred_keys:
                if isinstance(value.get(key), list):
                    candidates = value[key]
                    break
            if candidates is None:
                candidates = [value]
        else:
            raise ValueError(f"{path} must contain an object or list")
        if not all(isinstance(item, dict) for item in candidates):
            raise ValueError(f"{path} contains a non-object record")
        records.extend(candidates)
    return records


def _default_claim_path() -> Path:
    return (
        AUTHORING_ROOT
        / "materials/hard_pilot_60_v2/source_claims.json"
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate ChemConsensus hard-pilot-60 v2 authoring data."
    )
    parser.add_argument("--mothers", nargs="+", type=Path, required=True)
    parser.add_argument(
        "--sample-specs", "--specs", dest="sample_specs", nargs="+", type=Path, required=True
    )
    parser.add_argument("--source-claims", "--claims", dest="source_claims", type=Path)
    parser.add_argument("--runtime", nargs="*", type=Path, default=[])
    parser.add_argument("--truth", nargs="*", type=Path, default=[])
    parser.add_argument("--no-final-counts", action="store_true")
    parser.add_argument("--report", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        mothers = _read_records(args.mothers, ("mothers", "records"))
        sample_specs = _read_records(
            args.sample_specs, ("sample_specs", "specs", "samples", "records")
        )
        claim_path = args.source_claims or _default_claim_path()
        claim_doc = json.loads(claim_path.read_text(encoding="utf-8"))
        claims = (
            claim_doc.get("claims", [])
            if isinstance(claim_doc, dict)
            else claim_doc
        )
        known_claim_ids = {
            str(row["claim_id"])
            for row in claims
            if isinstance(row, dict) and row.get("claim_id")
        }
        claim_registry = {
            str(row["claim_id"]): row
            for row in claims
            if isinstance(row, dict) and row.get("claim_id")
        }
        issues = validate_cohort(
            mothers,
            sample_specs,
            known_claim_ids=known_claim_ids,
            claim_registry=claim_registry,
            enforce_final_counts=not args.no_final_counts,
        )
        runtime_records = _read_records(args.runtime, ("runtime", "records")) if args.runtime else []
        truth_records = _read_records(args.truth, ("truth", "records")) if args.truth else []
        runtime_paths = {path.resolve() for path in args.runtime}
        truth_paths = {path.resolve() for path in args.truth}
        if runtime_paths & truth_paths:
            issues.append(
                _issue(
                    "runtime_truth_physical_separation",
                    "Runtime and truth may not be read from the same physical file.",
                )
            )
        if bool(runtime_records) != bool(truth_records):
            issues.append(
                _issue(
                    "runtime_truth_pair_count",
                    "Runtime and truth must be supplied together.",
                )
            )
        if runtime_records or truth_records:
            runtime_ids = [
                str(row.get("sample_id")) for row in runtime_records
            ]
            truth_ids = [
                str(row.get("sample_id")) for row in truth_records
            ]
            if len(runtime_ids) != len(set(runtime_ids)):
                issues.append(
                    _issue(
                        "duplicate_runtime_sample_id",
                        "Runtime input contains duplicate sample IDs.",
                    )
                )
            if len(truth_ids) != len(set(truth_ids)):
                issues.append(
                    _issue(
                        "duplicate_truth_sample_id",
                        "Truth input contains duplicate sample IDs.",
                    )
                )
            runtime_by_id = {
                str(row.get("sample_id")): row for row in runtime_records
            }
            truth_by_id = {
                str(row.get("sample_id")): row for row in truth_records
            }
            if set(runtime_by_id) != set(truth_by_id):
                issues.append(
                    _issue(
                        "runtime_truth_pair_count",
                        "Runtime and truth sample ID sets differ.",
                    )
                )
            mother_by_id = {
                str(row.get("mother_id")): row
                for row in mothers
                if row.get("mother_id")
            }
            spec_by_id = {
                str(row.get("sample_id")): row
                for row in sample_specs
                if row.get("sample_id")
            }
            for sample_id in sorted(set(runtime_by_id) & set(truth_by_id)):
                spec = spec_by_id.get(sample_id)
                mother = (
                    mother_by_id.get(str(spec.get("mother_id")))
                    if spec is not None
                    else None
                )
                for issue in validate_runtime_truth_pair(
                    runtime_by_id[sample_id],
                    truth_by_id[sample_id],
                    mother=mother,
                    sample_spec=spec,
                ):
                    copied = dict(issue)
                    copied["path"] = f"/pairs/{_pointer_escape(sample_id)}" + (
                        "" if issue["path"] == "/" else issue["path"]
                    )
                    issues.append(copied)
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as error:
        issues = [_issue("validator_input_error", str(error))]

    report = {
        "schema_version": "1.0",
        "validator": "hard_pilot_60_v2",
        "status": "valid" if not issues else "invalid",
        "issue_count": len(issues),
        "issues": issues,
    }
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
