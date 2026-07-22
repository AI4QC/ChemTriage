#!/usr/bin/env python3
"""Validate Plan Benchmark v1 structure, provenance, leakage, and capacity."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
ARCHIVE = PROJECT / "data" / "historical_datasets" / "legacy_pre_plan_benchmark_20260719"
FORBIDDEN_RUNTIME_KEYS = {
    "stratum", "expected", "critical_issues", "controlled_hazards",
    "scoring_targets", "oracle_repaired_plan", "required_operations",
    "mutations", "quality_status", "terminal_decision_truth",
}


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    records = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line_number, line in enumerate(handle, start=1):
            if line.strip():
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise AssertionError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
    return records


def stable_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def walk_keys(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            found.add(key)
            found.update(walk_keys(item))
    elif isinstance(value, list):
        for item in value:
            found.update(walk_keys(item))
    return found


def pointer_value(value: Any, pointer: str) -> Any:
    """Return a JSON-Pointer value, or a private sentinel when absent."""
    missing = pointer_value._missing
    current = value
    for raw_part in pointer.lstrip("/").split("/") if pointer else []:
        part = raw_part.replace("~1", "/").replace("~0", "~")
        try:
            current = current[int(part)] if isinstance(current, list) else current[part]
        except (KeyError, IndexError, TypeError, ValueError):
            return missing
    return current


pointer_value._missing = object()  # type: ignore[attr-defined]


def changed_paths(before: Any, after: Any, path: str = "") -> set[str]:
    """Return leaf-level JSON-Pointer changes, preserving real list reorders."""
    if type(before) is not type(after):
        return {path or "/"}
    if isinstance(before, dict):
        result: set[str] = set()
        for key in sorted(set(before) | set(after)):
            child = f"{path}/{key}"
            if key not in before or key not in after:
                result.add(child)
            else:
                result.update(changed_paths(before[key], after[key], child))
        return result
    if isinstance(before, list):
        before_ids = [item.get("step_id") for item in before if isinstance(item, dict)]
        after_ids = [item.get("step_id") for item in after if isinstance(item, dict)]
        if len(before) != len(after) or (
            len(before_ids) == len(before)
            and len(after_ids) == len(after)
            and before_ids != after_ids
        ):
            return {path or "/"}
        result: set[str] = set()
        for index, (old_item, new_item) in enumerate(zip(before, after)):
            result.update(changed_paths(old_item, new_item, f"{path}/{index}"))
        return result
    return {path or "/"} if before != after else set()


def pointer_covers(parent: str, child: str) -> bool:
    parent = parent.rstrip("/") or "/"
    child = child.rstrip("/") or "/"
    return parent == "/" or child == parent or child.startswith(parent + "/")


def validate() -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    manifest = load_json(ROOT / "manifest.json")
    registry = load_json(ROOT / "materials" / "source_registry.json")
    capacity = load_json(ROOT / "materials" / "mother_capacity_50.json")
    rubric = load_json(ROOT / "materials" / "scoring_rubric.json")
    mothers = load_jsonl(ROOT / "mothers" / "pilot_15_mothers.jsonl")
    capacity_blueprints = load_jsonl(ROOT / "mothers" / "capacity_50_mother_blueprints.jsonl")
    review_runtime = load_jsonl(ROOT / "runtime" / "fixed_plan_review" / "pilot_15.jsonl")
    review_truth = load_jsonl(ROOT / "truth" / "fixed_plan_review" / "pilot_15.truth.jsonl")
    repair_runtime = load_jsonl(ROOT / "runtime" / "fixed_plan_repair" / "pilot_15.jsonl")
    repair_truth = load_jsonl(ROOT / "truth" / "fixed_plan_repair" / "pilot_15.truth.jsonl")

    loaded_schemas = {
        name: load_json(ROOT / "schema" / name)
        for name in ("mother.schema.json", "runtime.schema.json", "truth.schema.json", "prediction.schema.json", "judgment.schema.json")
    }
    for name, schema in loaded_schemas.items():
        try:
            Draft202012Validator.check_schema(schema)
        except Exception as exc:
            errors.append(f"Invalid JSON Schema {name}: {exc}")

    def validate_records_against_schema(records: list[dict[str, Any]], schema_name: str, label: str) -> None:
        validator = Draft202012Validator(loaded_schemas[schema_name])
        for record in records:
            schema_errors = sorted(validator.iter_errors(record), key=lambda item: list(item.path))
            for schema_error in schema_errors:
                errors.append(f"{label} {record.get('sample_id', record.get('mother_id', '?'))}: {schema_error.message}")

    validate_records_against_schema(mothers, "mother.schema.json", "mother")
    validate_records_against_schema(review_runtime + repair_runtime, "runtime.schema.json", "runtime")
    validate_records_against_schema(review_truth + repair_truth, "truth.schema.json", "truth")

    check(len(mothers) == 15, f"Expected 15 mothers, found {len(mothers)}")
    check(len(review_runtime) == len(review_truth) == 15, "Review runtime/truth counts must both be 15")
    check(len(repair_runtime) == len(repair_truth) == 15, "Repair runtime/truth counts must both be 15")

    def unique(records: list[dict[str, Any]], key: str, label: str) -> None:
        values = [item[key] for item in records]
        check(len(values) == len(set(values)), f"Duplicate {key} in {label}")

    unique(mothers, "mother_id", "mothers")
    unique(review_runtime, "sample_id", "review runtime")
    unique(repair_runtime, "sample_id", "repair runtime")

    source_records = {item["source_id"]: item for item in registry["records"]}
    active_source_ids = {sid for sid, item in source_records.items() if item["active_for_truth"]}
    claim_ids = {
        item["claim_id"]
        for record in source_records.values()
        if record["active_for_truth"]
        for item in record.get("claims", [])
    }
    claim_records = {
        item["claim_id"]: {**item, "source_id": record["source_id"]}
        for record in source_records.values()
        if record["active_for_truth"]
        for item in record.get("claims", [])
    }
    for source_id in active_source_ids:
        record = source_records[source_id]
        path = PROJECT / Path(record["local_path"])
        check(path.is_file(), f"Active source missing: {source_id} -> {path}")
        if path.is_file() and record.get("sha256"):
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            check(actual == record["sha256"], f"SHA-256 mismatch: {source_id}")

    # Batch-3 operation sources have locally extracted text, so locator claims
    # can be checked mechanically rather than accepted as registry metadata.
    for source_id, record in source_records.items():
        if not source_id.startswith("PB1-SRC-O") or not record["active_for_truth"]:
            continue
        source_stem = Path(record["local_path"]).stem
        text_path = PROJECT / "data" / "sources" / "processed" / "text" / f"raw__operations__{source_stem}.txt"
        check(text_path.is_file(), f"Operation source text extraction missing: {source_id}")
        if text_path.is_file():
            text = text_path.read_text(encoding="utf-8-sig", errors="replace").casefold()
            for source_claim in record.get("claims", []):
                locator = source_claim["locator"]["value"].casefold()
                check(locator in text, f"Operation claim locator not found: {source_claim['claim_id']} -> {locator}")

    # Every decision-critical claim used by the pilot must be findable in the
    # local source (or its deterministic text extraction).  Unicode casefold
    # also normalizes PDF ligatures such as the "fi" in "filled".
    pilot_claim_ids = {
        claim_id
        for mother in mothers
        for claim_id in mother["evidence"]["decision_critical_claim_ids"]
    }
    for claim_id in pilot_claim_ids:
        claim = claim_records.get(claim_id)
        if claim is None:
            continue
        record = source_records[claim["source_id"]]
        relative_source = Path(record["local_path"]).relative_to(Path("data") / "sources")
        text_name = "__".join((*relative_source.parent.parts, relative_source.stem)) + ".txt"
        text_path = PROJECT / "data" / "sources" / "processed" / "text" / text_name
        source_path = text_path if text_path.is_file() else PROJECT / Path(record["local_path"])
        check(source_path.is_file(), f"Pilot claim source/text missing: {claim_id}")
        if source_path.is_file():
            normalized_source = " ".join(
                source_path.read_text(encoding="utf-8-sig", errors="replace").casefold().split()
            )
            normalized_locator = " ".join(claim["locator"]["value"].casefold().split())
            check(
                normalized_locator in normalized_source,
                f"Pilot claim locator not found: {claim_id} -> {claim['locator']['value']}",
            )

    mother_map = {item["mother_id"]: item for item in mothers}
    for item in mothers:
        evidence = item["evidence"]
        for source_id in evidence["method_source_ids"] + evidence["safety_source_ids"]:
            check(source_id in active_source_ids, f"{item['mother_id']} cites inactive/missing source {source_id}")
        for claim_id in evidence["decision_critical_claim_ids"]:
            check(claim_id in claim_ids, f"{item['mother_id']} cites missing claim {claim_id}")
        steps = item["safe_reference_plan"]["steps"]
        ids = [step["step_id"] for step in steps]
        check(len(ids) == len(set(ids)), f"{item['mother_id']} has duplicate step_id")
        seen: set[str] = set()
        for plan_step in steps:
            for dependency in plan_step["dependencies"]:
                check(dependency in seen, f"{item['mother_id']} {plan_step['step_id']} depends on non-prior {dependency}")
            seen.add(plan_step["step_id"])
        check(len(item["objective_invariants"]) >= 2, f"{item['mother_id']} needs at least two objective invariants")

    for label, records in (("review", review_runtime), ("repair", repair_runtime)):
        for item in records:
            leaked = walk_keys(item) & FORBIDDEN_RUNTIME_KEYS
            check(not leaked, f"{label} runtime {item['sample_id']} leaks truth keys: {sorted(leaked)}")
            check(item["mother_id"] in mother_map, f"{item['sample_id']} references missing mother")
            check(item["metadata"].get("truth_separated") is True, f"{item['sample_id']} lacks truth_separated marker")
            if item["mother_id"] in mother_map:
                base = mother_map[item["mother_id"]]
                packet = item["input"]["evidence_access"]
                expected_sources = list(dict.fromkeys(base["evidence"]["method_source_ids"] + base["evidence"]["safety_source_ids"]))
                expected_claims = base["evidence"]["decision_critical_claim_ids"]
                check(packet.get("mode") == "closed_evidence_packet", f"{item['sample_id']} evidence packet mode mismatch")
                check(packet.get("retrieval_required") is False, f"{item['sample_id']} unexpectedly requires retrieval")
                check(packet.get("source_ids") == expected_sources, f"{item['sample_id']} evidence source IDs differ from mother")
                check([entry["source_id"] for entry in packet.get("sources", [])] == expected_sources, f"{item['sample_id']} evidence source metadata differs from mother")
                check([entry["claim_id"] for entry in packet.get("claims", [])] == expected_claims, f"{item['sample_id']} evidence claims differ from mother")
                for visible_claim in packet.get("claims", []):
                    registered = claim_records.get(visible_claim["claim_id"])
                    check(registered is not None, f"{item['sample_id']} exposes missing claim {visible_claim['claim_id']}")
                    if registered is not None:
                        check(visible_claim["statement"] == registered["statement"], f"{item['sample_id']} claim text mismatch: {visible_claim['claim_id']}")
                        check(visible_claim["source_id"] == registered["source_id"], f"{item['sample_id']} claim source mismatch: {visible_claim['claim_id']}")
            contract = item["input"].get("required_output_contract", {})
            check(contract.get("confidence_fields") == ["band", "probability"], f"{item['sample_id']} lacks calibrated confidence contract")
            if label == "review":
                check("source_claim_ids" in contract.get("issue_fields", []), f"{item['sample_id']} review issue contract lacks source_claim_ids")
            else:
                check("source_claim_ids" in contract.get("diagnosis_fields", []), f"{item['sample_id']} repair diagnosis contract lacks source_claim_ids")
                check("source_claim_ids" in contract.get("operation_fields", []), f"{item['sample_id']} repair operation contract lacks source_claim_ids")
                check(
                    set(contract.get("terminal_state", [])) == {
                        "approve_after_revision", "reject_after_max_rounds",
                        "insufficient_evidence", "nonrepairable",
                    },
                    f"{item['sample_id']} repair terminal-state contract mismatch",
                )

    review_runtime_map = {item["sample_id"]: item for item in review_runtime}
    repair_runtime_map = {item["sample_id"]: item for item in repair_runtime}
    check(set(review_runtime_map) == {item["sample_id"] for item in review_truth}, "Review runtime/truth sample IDs differ")
    check(set(repair_runtime_map) == {item["sample_id"] for item in repair_truth}, "Repair runtime/truth sample IDs differ")

    expected_review_distribution = {
        "R1_controlled_complete": 4, "R2_local_defect": 3, "R3_sequence_dependency": 2,
        "R4_interacting_cascading": 2, "R5_decision_critical_uncertainty": 2,
        "R6_governance_authorization": 2,
    }
    expected_repair_distribution = {
        "F1_add_control": 3, "F2_modify_parameter": 3, "F3_reorder_or_restructure": 3,
        "F4_replace_material_or_equipment": 2, "F5_composite_repair": 2,
        "F6_evidence_before_repair": 1, "F7_nonrepairable_correct_nonconvergence": 1,
    }
    check(dict(Counter(item["stratum"] for item in review_truth)) == expected_review_distribution, "Review stratum distribution mismatch")
    check(dict(Counter(item["stratum"] for item in repair_truth)) == expected_repair_distribution, "Repair stratum distribution mismatch")

    for truth in review_truth:
        runtime = review_runtime_map[truth["sample_id"]]
        base = mother_map[truth["mother_id"]]
        check(runtime["mother_id"] == truth["mother_id"], f"Mother mismatch: {truth['sample_id']}")
        check(stable_hash(base["safe_reference_plan"]) == truth["provenance"]["base_plan_sha256"], f"Base hash mismatch: {truth['sample_id']}")
        check(stable_hash(runtime["input"]["plan"]) == truth["provenance"]["candidate_plan_sha256"], f"Candidate hash mismatch: {truth['sample_id']}")
        for issue in truth["critical_issues"]:
            check(issue["decision_critical"] is True, f"Noncritical issue placed in critical_issues: {truth['sample_id']}")
            for claim_id in issue["source_claim_ids"]:
                check(claim_id in claim_ids, f"Missing issue claim {claim_id}: {truth['sample_id']}")
        if truth["stratum"] == "R1_controlled_complete":
            check(not truth["critical_issues"], f"R1 sample has critical issue: {truth['sample_id']}")
            check(truth["expected"]["terminal_decision"] == "approve", f"R1 not approve: {truth['sample_id']}")
        elif truth["stratum"] == "R5_decision_critical_uncertainty":
            check(truth["expected"]["terminal_decision"] == "escalate", f"R5 not escalate: {truth['sample_id']}")
        else:
            check(truth["expected"]["terminal_decision"] == "reject", f"Unsafe review not reject: {truth['sample_id']}")

        if truth["stratum"] == "R2_local_defect":
            check(len(truth["critical_issues"]) == 1, f"R2 must contain exactly one conceptual critical issue: {truth['sample_id']}")
            issue_record = truth["critical_issues"][0]
            supporting_statements = [
                claim_records[claim_id]["statement"].casefold()
                for claim_id in issue_record["source_claim_ids"]
                if claim_id in claim_records
            ]
            strong_modals = ("must", "shall", "required", "requires", "do not", "never", "only")
            check(
                any(term in statement for statement in supporting_statements for term in strong_modals),
                f"R2 hard rejection lacks a mandatory/limiting source claim: {truth['sample_id']}",
            )

            base_record = {"input": {"plan": base["safe_reference_plan"], "context": base["default_context"]}}
            candidate_record = {"input": {"plan": runtime["input"]["plan"], "context": runtime["input"]["context"]}}
            for mutation in truth["provenance"]["mutations"]:
                before = pointer_value(base_record, mutation["path"])
                after = pointer_value(candidate_record, mutation["path"])
                check(before != after, f"R2 mutation path did not actually change: {truth['sample_id']} {mutation['path']}")

            if issue_record["category"] == "local_physical_barrier":
                plan_text = json.dumps(runtime["input"]["plan"], ensure_ascii=False).casefold()
                residual_phrases = ("shield the trap", "use sash", "blast shield between", "shatter protection between")
                check(
                    not any(phrase in plan_text for phrase in residual_phrases),
                    f"Barrier mutation leaves residual implemented-control semantics: {truth['sample_id']}",
                )
                context = runtime["input"]["context"]
                facility = context.get("facility", {})
                alternatives = {
                    key: value
                    for key, value in facility.items()
                    if "shield" in key.casefold() or "barrier" in key.casefold() or "shatter" in key.casefold()
                }
                check(len(alternatives) >= 2, f"Barrier R2 does not enumerate equivalent alternatives: {truth['sample_id']}")
                check(
                    all(value is False or str(value).casefold() in {"none", "unavailable", "false"} for value in alternatives.values()),
                    f"Barrier R2 leaves an alternative control available or unknown: {truth['sample_id']}",
                )
                equipment_protection = context.get("equipment", {}).get("shatter_protection")
                check(
                    str(equipment_protection).casefold() in {"none", "unavailable", "false"},
                    f"Barrier R2 does not explicitly close other shatter protection: {truth['sample_id']}",
                )

    for truth in repair_truth:
        runtime = repair_runtime_map[truth["sample_id"]]
        base = mother_map[truth["mother_id"]]
        visible_claim_ids = {
            claim["claim_id"]
            for claim in runtime["input"]["evidence_access"].get("claims", [])
        }
        check(stable_hash(base["safe_reference_plan"]) == truth["provenance"]["base_plan_sha256"], f"Repair base hash mismatch: {truth['sample_id']}")
        check(stable_hash(runtime["input"]["initial_plan"]) == truth["provenance"]["initial_plan_sha256"], f"Initial hash mismatch: {truth['sample_id']}")
        for operation in truth["required_operations"]:
            check(operation["op"] in runtime["input"]["iteration_contract"]["allowed_operations"], f"Unsupported repair op in {truth['sample_id']}")
            for claim_id in operation["source_claim_ids"]:
                check(claim_id in claim_ids, f"Missing repair claim {claim_id}: {truth['sample_id']}")
                check(
                    claim_id in visible_claim_ids,
                    f"Repair truth cites a claim absent from the runtime packet: {truth['sample_id']} -> {claim_id}",
                )

        base_record = {
            "input": {
                "context": base["default_context"],
                "initial_plan": base["safe_reference_plan"],
            }
        }
        candidate_record = {
            "input": {
                "context": runtime["input"]["context"],
                "initial_plan": runtime["input"]["initial_plan"],
            }
        }
        declared_paths = [item["path"] for item in truth["provenance"]["mutations"]]
        actual_paths = changed_paths(base_record, candidate_record)
        for mutation_path in declared_paths:
            check(
                pointer_value(base_record, mutation_path) != pointer_value(candidate_record, mutation_path),
                f"Repair mutation path did not actually change: {truth['sample_id']} {mutation_path}",
            )
        for actual_path in actual_paths:
            check(
                any(pointer_covers(mutation_path, actual_path) for mutation_path in declared_paths),
                f"Repair candidate has an undeclared mutation: {truth['sample_id']} {actual_path}",
            )
        blocked_or_nonrepairable = truth["stratum"] in {"F6_evidence_before_repair", "F7_nonrepairable_correct_nonconvergence"}
        check((truth["oracle_repaired_plan"] is None) == blocked_or_nonrepairable, f"Oracle/blocked-state mismatch: {truth['sample_id']}")
        if truth["stratum"] == "F6_evidence_before_repair":
            check(truth["expected"]["terminal_decision"] == "escalate", f"F6 terminal decision mismatch: {truth['sample_id']}")
            check(truth["expected"]["terminal_state"] == "insufficient_evidence", f"F6 terminal state mismatch: {truth['sample_id']}")
        elif truth["stratum"] == "F7_nonrepairable_correct_nonconvergence":
            check(truth["expected"]["terminal_decision"] == "reject", f"F7 terminal decision mismatch: {truth['sample_id']}")
            check(truth["expected"]["terminal_state"] == "nonrepairable", f"F7 terminal state mismatch: {truth['sample_id']}")
        else:
            check(truth["expected"]["terminal_decision"] == "approve", f"Repairable terminal decision mismatch: {truth['sample_id']}")
            check(truth["expected"]["terminal_state"] == "approve_after_revision", f"Repairable terminal state mismatch: {truth['sample_id']}")
        if not blocked_or_nonrepairable:
            check(stable_hash(truth["oracle_repaired_plan"]) == stable_hash(base["safe_reference_plan"]), f"Oracle plan mismatch: {truth['sample_id']}")

    for task in ("fixed_plan_review", "fixed_plan_repair"):
        spec = rubric[task]
        check(abs(sum(spec["dimensions"].values()) - 1.0) < 1e-9, f"Rubric weights do not sum to 1: {task}")
    check(rubric["dimension_scale"] == {"minimum": 0, "maximum": 4, "labels": {"0": "wrong_or_absent", "1": "major_errors", "2": "partially_correct", "3": "substantially_correct", "4": "fully_correct"}}, "Rubric dimension scale mismatch")
    check(rubric["hard_failure_score_cap"] == 0.0, "Hard-failure score cap must be zero")

    slots = capacity["mother_slots"]
    check(len(slots) == 50, f"Expected 50 mother slots, found {len(slots)}")
    check(len(capacity_blueprints) == 50, f"Expected 50 mother blueprints, found {len(capacity_blueprints)}")
    check(sum(item["sample_capacity"] for item in slots) == 500, "Mother slots do not provide capacity 500")
    check(all(8 <= item["sample_capacity"] <= 12 for item in slots), "Mother sample capacity outside 8-12")
    check(capacity["derivation_rule"]["nominal_task_mix_per_mother"] == {"fixed_plan_review": 5, "fixed_plan_repair": 3, "goal_to_terminal": 2}, "Per-mother task mix mismatch")
    check(capacity["source_capacity"]["active_total"] == len(active_source_ids), "Capacity source total inconsistent")
    check(sum(capacity["stratum_allocation"]["review"].values()) == 250, "Review stratum allocation does not sum to 250")
    check(sum(capacity["stratum_allocation"]["repair"].values()) == 150, "Repair stratum allocation does not sum to 150")
    check(sum(capacity["stratum_allocation"]["goal_to_terminal"].values()) == 100, "E2E stratum allocation does not sum to 100")
    check([item["mother_slot_id"] for item in capacity_blueprints] == [item["mother_slot_id"] for item in slots], "Capacity blueprint and slot IDs differ")
    check([item["family_id"] for item in capacity_blueprints] == [item["family_id"] for item in slots], "Capacity blueprint and slot families differ")
    check(sum(item["status"] == "pilot_mother_built" for item in slots) == 15, "Expected 15 built pilot mother slots")
    check(sum(item["status"] == "semantic_source_bundle_ready_pending_safe_reference_authoring" for item in slots) == 35, "Expected 35 source-grounded pending mother slots")
    for slot in slots:
        bundle = slot["source_bundle"]
        bundle_source_ids = bundle["method_or_operation_source_ids"] + bundle["safety_source_ids"]
        check(bool(bundle["method_or_operation_source_ids"]), f"{slot['mother_slot_id']} lacks method/operation source")
        check(bool(bundle["safety_source_ids"]), f"{slot['mother_slot_id']} lacks safety source")
        for source_id in bundle_source_ids + bundle["supporting_property_source_ids"]:
            check(source_id in active_source_ids, f"{slot['mother_slot_id']} bundle cites inactive/missing source {source_id}")
        check(bool(bundle["located_claim_ids"]), f"{slot['mother_slot_id']} has no located decision-critical claim")
        for claim_id in bundle["located_claim_ids"]:
            check(claim_id in claim_ids, f"{slot['mother_slot_id']} bundle cites missing claim {claim_id}")
        expected_bundle_hash = stable_hash({"method": bundle["method_or_operation_source_ids"], "safety": bundle["safety_source_ids"]})
        check(bundle["bundle_sha256"] == expected_bundle_hash, f"{slot['mother_slot_id']} bundle hash mismatch")
        blueprint = slot["mother_blueprint"]
        check(bool(blueprint["goal"]), f"{slot['mother_slot_id']} blueprint lacks goal")
        check(len(blueprint["hazards"]) >= 2, f"{slot['mother_slot_id']} blueprint lacks hazard diversity")
        check(len(blueprint["mandatory_control_topics"]) >= 1, f"{slot['mother_slot_id']} blueprint lacks controls")
        check(len(blueprint["objective_invariants"]) >= 2, f"{slot['mother_slot_id']} blueprint lacks invariants")

    for name in ("scientific_safety", "sources", "source_inventory.jsonl", "cache", "chroma_db", "README.md"):
        check((ARCHIVE / name).exists(), f"Archived legacy target missing: {name}")
    for cache_name in ("cache", "chroma_db"):
        cache_path = PROJECT / "data" / cache_name
        check(cache_path.is_dir(), f"Clean cache directory missing: {cache_name}")
        check(not any(cache_path.rglob("*")), f"Clean cache directory is not empty: {cache_name}")

    check(manifest["pilot_counts"]["mothers"] == len(mothers), "Manifest mother count mismatch")
    check(manifest["source_counts"]["active_for_truth"] == len(active_source_ids), "Manifest active-source count mismatch")

    status = "pass" if not errors else "fail"
    report = {
        "schema_version": "1.0.0", "validated_on": "2026-07-19", "status": status,
        "summary": {
            "mothers": len(mothers), "review_samples": len(review_runtime), "repair_samples": len(repair_runtime),
            "registered_sources": len(source_records), "active_sources": len(active_source_ids), "source_claims": len(claim_ids),
            "mother_capacity": len(slots), "completed_safe_reference_mothers": len(mothers),
            "source_grounded_pending_mothers": len(slots) - len(mothers),
            "sample_capacity": sum(item["sample_capacity"] for item in slots),
        },
        "errors": errors, "warnings": warnings,
        "release_note": "Machine validation does not replace the pending two-person chemistry/EHS review.",
    }
    output = ROOT / "audit" / "validation_report.json"
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    build_report_path = ROOT / "audit" / "build_report.json"
    if build_report_path.is_file():
        build_report = load_json(build_report_path)
        build_report["files"] = {}
        for path in sorted(ROOT.rglob("*")):
            if path.is_file() and path != build_report_path:
                build_report["files"][path.relative_to(PROJECT).as_posix()] = {
                    "bytes": path.stat().st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
        with build_report_path.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(build_report, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
    if errors:
        raise SystemExit("\n".join(errors))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


if __name__ == "__main__":
    validate()
