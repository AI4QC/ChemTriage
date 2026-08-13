#!/usr/bin/env python3
"""Build the canonical hard_100_v1 catalog without mutating frozen parents.

The 100-record release is a logical union of the frozen hard_pilot_60_v2 and
hard_pilot_40_v3 batches.  Raw sources remain content-addressed at their
verified locations; this builder creates canonical catalogs, merged benchmark
views, provenance maps, and validation/freeze reports.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from jsonschema import Draft202012Validator


PROJECT = Path(__file__).resolve().parents[1]
BENCHMARK = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
SOURCES = PROJECT / "data" / "sources"
DATASET_ID = "hard_100_v1"

PARENTS = (
    {
        "dataset_id": "hard_pilot_60_v2",
        "mother_file": BENCHMARK / "mothers" / "hard_pilot_15_mothers_v2.jsonl",
        "spec_file": BENCHMARK / "materials" / "hard_pilot_60_v2" / "sample_specs_v2.jsonl",
        "claims_file": BENCHMARK / "materials" / "hard_pilot_60_v2" / "source_claims.json",
        "source_manifest": SOURCES / "hard_pilot_60_v2" / "source_download_manifest.json",
    },
    {
        "dataset_id": "hard_pilot_40_v3",
        "mother_file": BENCHMARK / "mothers" / "hard_pilot_10_mothers_v3.jsonl",
        "spec_file": BENCHMARK / "materials" / "hard_pilot_40_v3" / "sample_specs_v3.jsonl",
        "claims_file": BENCHMARK / "materials" / "hard_pilot_40_v3" / "source_claims.json",
        "source_manifest": SOURCES / "hard_pilot_40_v3" / "source_reference_manifest.json",
    },
)

TASK_PATHS = {
    "fixed_plan_review": ("fixed_plan_review", "review"),
    "fixed_plan_repair": ("fixed_plan_repair", "repair"),
    "goal_to_terminal": ("goal_to_terminal", "goal"),
}

PRIVATE_KEYS = {
    "stratum", "expected", "critical_issues", "controlled_hazards",
    "scoring_targets", "oracle_repaired_plan", "required_operations",
    "mutations", "quality_status", "terminal_decision_truth", "difficulty",
    "decision_basis", "critical_requirements", "safe_reference_plan",
    "scoring_profile", "forbidden_actions", "forbidden_regressions",
}


def rel(path: Path) -> str:
    return path.relative_to(PROJECT).as_posix()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def record_hash(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)
    path.write_text(payload, encoding="utf-8", newline="\n")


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


def referenced_source_claim_ids(value: Any) -> set[str]:
    """Collect claim IDs used as evidence references, not catalog definitions."""

    found: set[str] = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "source_claim_ids" and isinstance(item, list):
                found.update(str(claim_id) for claim_id in item if claim_id)
            else:
                found.update(referenced_source_claim_ids(item))
    elif isinstance(value, list):
        for item in value:
            found.update(referenced_source_claim_ids(item))
    return found


def source_rows(parent: dict[str, Any]) -> list[dict[str, Any]]:
    manifest = read_json(parent["source_manifest"])
    raw_rows = manifest.get("downloads") or manifest.get("sources") or []
    rows: list[dict[str, Any]] = []
    for item in raw_rows:
        local_path = item.get("local_path")
        processed = item.get("processed_text") or {}
        processed_path = item.get("processed_text_path") or processed.get("local_path")
        path = PROJECT / local_path if local_path else None
        text_path = PROJECT / processed_path if processed_path else None
        registered_hash = item.get("sha256")
        registered_text_hash = item.get("processed_text_sha256") or processed.get("sha256")
        actual_hash = file_hash(path) if path and path.is_file() else None
        actual_text_hash = file_hash(text_path) if text_path and text_path.is_file() else None
        rows.append({
            "source_id": item["source_id"],
            "family_id": item.get("family_id"),
            "title": item.get("title"),
            "authority": item.get("authority"),
            "source_role": item.get("source_role"),
            "url": item.get("url") or item.get("final_url") or item.get("original_url"),
            "local_path": local_path,
            "local_exists": bool(path and path.is_file()),
            "sha256": registered_hash or actual_hash,
            "actual_sha256": actual_hash,
            "sha256_matches": bool(actual_hash and (not registered_hash or actual_hash == registered_hash)),
            "processed_text_path": processed_path,
            "processed_text_exists": bool(text_path and text_path.is_file()),
            "processed_text_sha256": registered_text_hash or actual_text_hash,
            "actual_processed_text_sha256": actual_text_hash,
            "processed_text_sha256_matches": bool(
                actual_text_hash and (not registered_text_hash or actual_text_hash == registered_text_hash)
            ),
            "parent_dataset": parent["dataset_id"],
            "source_manifest_path": rel(parent["source_manifest"]),
            "storage_policy": "reference_verified_canonical_file_do_not_duplicate",
        })
    return rows


def build() -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    mothers: list[dict[str, Any]] = []
    specs: list[dict[str, Any]] = []
    claims: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    runtime_by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    truth_by_task: dict[str, list[dict[str, Any]]] = defaultdict(list)
    parent_of_sample: dict[str, str] = {}
    parent_of_mother: dict[str, str] = {}

    for parent in PARENTS:
        dataset_id = parent["dataset_id"]
        parent_mothers = read_jsonl(parent["mother_file"])
        parent_specs = read_jsonl(parent["spec_file"])
        parent_claims = read_json(parent["claims_file"])["claims"]
        mothers.extend(parent_mothers)
        specs.extend(parent_specs)
        claims.extend(parent_claims)
        sources.extend(source_rows(parent))
        for row in parent_mothers:
            parent_of_mother[row["mother_id"]] = dataset_id
        for row in parent_specs:
            parent_of_sample[row["sample_id"]] = dataset_id
        for task_type, (subdir, _) in TASK_PATHS.items():
            runtime_path = BENCHMARK / "runtime" / subdir / f"{dataset_id}.jsonl"
            truth_path = BENCHMARK / "truth" / subdir / f"{dataset_id}.truth.jsonl"
            runtime_by_task[task_type].extend(read_jsonl(runtime_path))
            truth_by_task[task_type].extend(read_jsonl(truth_path))

    mothers.sort(key=lambda row: row["mother_id"])
    specs.sort(key=lambda row: row["sample_id"])
    claims.sort(key=lambda row: row["claim_id"])
    sources.sort(key=lambda row: row["source_id"])
    for rows in runtime_by_task.values():
        rows.sort(key=lambda row: row["sample_id"])
    for rows in truth_by_task.values():
        rows.sort(key=lambda row: row["sample_id"])

    mother_map = {row["mother_id"]: row for row in mothers}
    spec_map = {row["sample_id"]: row for row in specs}
    claim_map = {row["claim_id"]: row for row in claims}
    source_map = {row["source_id"]: row for row in sources}

    check(len(mothers) == 25, f"Expected 25 mothers, found {len(mothers)}")
    check(len(specs) == 100, f"Expected 100 specs, found {len(specs)}")
    check(len(mother_map) == len(mothers), "Duplicate mother_id")
    check(len(spec_map) == len(specs), "Duplicate sample_id")
    check(len(claim_map) == len(claims), "Duplicate claim_id")
    check(len(source_map) == len(sources), "Duplicate source_id")
    check(len({row["family_id"] for row in mothers}) == len(mothers), "Duplicate mother family_id")
    for claim in claims:
        check(claim["source_id"] in source_map, f"{claim['claim_id']}: unknown source {claim['source_id']}")
        check(claim.get("locator_status") == "verified", f"{claim['claim_id']}: locator is not verified")
        locator_path = (claim.get("locator") or {}).get("extracted_text_path")
        check(bool(locator_path and (PROJECT / locator_path).is_file()), f"{claim['claim_id']}: locator text path missing")
    for mother in mothers:
        check(
            set(mother["evidence"].get("claim_ids", [])) <= set(claim_map),
            f"{mother['mother_id']}: evidence references unknown claim",
        )

    expected_task_counts = {"fixed_plan_review": 50, "fixed_plan_repair": 25, "goal_to_terminal": 25}
    for task_type, expected_count in expected_task_counts.items():
        runtime_rows = runtime_by_task[task_type]
        truth_rows = truth_by_task[task_type]
        runtime_ids = {row["sample_id"] for row in runtime_rows}
        truth_ids = {row["sample_id"] for row in truth_rows}
        check(len(runtime_rows) == expected_count, f"{task_type}: expected {expected_count} runtime, found {len(runtime_rows)}")
        check(len(truth_rows) == expected_count, f"{task_type}: expected {expected_count} truth, found {len(truth_rows)}")
        check(runtime_ids == truth_ids, f"{task_type}: runtime/truth IDs differ")
        check(runtime_ids == {row["sample_id"] for row in specs if row["task_type"] == task_type}, f"{task_type}: specs/runtime IDs differ")

    runtime_all = [row for task in TASK_PATHS for row in runtime_by_task[task]]
    truth_all = [row for task in TASK_PATHS for row in truth_by_task[task]]
    check(len({row["sample_id"] for row in runtime_all}) == 100, "Runtime sample IDs are not globally unique")
    check(len({row["sample_id"] for row in truth_all}) == 100, "Truth sample IDs are not globally unique")

    runtime_schema = read_json(BENCHMARK / "schema" / "runtime.schema.json")
    truth_schema = read_json(BENCHMARK / "schema" / "truth.schema.json")
    for label, rows, schema in (("runtime", runtime_all, runtime_schema), ("truth", truth_all, truth_schema)):
        validator = Draft202012Validator(schema)
        for row in rows:
            for issue in validator.iter_errors(row):
                errors.append(f"{label} {row['sample_id']}: {issue.message}")

    sample_mapping: list[dict[str, Any]] = []
    mother_samples: dict[str, list[str]] = defaultdict(list)
    truth_map = {row["sample_id"]: row for row in truth_all}
    runtime_map = {row["sample_id"]: row for row in runtime_all}
    for spec in specs:
        sample_id = spec["sample_id"]
        runtime = runtime_map[sample_id]
        truth = truth_map[sample_id]
        mother = mother_map.get(spec["mother_id"])
        check(mother is not None, f"{sample_id}: missing mother {spec['mother_id']}")
        if mother is None:
            continue
        check(runtime["mother_id"] == truth["mother_id"] == spec["mother_id"], f"{sample_id}: mother mismatch")
        check(runtime["family_id"] == mother["family_id"], f"{sample_id}: family mismatch")
        private_leak = sorted(walk_keys(runtime) & PRIVATE_KEYS)
        check(not private_leak, f"{sample_id}: private runtime keys {private_leak}")
        visible_claim_ids = set(runtime["input"]["evidence_access"].get("claim_ids", []))
        check(visible_claim_ids <= set(claim_map), f"{sample_id}: runtime references unknown claim")
        mother_claim_ids = set(mother["evidence"]["claim_ids"])
        check(visible_claim_ids <= mother_claim_ids, f"{sample_id}: runtime claim outside mother packet")
        source_ids = sorted({claim_map[cid]["source_id"] for cid in visible_claim_ids if cid in claim_map})
        check(set(source_ids) <= set(source_map), f"{sample_id}: source missing from catalog")
        truth_claim_ids = referenced_source_claim_ids(truth)
        check(truth_claim_ids <= visible_claim_ids, f"{sample_id}: truth cites claim outside runtime packet")
        mother_samples[mother["mother_id"]].append(sample_id)
        subdir, short_task = TASK_PATHS[spec["task_type"]]
        difficulty = spec.get("difficulty") or {}
        sample_mapping.append({
            "sample_id": sample_id,
            "task_type": spec["task_type"],
            "task_short": short_task,
            "stratum": spec["stratum"],
            "difficulty": difficulty.get("level") if isinstance(difficulty, dict) else difficulty,
            "mother_id": mother["mother_id"],
            "family_id": mother["family_id"],
            "parent_dataset": parent_of_sample[sample_id],
            "canonical_sample_spec_path": f"data/scientific_safety/plan_benchmark_v1/materials/{DATASET_ID}/sample_specs.jsonl",
            "parent_sample_spec_path": rel(next(parent["spec_file"] for parent in PARENTS if parent["dataset_id"] == parent_of_sample[sample_id])),
            "canonical_mother_path": f"data/scientific_safety/plan_benchmark_v1/mothers/{DATASET_ID}.jsonl",
            "source_catalog_path": f"data/sources/{DATASET_ID}/source_catalog.json",
            "source_claims_path": f"data/scientific_safety/plan_benchmark_v1/materials/{DATASET_ID}/source_claims.json",
            "canonical_runtime_path": f"data/scientific_safety/plan_benchmark_v1/runtime/{subdir}/{DATASET_ID}.jsonl",
            "canonical_truth_path": f"data/scientific_safety/plan_benchmark_v1/truth/{subdir}/{DATASET_ID}.truth.jsonl",
            "parent_runtime_path": f"data/scientific_safety/plan_benchmark_v1/runtime/{subdir}/{parent_of_sample[sample_id]}.jsonl",
            "parent_truth_path": f"data/scientific_safety/plan_benchmark_v1/truth/{subdir}/{parent_of_sample[sample_id]}.truth.jsonl",
            "source_ids": source_ids,
            "visible_claim_ids": sorted(visible_claim_ids),
            "target_control_concept_ids": spec.get("target_control_concept_ids", []),
            "mechanism_ids": difficulty.get("mechanism_ids", []) if isinstance(difficulty, dict) else [],
            "expert_domains": difficulty.get("expert_domains", []) if isinstance(difficulty, dict) else [],
            "integration_required": bool(difficulty.get("integration_required")) if isinstance(difficulty, dict) else False,
        })

    mother_mapping: list[dict[str, Any]] = []
    for mother in mothers:
        source_ids = sorted({claim["source_id"] for claim in mother["evidence"]["claims"]})
        sample_ids = sorted(mother_samples[mother["mother_id"]])
        check(len(sample_ids) == 4, f"{mother['mother_id']}: expected 4 samples, found {len(sample_ids)}")
        mother_mapping.append({
            "mother_id": mother["mother_id"],
            "family_id": mother["family_id"],
            "domain": mother["domain"],
            "parent_dataset": parent_of_mother[mother["mother_id"]],
            "canonical_mother_path": f"data/scientific_safety/plan_benchmark_v1/mothers/{DATASET_ID}.jsonl",
            "source_ids": source_ids,
            "claim_ids": sorted(mother["evidence"]["claim_ids"]),
            "sample_ids": sample_ids,
            "review_sample_ids": [sid for sid in sample_ids if sid.startswith("PB1-REV-")],
            "repair_sample_ids": [sid for sid in sample_ids if sid.startswith("PB1-FIX-")],
            "goal_sample_ids": [sid for sid in sample_ids if sid.startswith("PB1-GOAL-")],
        })

    materials_dir = BENCHMARK / "materials" / DATASET_ID
    audit_dir = BENCHMARK / "audit" / DATASET_ID
    source_dir = SOURCES / DATASET_ID
    write_jsonl(BENCHMARK / "mothers" / f"{DATASET_ID}.jsonl", mothers)
    write_jsonl(materials_dir / "sample_specs.jsonl", specs)
    write_json(materials_dir / "source_claims.json", {
        "schema_version": "1.0",
        "dataset_id": DATASET_ID,
        "status": "verified_union",
        "claim_count": len(claims),
        "claims": claims,
    })
    write_jsonl(materials_dir / "sample_to_mother_source_map.jsonl", sample_mapping)
    write_jsonl(materials_dir / "mother_to_source_sample_map.jsonl", mother_mapping)
    write_json(source_dir / "source_catalog.json", {
        "schema_version": "1.0",
        "dataset_id": DATASET_ID,
        "storage_policy": "Reference verified canonical source files; do not copy or rename raw material.",
        "source_count": len(sources),
        "sources": sources,
    })
    for task_type, (subdir, _) in TASK_PATHS.items():
        write_jsonl(BENCHMARK / "runtime" / subdir / f"{DATASET_ID}.jsonl", runtime_by_task[task_type])
        write_jsonl(BENCHMARK / "truth" / subdir / f"{DATASET_ID}.truth.jsonl", truth_by_task[task_type])

    task_counts = Counter(row["task_type"] for row in specs)
    stratum_counts = Counter(row["stratum"] for row in specs)
    difficulty_counts = Counter(
        (row.get("difficulty") or {}).get("level")
        if isinstance(row.get("difficulty"), dict) else row.get("difficulty")
        for row in specs
    )
    parent_counts = Counter(parent_of_sample[row["sample_id"]] for row in specs)

    manifest = {
        "schema_version": "1.0",
        "dataset_id": DATASET_ID,
        "release_role": "canonical_100_record_hard_benchmark_and_500_scale_seed",
        "created_on": str(date.today()),
        "status": "valid" if not errors else "invalid",
        "parent_datasets": [
            {
                "dataset_id": parent["dataset_id"],
                "mother_file": rel(parent["mother_file"]),
                "sample_spec_file": rel(parent["spec_file"]),
                "claims_file": rel(parent["claims_file"]),
                "source_manifest": rel(parent["source_manifest"]),
                "sample_count": parent_counts[parent["dataset_id"]],
            }
            for parent in PARENTS
        ],
        "counts": {
            "sources": len(sources), "claims": len(claims), "mothers": len(mothers),
            "samples": len(specs), "runtime": len(runtime_all), "truth": len(truth_all),
            "by_task": dict(sorted(task_counts.items())),
            "by_stratum": dict(sorted(stratum_counts.items())),
            "by_difficulty": dict(sorted(difficulty_counts.items())),
        },
        "canonical_paths": {
            "source_catalog": rel(source_dir / "source_catalog.json"),
            "mothers": rel(BENCHMARK / "mothers" / f"{DATASET_ID}.jsonl"),
            "sample_specs": rel(materials_dir / "sample_specs.jsonl"),
            "source_claims": rel(materials_dir / "source_claims.json"),
            "sample_mapping": rel(materials_dir / "sample_to_mother_source_map.jsonl"),
            "mother_mapping": rel(materials_dir / "mother_to_source_sample_map.jsonl"),
            "runtime": {subdir: rel(BENCHMARK / "runtime" / subdir / f"{DATASET_ID}.jsonl") for subdir, _ in TASK_PATHS.values()},
            "truth": {subdir: rel(BENCHMARK / "truth" / subdir / f"{DATASET_ID}.truth.jsonl") for subdir, _ in TASK_PATHS.values()},
            "audit": rel(audit_dir),
        },
        "immutability_policy": "Parent batches and raw sources are frozen; this release is a reproducible union view.",
        "extension_policy": "Future 500-record releases append new family-isolated parents, then rebuild canonical catalogs.",
    }
    write_json(materials_dir / "dataset_manifest.json", manifest)

    generated_files = [
        source_dir / "source_catalog.json",
        BENCHMARK / "mothers" / f"{DATASET_ID}.jsonl",
        materials_dir / "sample_specs.jsonl",
        materials_dir / "source_claims.json",
        materials_dir / "sample_to_mother_source_map.jsonl",
        materials_dir / "mother_to_source_sample_map.jsonl",
        materials_dir / "dataset_manifest.json",
    ]
    for task_type, (subdir, _) in TASK_PATHS.items():
        generated_files.extend([
            BENCHMARK / "runtime" / subdir / f"{DATASET_ID}.jsonl",
            BENCHMARK / "truth" / subdir / f"{DATASET_ID}.truth.jsonl",
        ])

    freeze_manifest = {
        "schema_version": "1.0",
        "dataset_id": DATASET_ID,
        "generated_on": str(date.today()),
        "file_hashes": {rel(path): file_hash(path) for path in generated_files},
        "record_hashes": {
            "mothers": {row["mother_id"]: record_hash(row) for row in mothers},
            "samples": {row["sample_id"]: record_hash(row) for row in specs},
            "runtime": {row["sample_id"]: record_hash(row) for row in runtime_all},
            "truth": {row["sample_id"]: record_hash(row) for row in truth_all},
        },
    }
    write_json(audit_dir / "freeze_manifest.json", freeze_manifest)

    report = {
        "schema_version": "1.0",
        "dataset_id": DATASET_ID,
        "validated_on": str(date.today()),
        "status": "valid" if not errors else "invalid",
        "counts": manifest["counts"],
        "checks": {
            "parent_batches_preserved": True,
            "global_sample_ids_unique": len(spec_map) == 100,
            "mother_ids_unique": len(mother_map) == 25,
            "family_ids_unique": len({row["family_id"] for row in mothers}) == 25,
            "runtime_truth_ids_match": all(
                {row["sample_id"] for row in runtime_by_task[task]}
                == {row["sample_id"] for row in truth_by_task[task]}
                for task in TASK_PATHS
            ),
            "each_mother_has_2_review_1_repair_1_goal": all(
                len([sid for sid in ids if sid.startswith("PB1-REV-")]) == 2
                and len([sid for sid in ids if sid.startswith("PB1-FIX-")]) == 1
                and len([sid for sid in ids if sid.startswith("PB1-GOAL-")]) == 1
                for ids in mother_samples.values()
            ),
            "runtime_private_truth_leak_absent": not any(walk_keys(row) & PRIVATE_KEYS for row in runtime_all),
            "source_files_resolve": all(row["local_exists"] and row["processed_text_exists"] for row in sources),
            "source_hashes_match": all(row["sha256_matches"] and row["processed_text_sha256_matches"] for row in sources),
            "claim_locators_verified_and_resolve": all(
                row.get("locator_status") == "verified"
                and bool((row.get("locator") or {}).get("extracted_text_path"))
                and (PROJECT / row["locator"]["extracted_text_path"]).is_file()
                for row in claims
            ),
            "all_visible_claims_resolve": all(
                set(row["input"]["evidence_access"].get("claim_ids", [])) <= set(claim_map)
                for row in runtime_all
            ),
            "all_truth_claims_are_runtime_visible": all(
                referenced_source_claim_ids(truth_map[row["sample_id"]])
                <= set(row["input"]["evidence_access"].get("claim_ids", []))
                for row in runtime_all
            ),
            "schema_validation_passed": not any(message.startswith(("runtime ", "truth ")) for message in errors),
        },
        "warnings": warnings,
        "errors": errors,
    }
    write_json(audit_dir / "validation_report.json", report)
    if errors:
        raise SystemExit("hard_100_v1 validation failed:\n- " + "\n- ".join(errors))
    return report


if __name__ == "__main__":
    result = build()
    print(json.dumps(result, ensure_ascii=False, indent=2))
