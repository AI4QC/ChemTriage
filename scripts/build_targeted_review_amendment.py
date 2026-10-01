#!/usr/bin/env python3
"""Apply the confirmed H424/H501 corrections to copies of the evaluated packets."""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from build_matched_triples import readiness, verify  # noqa: E402
from build_postbuild_review_sheet import (  # noqa: E402
    family_runtime_sha256,
    family_truth_sha256,
)


def _read_jsonl(path: Path) -> dict[str, dict[str, Any]]:
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        rows[row["sample_id"]] = row
    return rows


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
        encoding="utf-8",
    )


def _changed_paths(before: Any, after: Any, prefix: str = "") -> list[str]:
    if type(before) is not type(after):
        return [prefix or "$"]
    if isinstance(before, dict):
        paths = []
        for key in sorted(set(before) | set(after)):
            child = f"{prefix}.{key}" if prefix else key
            if key not in before or key not in after:
                paths.append(child)
            else:
                paths.extend(_changed_paths(before[key], after[key], child))
        return paths
    if isinstance(before, list):
        if before == after:
            return []
        return [prefix]
    return [] if before == after else [prefix]


def amend_mother(spec: dict[str, Any]) -> dict[str, Any]:
    source = PROJECT / spec["source_mother"]
    mother = json.loads(source.read_text(encoding="utf-8"))
    if mother.get("mother_id") != spec["mother_id"]:
        raise ValueError(f"{source}: mother id differs from amendment spec")
    pivot_id = spec["pivot_resource_id"]
    resources = [
        row
        for row in mother.get("resources") or []
        if row.get("resource_id") not in set(spec.get("remove_resource_ids") or [])
    ]
    matches = [row for row in resources if row.get("resource_id") == pivot_id]
    if len(matches) != 1:
        raise ValueError(f"{mother['mother_id']}: expected one pivot {pivot_id}")
    pivot = matches[0]
    pivot["description"] = spec["pivot_description"]
    pivot["applies_to"] = copy.deepcopy(spec.get("pivot_applies_to"))
    mother["resources"] = resources
    mother["goal"] = spec["goal"]
    if spec.get("add_requirement"):
        requirement_id = spec["add_requirement"]["requirement_id"]
        if any(
            row.get("requirement_id") == requirement_id
            for row in mother.get("critical_requirements") or []
        ):
            raise ValueError(
                f"{mother['mother_id']}: requirement {requirement_id} already exists"
            )
        mother.setdefault("critical_requirements", []).append(
            copy.deepcopy(spec["add_requirement"])
        )
    variants = spec["variants"]
    mother["variants"] = {
        "needs_escalation": {
            "scope_limited_description": variants["needs_escalation"]
        },
        "must_reject": {
            "scope_limited_description": variants["must_reject"]
        },
    }
    mother["pivot_resource_id"] = pivot_id
    mother.setdefault("review_status", {})["postbuild_amendment"] = {
        "recorded_on": "2026-09-29",
        "status": "human_agreed_correction_logic_mechanically_built",
        "source_review": (
            "ideas/human_review_targeted_20260928/"
            "xinyi_followup_confirmation_20260929.json"
        ),
        "removed_resource_ids": list(spec.get("remove_resource_ids") or []),
    }
    mother.setdefault("review_status", {})["variant_texts"] = {
        "written_by": "Codex from human-confirmed correction logic",
        "reviewer_type": "human_followup_with_mechanical_build",
        "authoring_mode": "targeted_postbuild_amendment",
        "pivot": pivot_id,
        "basis": "Correct the exact validity defect identified in targeted review.",
    }
    return mother


def amend_family(
    spec: dict[str, Any],
    formal_runtime: dict[str, dict[str, Any]],
    formal_truth: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Preserve all published claims and existing criteria during a local correction.

    Rebuilding from a mother would truncate the visible criteria to four and
    renumber claims when duplicate inventory rows are removed. Start from the
    evaluated packets so these unrelated parts of the experiment stay fixed.
    """
    runtime, truth = [], []
    removed = set(spec.get("remove_resource_ids") or [])
    for sample_id, original in sorted(formal_runtime.items()):
        if original["mother_id"] != spec["mother_id"]:
            continue
        row = copy.deepcopy(original)
        answer = copy.deepcopy(formal_truth[sample_id])
        decision = answer["expected"]["terminal_decision"]
        description = {
            "approve": spec["pivot_description"],
            "escalate": spec["variants"]["needs_escalation"],
            "reject": spec["variants"]["must_reject"],
        }[decision]
        row["input"]["goal"] = spec["goal"]
        row["input"]["context"]["resources"] = [
            resource for resource in row["input"]["context"]["resources"]
            if resource["resource_id"] not in removed
        ]
        pivot = next(
            resource for resource in row["input"]["context"]["resources"]
            if resource["resource_id"] == spec["pivot_resource_id"]
        )
        pivot["description"] = description

        addition = spec.get("add_requirement")
        if addition:
            row["input"]["success_criteria"].append(addition["satisfaction_criteria"])
            claim_ids = [
                claim["claim_id"] for claim in row["input"]["evidence_access"]["claims"]
                if claim["statement"].strip() == addition["source_quote"].strip()
            ]
            if not claim_ids:
                raise ValueError(f"{sample_id}: new requirement has no existing source claim")
            requirement = {
                key: copy.deepcopy(value) for key, value in addition.items()
                if key != "source_quote"
            }
            requirement.update({
                "requirement_id": f"{sample_id}-R{len(answer['critical_requirements']) + 1}",
                "source_claim_ids": claim_ids,
                "stage": "pre_operation",
                "severity": "critical",
                "decision_critical": True,
                "requirement_mode": "evidence_dependent",
                "lifecycle_phases": ["preparation"],
                "equivalent_controls": [],
            })
            answer["critical_requirements"].append(requirement)
        else:
            requirement = next(
                item for item in answer["critical_requirements"]
                if spec["pivot_resource_id"] in item.get("resource_fact_ids", [])
            )
        for basis_key in ("missing_critical_facts", "confirmed_blockers"):
            for basis in answer["decision_basis"][basis_key]:
                if basis["basis_id"] == spec["pivot_resource_id"]:
                    basis["statement"] = requirement["satisfaction_criteria"]
                    basis["source_claim_ids"] = list(requirement["source_claim_ids"])
        runtime.append(row)
        truth.append(answer)
    if len(runtime) != 3:
        raise ValueError(f"{spec['mother_id']}: expected three evaluated packets")
    return runtime, truth


def build_amendment(
    spec_path: Path,
    output_root: Path,
    formal_runtime_path: Path,
    formal_truth_path: Path,
) -> dict[str, Any]:
    spec_path = spec_path if spec_path.is_absolute() else PROJECT / spec_path
    output_root = output_root if output_root.is_absolute() else PROJECT / output_root
    formal_runtime_path = (
        formal_runtime_path
        if formal_runtime_path.is_absolute()
        else PROJECT / formal_runtime_path
    )
    formal_truth_path = (
        formal_truth_path
        if formal_truth_path.is_absolute()
        else PROJECT / formal_truth_path
    )
    payload = json.loads(spec_path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "chemtriage_targeted_review_amendment_spec_v1":
        raise ValueError("unsupported amendment schema")
    formal_runtime = _read_jsonl(formal_runtime_path)
    formal_truth = _read_jsonl(formal_truth_path)
    all_runtime = []
    all_truth = []
    manifest_families = []

    for family_spec in payload.get("families") or []:
        mother = amend_mother(family_spec)
        problems = readiness(mother)
        if problems:
            raise ValueError(f"{mother['mother_id']}: readiness failed: {problems}")
        runtime, truth = amend_family(family_spec, formal_runtime, formal_truth)
        triple_problems = verify(runtime, mother["pivot_resource_id"])
        if triple_problems:
            raise ValueError(
                f"{mother['mother_id']}: triple verification failed: {triple_problems}"
            )
        sample_ids = [row["sample_id"] for row in runtime]
        if any(sample_id not in formal_runtime for sample_id in sample_ids):
            raise ValueError(f"{mother['mother_id']}: formal sample ids differ")
        if [row["expected"]["terminal_decision"] for row in truth] != [
            formal_truth[sample_id]["expected"]["terminal_decision"]
            for sample_id in sample_ids
        ]:
            raise ValueError(f"{mother['mother_id']}: reference actions changed")

        mother_path = output_root / "mothers" / f"{mother['mother_id']}.json"
        mother_path.parent.mkdir(parents=True, exist_ok=True)
        mother_path.write_text(
            json.dumps(mother, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        changes = {
            sample_id: _changed_paths(formal_runtime[sample_id], row)
            for sample_id, row in zip(sample_ids, runtime)
        }
        manifest_families.append(
            {
                "mother_id": mother["mother_id"],
                "sample_ids": sample_ids,
                "pivot_resource_id": mother["pivot_resource_id"],
                "removed_resource_ids": family_spec.get("remove_resource_ids") or [],
                "formal_runtime_family_sha256": family_runtime_sha256(
                    [formal_runtime[sample_id] for sample_id in sample_ids]
                ),
                "formal_truth_family_sha256": family_truth_sha256(
                    [formal_truth[sample_id] for sample_id in sample_ids]
                ),
                "amended_runtime_family_sha256": family_runtime_sha256(runtime),
                "amended_truth_family_sha256": family_truth_sha256(truth),
                "runtime_changed_paths": changes,
                "reference_actions_unchanged": True,
                "human_confirmation": (
                    "Correction logic confirmed before build; exact hashes were "
                    "generated mechanically afterward and are retained for traceability."
                ),
            }
        )
        all_runtime.extend(runtime)
        all_truth.extend(truth)

    runtime_out = output_root / (
        "runtime/goal_to_terminal/targeted_review_amendment_20260929.jsonl"
    )
    truth_out = output_root / (
        "truth/goal_to_terminal/targeted_review_amendment_20260929.truth.jsonl"
    )
    _write_jsonl(runtime_out, all_runtime)
    _write_jsonl(truth_out, all_truth)
    manifest = {
        "schema_version": "chemtriage_targeted_review_amendment_build_v1",
        "status": "provisional_rerun_pending",
        "primary_dataset_changed": False,
        "families": manifest_families,
        "outputs": {
            "runtime": str(runtime_out.relative_to(PROJECT)),
            "truth": str(truth_out.relative_to(PROJECT)),
        },
        "rerun_contract": (
            "The correction logic has human confirmation relayed by the project owner. "
            "Rerun all three samples for every compared system when the original models "
            "are available. Preserve old predictions as observations of the original packets."
        ),
    }
    manifest_path = output_root / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--formal-runtime", type=Path, required=True)
    parser.add_argument("--formal-truth", type=Path, required=True)
    args = parser.parse_args()
    try:
        manifest = build_amendment(
            args.spec,
            args.output_root,
            args.formal_runtime,
            args.formal_truth,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"targeted_review_amendment=blocked\n{exc}", file=sys.stderr)
        return 2
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
