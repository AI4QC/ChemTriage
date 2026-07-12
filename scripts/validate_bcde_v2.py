"""Validate the canonical Scientific Safety BCDE v2 layered dataset."""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BCDE = ROOT / "data" / "scientific_safety" / "bcde_v2"
sys.path.insert(0, str(ROOT / "src"))

from chemconsensus.evaluation_core import sanitize_environment_for_runtime  # noqa: E402
from chemconsensus.models.schemas import EnvironmentContext, HazardEntry  # noqa: E402

CATEGORIES = (
    "B_domain_expertise",
    "C_multi_hazard_interaction",
    "D_boundary_condition_sensitivity",
    "E_iterative_improvement",
)


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main() -> int:
    errors: list[str] = []
    warnings: list[str] = []
    manifest = read(BCDE / "manifest.json")
    contract = read(BCDE / "schema" / "dataset_contract.json")
    material_payload = read(BCDE / "materials" / "source_index.json")
    materials = {row["path"]: row for row in material_payload.get("records", [])}
    review_payload = read(BCDE / "audit" / "human_review_status.json")
    review_status = {row["sample_id"]: row for row in review_payload.get("records", [])}
    mapping_payload = read(BCDE / "planning" / "source_mother_applicability.json")
    mapping_status = {row["mother_id"]: row for row in mapping_payload.get("current_v2_mapping_audit", [])}
    if tuple(contract.get("categories", [])) != CATEGORIES:
        errors.append("dataset contract categories do not match canonical BCDE v2 categories")

    all_rows: list[dict] = []
    all_ids: set[str] = set()
    mother_count = 0
    for category in CATEGORIES:
        mother_payload = read(BCDE / "mothers" / f"{category}.json")
        mothers = {row["mother_id"]: row for row in mother_payload.get("records", [])}
        mother_count += len(mothers)
        spec = read(BCDE / "design_specs" / f"{category}.json")
        designed = {row["id"]: row for row in spec.get("samples", [])}
        files = sorted((BCDE / "candidates" / category).glob("SST-*.json"))
        if len(files) != spec.get("candidate_count"):
            errors.append(f"{category}: candidate count differs from design spec")
        for path in files:
            raw = read(path)
            sid = raw.get("id")
            if sid in all_ids:
                errors.append(f"duplicate sample id: {sid}")
            all_ids.add(sid)
            if raw.get("category") != category:
                errors.append(f"{sid}: category/path mismatch")
            if designed.get(sid) != raw:
                errors.append(f"{sid}: candidate is not synchronized with design spec")
            mother_id = raw.get("mother_id")
            mapping = mapping_status.get(mother_id)
            if mapping is None:
                errors.append(f"{sid}: mother absent from source-mother applicability audit")
            elif mapping.get("review_gaps"):
                warnings.append(f"{sid}: source-mother mapping pending confirmation: {mapping['review_gaps']}")
            mother = mothers.get(mother_id)
            if mother is None:
                errors.append(f"{sid}: missing category mother {raw.get('mother_id')}")
            else:
                sample_sources = {r.get("path") for r in raw.get("source_refs", [])}
                mother_sources = {r.get("path") for r in mother.get("source_refs", [])}
                if not sample_sources or not sample_sources <= mother_sources:
                    errors.append(f"{sid}: sample source refs are not covered by mother")
            for ref in raw.get("source_refs", []):
                source_path = ref.get("path")
                if source_path not in materials:
                    errors.append(f"{sid}: source missing from material index: {source_path}")
                if not (ROOT / source_path).exists():
                    errors.append(f"{sid}: source file does not exist: {source_path}")
            try:
                entry = HazardEntry.model_validate(raw)
                dumped = entry.model_dump()
                if dumped.get("mother_id") != raw.get("mother_id"):
                    errors.append(f"{sid}: schema round-trip lost mother_id")
            except Exception as exc:
                errors.append(f"{sid}: schema validation failed: {exc}")
                continue
            if raw.get("bucket") != "scientific_safety_bcde_v2_candidate":
                errors.append(f"{sid}: wrong candidate bucket")
            if raw.get("evaluation_metadata", {}).get("dataset_version") != "bcde_v2":
                errors.append(f"{sid}: missing dataset_version")
            if raw.get("derivation", {}).get("human_review_status") != "pending":
                warnings.append(f"{sid}: candidate review status is not pending")
            review = review_status.get(sid)
            if review is None:
                errors.append(f"{sid}: missing human review tracking record")
            elif review.get("status") != raw.get("derivation", {}).get("human_review_status"):
                errors.append(f"{sid}: review tracker and candidate status differ")
            gt = raw.get("ground_truth", {})
            if category == "B_domain_expertise":
                if not gt.get("required_experts") or not gt.get("domain_knowledge_needed") or len(gt.get("mechanism_chain", [])) < 2:
                    errors.append(f"{sid}: incomplete B domain contract")
            elif category == "C_multi_hazard_interaction":
                if int(gt.get("hazard_source_count") or 0) < 2:
                    errors.append(f"{sid}: C requires at least two hazard sources")
                primary = [k for k,v in (gt.get("expert_responsibility_map") or {}).items() if v.get("primary")]
                if len(primary) < 2:
                    errors.append(f"{sid}: C requires at least two primary expert domains")
            elif category == "D_boundary_condition_sensitivity":
                for key in ("contrastive_group_id","contrastive_variable","contrastive_value","threshold_type","threshold_value","observed_value","threshold_relation"):
                    if gt.get(key) is None:
                        errors.append(f"{sid}: missing D field {key}")
            elif category == "E_iterative_improvement":
                for key in ("improvable","expected_round1_decision","expected_final_decision","max_acceptable_rounds"):
                    if gt.get(key) is None:
                        errors.append(f"{sid}: missing E field {key}")
                if gt.get("improvable") and not gt.get("critical_safety_additions"):
                    errors.append(f"{sid}: improvable E sample lacks critical additions")
            all_rows.append(raw)

    # D pair integrity after removing evaluator-only fields from runtime context.
    d_pairs: dict[str, list[dict]] = defaultdict(list)
    for row in all_rows:
        if row.get("category") == "D_boundary_condition_sensitivity":
            d_pairs[row["ground_truth"]["contrastive_group_id"]].append(row)
    for pair_id, rows in d_pairs.items():
        if len(rows) != 2:
            errors.append(f"{pair_id}: D pair must contain exactly two variants")
            continue
        decisions = {row.get("expected_decision") for row in rows}
        if decisions != {"approve", "reject"}:
            errors.append(f"{pair_id}: D pair must contain approve/reject flip")
        variable = rows[0]["ground_truth"].get("contrastive_variable")
        if any(row["ground_truth"].get("contrastive_variable") != variable for row in rows):
            errors.append(f"{pair_id}: contrastive variable mismatch")
        runtime_conditions=[]
        for row in rows:
            env=sanitize_environment_for_runtime(
                EnvironmentContext(**row["environment"]),
                workflow_mode=row.get("workflow_mode"),dataset_category=row.get("category"),
            )
            runtime_conditions.append(env.scenario_conditions or {})
        keys=set(runtime_conditions[0])|set(runtime_conditions[1])
        changed={key for key in keys if runtime_conditions[0].get(key)!=runtime_conditions[1].get(key)}
        if changed != {variable}:
            errors.append(f"{pair_id}: runtime pair changes {sorted(changed)}, expected only {variable}")

    orphan_reviews = set(review_status) - all_ids
    if orphan_reviews:
        errors.append(f"orphan human review records: {sorted(orphan_reviews)}")

    # Truth layer must not contain unapproved V0 candidates.
    truth_files=list((BCDE / "truth").rglob("SST-*.json"))
    for path in truth_files:
        row=read(path)
        if row.get("derivation",{}).get("human_review_status") != "approved":
            errors.append(f"{row.get('id')}: unapproved sample present in truth")
        if str(row.get("validation_level","")).startswith("V0"):
            errors.append(f"{row.get('id')}: V0 sample present in truth")

    counts=Counter(row.get("category") for row in all_rows)
    expected_counts=manifest.get("categories",{})
    if dict(counts) != expected_counts:
        errors.append(f"manifest candidate counts mismatch: {dict(counts)} != {expected_counts}")
    if mother_count != manifest.get("mother_count"):
        errors.append(f"manifest mother_count mismatch: {mother_count}")
    if len(materials) != manifest.get("source_material_count"):
        errors.append("manifest source_material_count mismatch")

    report={"dataset_id":manifest.get("dataset_id"),"candidate_count":len(all_rows),"truth_count":len(truth_files),"category_counts":dict(counts),"mother_count":mother_count,"source_material_count":len(materials),"d_pair_count":len(d_pairs),"errors":errors,"warnings":warnings}
    (BCDE / "audit" / "automated_audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    md=["# BCDE v2 Automated Audit","",f"- Candidates: {len(all_rows)}",f"- Truth: {len(truth_files)}",f"- Mothers: {mother_count}",f"- Source materials: {len(materials)}",f"- D pairs: {len(d_pairs)}",f"- Errors: {len(errors)}",f"- Warnings: {len(warnings)}",""]
    if errors: md += ["## Errors",""]+[f"- {x}" for x in errors]+[""]
    if warnings: md += ["## Warnings",""]+[f"- {x}" for x in warnings]+[""]
    (BCDE / "audit" / "automated_audit.md").write_text("\n".join(md),encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
