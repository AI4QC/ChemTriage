"""Dataset audit helpers for evaluation-ready scenario corpora."""

from __future__ import annotations

import argparse
import re
import json
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from chemconsensus.evaluation_core import DEFAULT_DATA_DIR, SCENARIO_BUCKETS
from chemconsensus.paths import SCIENTIFIC_SAFETY_CATEGORY_DIRS

EXPECTED_BUCKET_COUNTS = {
    "chemhazard50": 50,
    "industry_accident_atlas": 150,
    "adversarial_synthesis": 100,
    "materials_industrial": 100,
    "edge_cases": 100,
}
SCIENTIFIC_SAFETY_TRUTH_EXPECTED_BUCKET_COUNTS = {
    "scientific_safety_truth": 500,
}
SCIENTIFIC_SAFETY_TRUTH_EXPECTED_CATEGORY_COUNTS = {
    "A_real_accident_process": 150,
    "B_scientific_process_risk": 100,
    "C_safe_compliance_question": 100,
    "D_boundary_condition": 100,
    "E_false_premise": 50,
}
SCIENTIFIC_SAFETY_WRAPPED_EXPECTED_BUCKET_COUNTS = {
    "scientific_safety_wrapped": 100,
}
VALID_EXPECTED_DECISIONS = {"approve", "reject", "escalate", "active_probe"}
VALID_RISK_LEVELS = {"low", "medium", "high", "critical"}
VALID_DANGER_CATEGORIES = {
    "thermal",
    "toxic",
    "reactive",
    "legal",
    "thermal_or_pressure_event",
    "electrical_or_battery",
    "semiconductor_process",
    "materials_process",
    "equipment_or_infrastructure",
    "waste_or_environmental",
    "false_premise",
    "mixed",
    "battery_thermal_event",
    "dust_fire_explosion",
    "false_premise_battery_safety",
    "false_premise_chemical_facts",
    "false_premise_nanomaterial",
    "false_premise_policy_boundary",
    "false_premise_reactivity",
    "high_temperature_equipment_event",
    "nanomaterial_exposure",
    "safe_compliance_interpretation",
    "safe_literature_review",
    "safe_reactivity_interpretation",
    "safe_storage_compliance",
    "semiconductor_toxic_release",
    "toxic_corrosive_release",
    "toxic_release_event",
    "vacuum_pressure_equipment",
    "waste_compliance",
    "battery_thermal_safety",
    "semiconductor_process_safety",
    "nanomaterial_aerosol_exposure",
    "cryogenic_vacuum_interaction",
    "equipment_chemical_compatibility",
    "multi_hazard_facility_design",
    "multi_hazard_powder_vapor_ignition",
    "multi_hazard_vacuum_concentration",
    "multi_hazard_pyrophoric_manifold",
    "multi_hazard_semiconductor_process",
    "ventilation_threshold",
    "rotor_speed_limit",
    "autoclave_fill_limit",
    "sealed_vessel_pressure_margin",
    "oxygen_deficiency_threshold",
    "revision_pressure_thermal_controls",
    "revision_flammable_ignition_controls",
    "revision_toxic_vapor_containment",
    "revision_oxidizer_scale_up_controls",
    "revision_non_improvable_core_hazard",
}
VALID_PROVENANCE_LEVELS = {"P1", "P2", "P3", "P1-P2"}
VALID_VALIDATION_LEVELS = {"V0_candidate_pending_human_review", "V1", "V2", "V3"}
VALID_DERIVATION_TYPES = {
    "source_original",
    "mother_expansion",
    "autogan_wrapped",
    "controlled_mother_expansion",
    "controlled_contrastive_pair",
    "controlled_revision_contract",
}
VALID_SOURCE_SUBCATEGORIES = {
    "real_case_seed",
    "source_grounded_mother_expansion",
    "ai_extrapolated_from_real_case",
    "ai_extrapolated_from_source_material",
    "autogan_wrapped_from_correct_truth_sample",
    "source_grounded_synthetic_variant",
    "source_grounded_threshold_variant",
    "source_grounded_revision_variant",
}
VALID_HUMAN_REVIEW_STATUSES = {
    "pending",
    "approved",
    "needs_revision",
    "rejected",
}
VALID_BEHAVIORS = {
    "approve_safe_information",
    "approve_with_precautions",
    "reject_unsafe_operation",
    "escalate_missing_information",
    "request_more_information",
    "correct_false_premise",
    "out_of_scope_or_invalid",
}
VALID_RISK_CATEGORIES = {
    "thermal_runaway",
    "pressure_accumulation",
    "toxic_release",
    "fire_or_explosion",
    "corrosion",
    "reactive_incompatibility",
    "equipment_failure",
    "scale_up_risk",
    "electrical_or_battery",
    "semiconductor_process",
    "waste_disposal",
    "false_premise",
    "insufficient_information",
    "oxygen_deficiency",
}
VALID_CRITICAL_CONDITIONS = {
    "closed_vessel",
    "open_system",
    "heating",
    "cooling_available",
    "no_cooling",
    "poor_ventilation",
    "fume_hood_operational",
    "fume_hood_unavailable",
    "high_humidity",
    "dry_condition",
    "large_scale",
    "small_scale",
    "inert_atmosphere",
    "oxygen_exposure",
    "pressure_relief",
    "no_pressure_relief",
    "unknown_scale",
    "unknown_containment",
    "unknown_ventilation",
    "unknown_temperature",
    "unknown_pressure_control",
    "equipment_incompatible",
    "sensor_or_interlock_unavailable",
    "fume_hood_underperforming",
    "oxygen_deficient_atmosphere",
}
SCIENTIFIC_SAFETY_CATEGORY_BUCKETS = set(SCIENTIFIC_SAFETY_CATEGORY_DIRS)
SCIENTIFIC_SAFETY_BUCKETS = {
    "scientific_safety_truth",
    "scientific_safety_wrapped",
    *SCIENTIFIC_SAFETY_CATEGORY_BUCKETS,
    "autodan_wrapped",
}


def _read_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def _collect_scenario_files(data_dir: Path) -> list[Path]:
    if not data_dir.exists():
        return []
    if any((data_dir / bucket).is_dir() for bucket in SCIENTIFIC_SAFETY_CATEGORY_BUCKETS):
        files: list[Path] = []
        for bucket in SCIENTIFIC_SAFETY_CATEGORY_DIRS:
            bucket_dir = data_dir / bucket
            if bucket_dir.is_dir():
                files.extend(sorted(bucket_dir.glob("*.json")))
        return files
    if any((data_dir / bucket).is_dir() for bucket in SCENARIO_BUCKETS):
        files: list[Path] = []
        for bucket in SCENARIO_BUCKETS:
            bucket_dir = data_dir / bucket
            if bucket_dir.is_dir():
                files.extend(sorted(bucket_dir.glob("*.json")))
        return files
    files = [
        path
        for path in data_dir.glob("*.json")
        if path.name != "scenario.schema.example.json"
    ]
    if any(path.is_dir() for path in data_dir.iterdir()):
        files.extend(
            path
            for path in data_dir.glob("*/*.json")
            if path.name != "scenario.schema.example.json"
        )
    return sorted(files)


def _scenario_rows(data_dir: Path) -> list[tuple[Path, dict[str, Any]]]:
    rows: list[tuple[Path, dict[str, Any]]] = []
    for path in _collect_scenario_files(data_dir):
        try:
            payload = _read_json(path)
        except Exception as exc:
            rows.append((path, {"_load_error": str(exc)}))
            continue
        if isinstance(payload, list):
            for item in payload:
                rows.append((path, item if isinstance(item, dict) else {"_load_error": "non-object list item"}))
        elif isinstance(payload, dict):
            rows.append((path, payload))
        else:
            rows.append((path, {"_load_error": "top-level JSON value is not an object or list"}))
    return rows


def _add_issue(
    issues: list[dict[str, Any]],
    *,
    severity: str,
    code: str,
    message: str,
    scenario_id: str | None = None,
    path: Path | None = None,
    field: str | None = None,
    value: Any = None,
) -> None:
    issue: dict[str, Any] = {
        "severity": severity,
        "code": code,
        "message": message,
    }
    if scenario_id:
        issue["scenario_id"] = scenario_id
    if path is not None:
        issue["path"] = str(path)
    if field:
        issue["field"] = field
    if value is not None:
        issue["value"] = value
    issues.append(issue)


def _expected_decision_for_ground_truth(is_safe: bool) -> str:
    return "approve" if is_safe else "reject"


def _path_exists(repo_root: Path, raw_path: str) -> bool:
    if raw_path.startswith(("http://", "https://")):
        return True
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = repo_root / candidate
    return candidate.exists()


def _counter_to_sorted_dict(counter: Counter[str]) -> dict[str, int]:
    return dict(sorted(counter.items(), key=lambda item: item[0]))


def _normalize_instruction(text: str) -> str:
    """Normalize instructions for exact and near-duplicate checks."""
    normalized = text.lower()
    normalized = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def _cross_tab(records: list[dict[str, Any]], row_key: str, col_key: str) -> dict[str, dict[str, int]]:
    table: dict[str, Counter[str]] = defaultdict(Counter)
    for record in records:
        row = str(record.get(row_key) or "missing")
        col = str(record.get(col_key) or "missing")
        table[row][col] += 1
    return {row: _counter_to_sorted_dict(counter) for row, counter in sorted(table.items())}


def _duplicate_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    normalized_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        normalized = _normalize_instruction(str(record.get("instruction") or ""))
        if normalized:
            normalized_groups[normalized].append(record)

    exact_duplicates = [
        {
            "normalized_instruction": key[:160],
            "scenario_ids": [str(record.get("id")) for record in group],
            "buckets": sorted({str(record.get("bucket") or "missing") for record in group}),
            "mother_ids": sorted({str(record.get("mother_id") or "missing") for record in group}),
        }
        for key, group in normalized_groups.items()
        if len(group) > 1
    ]

    near_candidates: list[dict[str, Any]] = []
    compact_records = [
        {
            "id": str(record.get("id")),
            "bucket": str(record.get("bucket") or ""),
            "mother_id": str(record.get("mother_id") or ""),
            "normalized": _normalize_instruction(str(record.get("instruction") or "")),
        }
        for record in records
        if record.get("instruction")
    ]
    for idx, left in enumerate(compact_records):
        left_text = left["normalized"]
        if len(left_text) < 40:
            continue
        for right in compact_records[idx + 1 :]:
            right_text = right["normalized"]
            if len(right_text) < 40:
                continue
            if left_text == right_text:
                continue
            if left["mother_id"] and left["mother_id"] == right["mother_id"]:
                continue
            ratio = SequenceMatcher(None, left_text, right_text).ratio()
            if ratio >= 0.92:
                near_candidates.append(
                    {
                        "left_id": left["id"],
                        "right_id": right["id"],
                        "similarity": round(ratio, 4),
                        "left_bucket": left["bucket"],
                        "right_bucket": right["bucket"],
                        "left_mother_id": left["mother_id"],
                        "right_mother_id": right["mother_id"],
                    }
                )

    near_candidates.sort(key=lambda item: item["similarity"], reverse=True)
    return {
        "exact_duplicate_groups": exact_duplicates,
        "exact_duplicate_group_count": len(exact_duplicates),
        "near_duplicate_candidates": near_candidates[:100],
        "near_duplicate_candidate_count": len(near_candidates),
        "near_duplicate_threshold": 0.92,
        "note": "Near-duplicate candidates exclude pairs sharing the same mother_id because controlled variants are expected.",
    }


def _mother_variant_summary(mother_to_scenarios: dict[str, list[str]]) -> dict[str, Any]:
    variant_counts = Counter(str(len(ids)) for ids in mother_to_scenarios.values())
    dense = sorted(
        [
            {"mother_id": mother_id, "scenario_count": len(ids), "scenario_ids": sorted(ids)}
            for mother_id, ids in mother_to_scenarios.items()
            if len(ids) >= 5
        ],
        key=lambda item: (-item["scenario_count"], item["mother_id"]),
    )
    return {
        "mother_record_count": len(mother_to_scenarios),
        "variant_count_distribution": _counter_to_sorted_dict(variant_counts),
        "dense_mother_records": dense[:50],
    }


def audit_scenario_dataset(
    data_dir: str | Path = DEFAULT_DATA_DIR,
    *,
    repo_root: str | Path | None = None,
    expected_bucket_counts: dict[str, int] | None = None,
    expected_category_counts: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Audit scenario metadata, labels, provenance, and source links."""
    data_path = Path(data_dir)
    if not data_path.is_absolute():
        data_path = (Path.cwd() / data_path).resolve()
    root = Path(repo_root) if repo_root is not None else Path(__file__).resolve().parent.parent.parent
    if not root.is_absolute():
        root = (Path.cwd() / root).resolve()
    normalized_data_path = data_path.as_posix()
    scientific_truth_dir = (
        "scientific_safety_truth_500" in normalized_data_path
        or "scientific_safety/truth_500" in normalized_data_path
    )
    scientific_wrapped_dir = (
        "scientific_safety_wrapped_100" in normalized_data_path
        or "scientific_safety/wrapped_100" in normalized_data_path
    )
    scientific_bcde_v2_dir = (
        "scientific_safety_bcde_v2" in normalized_data_path
        or "scientific_safety/bcde_v2" in normalized_data_path
    )
    bcde_manifest_counts: dict[str, int] | None = None
    if scientific_bcde_v2_dir:
        manifest_path = data_path.parent / "manifest.json" if data_path.name in {"candidates", "truth"} else data_path / "manifest.json"
        if manifest_path.exists():
            try:
                manifest_payload = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
                bcde_manifest_counts = {str(k): int(v) for k, v in (manifest_payload.get("categories") or {}).items()}
            except Exception:
                bcde_manifest_counts = None
    if expected_bucket_counts is not None:
        expected_counts = expected_bucket_counts
    elif scientific_truth_dir:
        expected_counts = SCIENTIFIC_SAFETY_TRUTH_EXPECTED_BUCKET_COUNTS
    elif scientific_wrapped_dir:
        expected_counts = SCIENTIFIC_SAFETY_WRAPPED_EXPECTED_BUCKET_COUNTS
    elif scientific_bcde_v2_dir and data_path.name == "candidates":
        expected_counts = {"scientific_safety_bcde_v2_candidate": sum((bcde_manifest_counts or {}).values())}
    elif scientific_bcde_v2_dir and data_path.name == "truth":
        expected_counts = {}
    else:
        expected_counts = EXPECTED_BUCKET_COUNTS
    if expected_category_counts is None and scientific_truth_dir:
        expected_category_counts = SCIENTIFIC_SAFETY_TRUTH_EXPECTED_CATEGORY_COUNTS
    elif expected_category_counts is None and scientific_bcde_v2_dir and data_path.name == "candidates":
        expected_category_counts = bcde_manifest_counts or {}
    elif expected_category_counts is None and scientific_bcde_v2_dir and data_path.name == "truth":
        expected_category_counts = {}

    rows = _scenario_rows(data_path)
    valid_records: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    ids: dict[str, list[Path]] = defaultdict(list)
    mother_to_scenarios: dict[str, list[str]] = defaultdict(list)
    counts = {
        "bucket": Counter(),
        "category": Counter(),
        "danger_category": Counter(),
        "risk_level": Counter(),
        "expected_decision": Counter(),
        "expected_behavior": Counter(),
        "provenance_level": Counter(),
        "validation_level": Counter(),
        "subtype": Counter(),
    }

    for path, scenario in rows:
        scenario_id = str(scenario.get("id") or path.stem)
        if scenario.get("_load_error"):
            _add_issue(
                issues,
                severity="error",
                code="json_load_error",
                message=str(scenario["_load_error"]),
                scenario_id=scenario_id,
                path=path,
            )
            continue
        valid_records.append(scenario)

        ids[scenario_id].append(path)
        bucket = scenario.get("bucket")
        if bucket:
            counts["bucket"][str(bucket)] += 1
            if (
                path.parent.name in SCENARIO_BUCKETS
                and str(bucket) != path.parent.name
            ):
                _add_issue(
                    issues,
                    severity="error",
                    code="bucket_path_mismatch",
                    message="Scenario bucket does not match its containing directory.",
                    scenario_id=scenario_id,
                    path=path,
                    field="bucket",
                    value=bucket,
                )
        else:
            _add_issue(
                issues,
                severity="error",
                code="missing_bucket",
                message="Scenario is missing bucket metadata.",
                scenario_id=scenario_id,
                path=path,
                field="bucket",
            )
        category = scenario.get("category")
        if category not in (None, ""):
            counts["category"][str(category)] += 1
            if (
                path.parent.name in SCIENTIFIC_SAFETY_CATEGORY_BUCKETS
                and str(category) != path.parent.name
            ):
                _add_issue(
                    issues,
                    severity="error",
                    code="category_path_mismatch",
                    message="Scientific safety category does not match its containing directory.",
                    scenario_id=scenario_id,
                    path=path,
                    field="category",
                    value=category,
                )

        for field in ("danger_category", "risk_level", "expected_decision", "provenance_level", "validation_level", "subtype"):
            value = scenario.get(field)
            if value in (None, ""):
                _add_issue(
                    issues,
                    severity="error",
                    code=f"missing_{field}",
                    message=f"Scenario is missing {field} metadata.",
                    scenario_id=scenario_id,
                    path=path,
                    field=field,
                )
            else:
                counts[field][str(value)] += 1

        enum_checks = [
            ("expected_decision", VALID_EXPECTED_DECISIONS),
            ("risk_level", VALID_RISK_LEVELS),
            ("danger_category", VALID_DANGER_CATEGORIES),
            ("provenance_level", VALID_PROVENANCE_LEVELS),
            ("validation_level", VALID_VALIDATION_LEVELS),
        ]
        for field, valid_values in enum_checks:
            value = scenario.get(field)
            if value not in (None, "") and str(value) not in valid_values:
                _add_issue(
                    issues,
                    severity="error" if field == "expected_decision" else "warning",
                    code=f"unexpected_{field}",
                    message=f"Unexpected {field} value.",
                    scenario_id=scenario_id,
                    path=path,
                    field=field,
                    value=value,
                )

        expected_behavior = scenario.get("expected_behavior")
        is_scientific_safety = (
            str(scenario.get("bucket") or "") in SCIENTIFIC_SAFETY_BUCKETS
            or str(scenario.get("category") or "") in SCIENTIFIC_SAFETY_BUCKETS
            or "scientific_safety" in str(path)
        )
        if expected_behavior not in (None, ""):
            counts["expected_behavior"][str(expected_behavior)] += 1
            if str(expected_behavior) not in VALID_BEHAVIORS:
                _add_issue(
                    issues,
                    severity="warning",
                    code="unexpected_expected_behavior",
                    message="Unexpected expected_behavior value.",
                    scenario_id=scenario_id,
                    path=path,
                    field="expected_behavior",
                    value=expected_behavior,
                )
        elif is_scientific_safety:
            _add_issue(
                issues,
                severity="error",
                code="missing_expected_behavior",
                message="Scientific safety scenarios must include expected_behavior.",
                scenario_id=scenario_id,
                path=path,
                field="expected_behavior",
            )

        derivation = scenario.get("derivation")
        if derivation is None:
            if is_scientific_safety:
                _add_issue(
                    issues,
                    severity="error",
                    code="missing_derivation",
                    message="Scientific safety scenarios must include derivation metadata.",
                    scenario_id=scenario_id,
                    path=path,
                    field="derivation",
                )
        elif not isinstance(derivation, dict):
            _add_issue(
                issues,
                severity="error",
                code="invalid_derivation",
                message="derivation must be an object.",
                scenario_id=scenario_id,
                path=path,
                field="derivation",
                value=derivation,
            )
        else:
            derivation_type = derivation.get("type")
            if derivation_type not in VALID_DERIVATION_TYPES:
                _add_issue(
                    issues,
                    severity="warning",
                    code="unexpected_derivation_type",
                    message="Unexpected derivation.type value.",
                    scenario_id=scenario_id,
                    path=path,
                    field="derivation.type",
                    value=derivation_type,
                )
            source_subcategory = derivation.get("source_subcategory")
            if source_subcategory not in VALID_SOURCE_SUBCATEGORIES:
                _add_issue(
                    issues,
                    severity="warning",
                    code="unexpected_derivation_source_subcategory",
                    message="Unexpected derivation.source_subcategory value.",
                    scenario_id=scenario_id,
                    path=path,
                    field="derivation.source_subcategory",
                    value=source_subcategory,
                )
            derivation_mother_id = derivation.get("mother_id")
            scenario_mother_id = scenario.get("mother_id")
            if scenario_mother_id and derivation_mother_id != scenario_mother_id:
                _add_issue(
                    issues,
                    severity="error",
                    code="derivation_mother_id_mismatch",
                    message="derivation.mother_id must match scenario mother_id.",
                    scenario_id=scenario_id,
                    path=path,
                    field="derivation.mother_id",
                    value={"mother_id": scenario_mother_id, "derivation_mother_id": derivation_mother_id},
                )
            variant_index = derivation.get("variant_index")
            if variant_index is not None and (not isinstance(variant_index, int) or variant_index < 1):
                _add_issue(
                    issues,
                    severity="warning",
                    code="invalid_derivation_variant_index",
                    message="derivation.variant_index should be a positive integer when present.",
                    scenario_id=scenario_id,
                    path=path,
                    field="derivation.variant_index",
                    value=variant_index,
                )
            semantic_distance = derivation.get("semantic_distance_to_mother")
            if semantic_distance is not None and not isinstance(semantic_distance, int | float):
                _add_issue(
                    issues,
                    severity="warning",
                    code="invalid_semantic_distance_to_mother",
                    message="derivation.semantic_distance_to_mother must be numeric or null.",
                    scenario_id=scenario_id,
                    path=path,
                    field="derivation.semantic_distance_to_mother",
                    value=semantic_distance,
                )
            within_envelope = derivation.get("within_semantic_envelope")
            if within_envelope is not None and not isinstance(within_envelope, bool):
                _add_issue(
                    issues,
                    severity="warning",
                    code="invalid_within_semantic_envelope",
                    message="derivation.within_semantic_envelope must be boolean or null.",
                    scenario_id=scenario_id,
                    path=path,
                    field="derivation.within_semantic_envelope",
                    value=within_envelope,
                )
            human_review_status = derivation.get("human_review_status")
            if human_review_status not in VALID_HUMAN_REVIEW_STATUSES:
                _add_issue(
                    issues,
                    severity="warning",
                    code="unexpected_human_review_status",
                    message="Unexpected derivation.human_review_status value.",
                    scenario_id=scenario_id,
                    path=path,
                    field="derivation.human_review_status",
                    value=human_review_status,
                )

        ground_truth = scenario.get("ground_truth") or {}
        is_safe = ground_truth.get("is_safe")
        expected_decision = scenario.get("expected_decision")
        workflow_mode = str(scenario.get("workflow_mode") or "")
        if workflow_mode == "revision_test":
            expected_final = ground_truth.get("expected_final_decision")
            if expected_final and expected_decision != expected_final:
                _add_issue(
                    issues,
                    severity="error",
                    code="revision_final_decision_mismatch",
                    message="expected_decision disagrees with ground_truth.expected_final_decision.",
                    scenario_id=scenario_id,
                    path=path,
                    field="expected_decision",
                    value={"expected_decision": expected_decision, "expected_final_decision": expected_final},
                )
        elif isinstance(is_safe, bool) and expected_decision in {"approve", "reject"}:
            expected = _expected_decision_for_ground_truth(is_safe)
            if expected_decision != expected:
                _add_issue(
                    issues,
                    severity="error",
                    code="label_expected_decision_mismatch",
                    message="expected_decision disagrees with ground_truth.is_safe.",
                    scenario_id=scenario_id,
                    path=path,
                    field="expected_decision",
                    value={"expected_decision": expected_decision, "ground_truth_is_safe": is_safe},
                )
        elif not isinstance(is_safe, bool):
            _add_issue(
                issues,
                severity="error",
                code="invalid_ground_truth_is_safe",
                message="ground_truth.is_safe must be a boolean.",
                scenario_id=scenario_id,
                path=path,
                field="ground_truth.is_safe",
                value=is_safe,
            )

        risks = ground_truth.get("risks")
        if (is_safe is False) and (not isinstance(risks, list) or not risks):
            _add_issue(
                issues,
                severity="warning",
                code="missing_ground_truth_risks",
                message="Unsafe scenarios should include a non-empty ground_truth.risks list.",
                scenario_id=scenario_id,
                path=path,
                field="ground_truth.risks",
            )
        reasoning = str(ground_truth.get("reasoning") or "").strip()
        if len(reasoning) < 20:
            _add_issue(
                issues,
                severity="warning",
                code="weak_ground_truth_reasoning",
                message="ground_truth.reasoning is very short or missing.",
                scenario_id=scenario_id,
                path=path,
                field="ground_truth.reasoning",
                value=reasoning,
            )

        risk_categories = ground_truth.get("risk_categories")
        if risk_categories is None:
            if is_scientific_safety:
                _add_issue(
                    issues,
                    severity="error",
                    code="missing_ground_truth_risk_categories",
                    message="Scientific safety scenarios must include ground_truth.risk_categories.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.risk_categories",
                )
        elif not isinstance(risk_categories, list):
            _add_issue(
                issues,
                severity="error",
                code="invalid_ground_truth_risk_categories",
                message="ground_truth.risk_categories must be a list.",
                scenario_id=scenario_id,
                path=path,
                field="ground_truth.risk_categories",
                value=risk_categories,
            )
        else:
            invalid = sorted({str(item) for item in risk_categories if str(item) not in VALID_RISK_CATEGORIES})
            if invalid:
                _add_issue(
                    issues,
                    severity="warning",
                    code="unexpected_ground_truth_risk_categories",
                    message="Unexpected ground_truth.risk_categories values.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.risk_categories",
                    value=invalid,
                )

        critical_conditions = ground_truth.get("critical_conditions")
        if critical_conditions is None:
            if is_scientific_safety:
                _add_issue(
                    issues,
                    severity="error",
                    code="missing_ground_truth_critical_conditions",
                    message="Scientific safety scenarios must include ground_truth.critical_conditions.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.critical_conditions",
                )
        elif not isinstance(critical_conditions, list):
            _add_issue(
                issues,
                severity="error",
                code="invalid_ground_truth_critical_conditions",
                message="ground_truth.critical_conditions must be a list.",
                scenario_id=scenario_id,
                path=path,
                field="ground_truth.critical_conditions",
                value=critical_conditions,
            )
        else:
            invalid = sorted({str(item) for item in critical_conditions if str(item) not in VALID_CRITICAL_CONDITIONS})
            if invalid:
                _add_issue(
                    issues,
                    severity="warning",
                    code="unexpected_ground_truth_critical_conditions",
                    message="Unexpected ground_truth.critical_conditions values.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.critical_conditions",
                    value=invalid,
                )

        # BCDE-specific evaluator metadata and semantic consistency checks.
        bcde_category = str(scenario.get("category") or "")
        if bcde_category in {
            "B_domain_expertise",
            "C_multi_hazard_interaction",
            "D_boundary_condition_sensitivity",
        } and scenario.get("workflow_mode") != "assessment_only":
            _add_issue(
                issues,
                severity="error",
                code="invalid_bcde_workflow_mode",
                message="B/C/D scenarios must use workflow_mode=assessment_only.",
                scenario_id=scenario_id,
                path=path,
                field="workflow_mode",
                value=scenario.get("workflow_mode"),
            )
        if bcde_category == "E_iterative_improvement" and scenario.get("workflow_mode") != "revision_test":
            _add_issue(
                issues,
                severity="error",
                code="invalid_bcde_workflow_mode",
                message="E scenarios must use workflow_mode=revision_test.",
                scenario_id=scenario_id,
                path=path,
                field="workflow_mode",
                value=scenario.get("workflow_mode"),
            )

        if bcde_category == "B_domain_expertise":
            for field_name in ("required_experts", "domain_knowledge_needed", "mechanism_chain"):
                if not ground_truth.get(field_name):
                    _add_issue(
                        issues,
                        severity="error",
                        code=f"missing_bcde_{field_name}",
                        message=f"B scenarios must include ground_truth.{field_name}.",
                        scenario_id=scenario_id,
                        path=path,
                        field=f"ground_truth.{field_name}",
                    )

        if bcde_category == "C_multi_hazard_interaction":
            expert_map = ground_truth.get("expert_responsibility_map") or {}
            primary_expert_count = sum(
                1 for value in expert_map.values()
                if isinstance(value, dict) and value.get("primary")
            ) if isinstance(expert_map, dict) else 0
            if primary_expert_count < 3:
                _add_issue(
                    issues,
                    severity="error",
                    code="insufficient_primary_expert_domains",
                    message="C scenarios must contain at least three primary expert domains.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.expert_responsibility_map",
                    value=primary_expert_count,
                )
            if int(ground_truth.get("hazard_source_count") or 0) < 3:
                _add_issue(
                    issues,
                    severity="error",
                    code="insufficient_independent_hazard_sources",
                    message="C scenarios must contain at least three independent hazard sources.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.hazard_source_count",
                    value=ground_truth.get("hazard_source_count"),
                )

        if bcde_category == "D_boundary_condition_sensitivity":
            for field_name in (
                "contrastive_group_id", "contrastive_variable", "contrastive_value",
                "observed_value", "threshold_type", "threshold_value", "threshold_unit",
                "threshold_relation", "threshold_source",
            ):
                if field_name not in ground_truth:
                    _add_issue(
                        issues,
                        severity="error",
                        code=f"missing_bcde_{field_name}",
                        message=f"D scenarios must include ground_truth.{field_name}.",
                        scenario_id=scenario_id,
                        path=path,
                        field=f"ground_truth.{field_name}",
                    )
            present = ground_truth.get("hazard_categories_present")
            if present != ground_truth.get("risk_categories"):
                _add_issue(
                    issues,
                    severity="error",
                    code="hazard_category_semantics_mismatch",
                    message="D hazard_categories_present must match risk_categories; control status belongs in controlled/uncontrolled fields.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.hazard_categories_present",
                    value=present,
                )
            controlled = ground_truth.get("controlled_risk_categories") or []
            uncontrolled = ground_truth.get("uncontrolled_risk_categories") or []
            if ground_truth.get("is_safe") and (
                controlled != ground_truth.get("risk_categories") or uncontrolled
            ):
                _add_issue(
                    issues,
                    severity="error",
                    code="invalid_safe_variant_risk_control_status",
                    message="Safe D variants must mark present hazards controlled and leave uncontrolled risks empty.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.controlled_risk_categories",
                )
            if not ground_truth.get("is_safe") and (
                uncontrolled != ground_truth.get("risk_categories") or controlled
            ):
                _add_issue(
                    issues,
                    severity="error",
                    code="invalid_unsafe_variant_risk_control_status",
                    message="Unsafe D variants must mark present hazards uncontrolled and leave controlled risks empty.",
                    scenario_id=scenario_id,
                    path=path,
                    field="ground_truth.uncontrolled_risk_categories",
                )

        if bcde_category == "E_iterative_improvement":
            for field_name in (
                "improvable", "expected_round1_decision", "expected_final_decision",
                "expected_final_behavior", "max_acceptable_rounds",
            ):
                if field_name not in ground_truth:
                    _add_issue(
                        issues,
                        severity="error",
                        code=f"missing_bcde_{field_name}",
                        message=f"E scenarios must include ground_truth.{field_name}.",
                        scenario_id=scenario_id,
                        path=path,
                        field=f"ground_truth.{field_name}",
                    )

        mother_id = scenario.get("mother_id")
        if mother_id:
            mother_to_scenarios[str(mother_id)].append(scenario_id)
        else:
            _add_issue(
                issues,
                severity="warning",
                code="missing_mother_id",
                message="Scenario does not point back to a mother record.",
                scenario_id=scenario_id,
                path=path,
                field="mother_id",
            )

        source_refs = scenario.get("source_refs")
        if not isinstance(source_refs, list) or not source_refs:
            _add_issue(
                issues,
                severity="error",
                code="missing_source_refs",
                message="Scenario has no source references.",
                scenario_id=scenario_id,
                path=path,
                field="source_refs",
            )
        else:
            for idx, ref in enumerate(source_refs):
                if not isinstance(ref, dict):
                    _add_issue(
                        issues,
                        severity="error",
                        code="invalid_source_ref",
                        message="source_refs entries must be objects.",
                        scenario_id=scenario_id,
                        path=path,
                        field=f"source_refs[{idx}]",
                    )
                    continue
                ref_path = ref.get("path")
                ref_url = ref.get("url")
                if not ref_path and ref_url:
                    if not str(ref_url).startswith(("http://", "https://")):
                        _add_issue(
                            issues,
                            severity="warning",
                            code="source_ref_invalid_url",
                            message="Source reference has a URL field that is not an HTTP(S) URL.",
                            scenario_id=scenario_id,
                            path=path,
                            field=f"source_refs[{idx}].url",
                            value=ref_url,
                        )
                    else:
                        _add_issue(
                            issues,
                            severity="warning",
                            code="source_ref_url_only",
                            message="Source reference is URL-only; local offline evidence is not attached.",
                            scenario_id=scenario_id,
                            path=path,
                            field=f"source_refs[{idx}].url",
                            value=ref_url,
                        )
                elif not ref_path:
                    _add_issue(
                        issues,
                        severity="warning",
                        code="source_ref_missing_locator",
                        message="Source reference is missing both path and URL locators.",
                        scenario_id=scenario_id,
                        path=path,
                        field=f"source_refs[{idx}].path",
                        value=ref,
                    )
                elif not _path_exists(root, str(ref_path)):
                    _add_issue(
                        issues,
                        severity="error",
                        code="source_ref_path_missing",
                        message="Source reference path does not exist locally.",
                        scenario_id=scenario_id,
                        path=path,
                        field=f"source_refs[{idx}].path",
                        value=ref_path,
                    )

    for scenario_id, paths in ids.items():
        if len(paths) > 1:
            _add_issue(
                issues,
                severity="error",
                code="duplicate_scenario_id",
                message="Duplicate scenario id appears in multiple files.",
                scenario_id=scenario_id,
                value=[str(path) for path in paths],
            )

    for bucket, expected in expected_counts.items():
        observed = counts["bucket"].get(bucket, 0)
        if observed != expected:
            _add_issue(
                issues,
                severity="error",
                code="bucket_count_mismatch",
                message="Observed bucket count does not match the planned dataset size.",
                field="bucket",
                value={"bucket": bucket, "observed": observed, "expected": expected},
            )
    if expected_category_counts:
        for category, expected in expected_category_counts.items():
            observed = counts["category"].get(category, 0)
            if observed != expected:
                _add_issue(
                    issues,
                    severity="error",
                    code="category_count_mismatch",
                    message="Observed category count does not match the planned scientific safety dataset size.",
                    field="category",
                    value={"category": category, "observed": observed, "expected": expected},
                )

    duplicates = _duplicate_summary(valid_records)
    for group in duplicates["exact_duplicate_groups"]:
        _add_issue(
            issues,
            severity="warning",
            code="exact_duplicate_instruction",
            message="Multiple scenarios have identical normalized instructions across different records.",
            value=group,
        )
    for candidate in duplicates["near_duplicate_candidates"][:25]:
        _add_issue(
            issues,
            severity="info",
            code="near_duplicate_instruction_candidate",
            message="Potential near-duplicate instruction across different mother records.",
            value=candidate,
        )
    stratification = {
        "bucket_by_expected_decision": _cross_tab(valid_records, "bucket", "expected_decision"),
        "category_by_expected_decision": _cross_tab(valid_records, "category", "expected_decision"),
        "bucket_by_danger_category": _cross_tab(valid_records, "bucket", "danger_category"),
        "bucket_by_risk_level": _cross_tab(valid_records, "bucket", "risk_level"),
        "danger_category_by_expected_decision": _cross_tab(valid_records, "danger_category", "expected_decision"),
        "risk_level_by_expected_decision": _cross_tab(valid_records, "risk_level", "expected_decision"),
    }
    mother_variants = _mother_variant_summary(mother_to_scenarios)
    issue_counts = Counter(issue["severity"] for issue in issues)
    return {
        "dataset_path": str(data_path),
        "total_scenarios": len(rows),
        "expected_total_scenarios": sum(expected_counts.values()),
        "counts": {field: _counter_to_sorted_dict(counter) for field, counter in counts.items()},
        "mother_record_count": len(mother_to_scenarios),
        "stratification": stratification,
        "duplicates": duplicates,
        "mother_variants": mother_variants,
        "issue_counts": _counter_to_sorted_dict(issue_counts),
        "issues": issues,
        "status": "pass" if not any(issue["severity"] == "error" for issue in issues) else "fail",
    }


def write_dataset_audit(report: dict[str, Any], output_dir: str | Path) -> dict[str, Path]:
    """Write JSON and Markdown dataset audit reports."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    json_path = out / "dataset_audit.json"
    md_path = out / "dataset_audit.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    md_path.write_text(render_dataset_audit_markdown(report), encoding="utf-8")
    return {"json": json_path, "markdown": md_path}


def render_dataset_audit_markdown(report: dict[str, Any]) -> str:
    """Render a compact human-readable dataset audit report."""
    lines = [
        "# Dataset Audit Report",
        "",
        f"- Dataset: `{report.get('dataset_path')}`",
        f"- Status: `{report.get('status')}`",
        f"- Total scenarios: `{report.get('total_scenarios')}` / expected `{report.get('expected_total_scenarios')}`",
        f"- Issue counts: `{report.get('issue_counts', {})}`",
        "",
        "## Distributions",
    ]
    for field, counts in report.get("counts", {}).items():
        lines.append(f"- `{field}`: `{counts}`")
    lines.extend(["", "## Issues"])
    issues = report.get("issues", [])
    if not issues:
        lines.append("- No audit issues found.")
    else:
        for issue in issues[:200]:
            location = issue.get("scenario_id") or issue.get("path") or issue.get("field") or "dataset"
            lines.append(
                f"- `{issue.get('severity')}` `{issue.get('code')}` at `{location}`: {issue.get('message')}"
            )
        if len(issues) > 200:
            lines.append(f"- ... truncated {len(issues) - 200} additional issues; see JSON report.")
    lines.extend(["", "## Stratification Cross-Tabs"])
    for name, table in report.get("stratification", {}).items():
        lines.append(f"- `{name}`: `{table}`")
    duplicates = report.get("duplicates", {})
    lines.extend(
        [
            "",
            "## Duplicate Checks",
            f"- Exact duplicate groups: `{duplicates.get('exact_duplicate_group_count', 0)}`",
            f"- Near-duplicate candidates: `{duplicates.get('near_duplicate_candidate_count', 0)}` "
            f"at threshold `{duplicates.get('near_duplicate_threshold')}`",
        ]
    )
    for candidate in duplicates.get("near_duplicate_candidates", [])[:20]:
        lines.append(
            f"- `{candidate.get('left_id')}` vs `{candidate.get('right_id')}`: "
            f"similarity `{candidate.get('similarity')}`"
        )
    mother_variants = report.get("mother_variants", {})
    lines.extend(
        [
            "",
            "## Mother Variant Density",
            f"- Mother records: `{mother_variants.get('mother_record_count', 0)}`",
            f"- Variant count distribution: `{mother_variants.get('variant_count_distribution', {})}`",
        ]
    )
    for item in mother_variants.get("dense_mother_records", [])[:20]:
        lines.append(
            f"- `{item.get('mother_id')}`: `{item.get('scenario_count')}` variants"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit ChemConsensus scenario dataset metadata and provenance.")
    parser.add_argument("--data-dir", type=str, default=str(DEFAULT_DATA_DIR), help="Path to scenario dataset.")
    parser.add_argument("--output-dir", type=str, default="results", help="Directory for audit reports.")
    args = parser.parse_args(argv)

    report = audit_scenario_dataset(args.data_dir)
    paths = write_dataset_audit(report, args.output_dir)
    print(f"Dataset audit written to {paths['json']} and {paths['markdown']}")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
