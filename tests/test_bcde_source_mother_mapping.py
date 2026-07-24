from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data" / "historical_datasets" / "legacy_pre_plan_benchmark_20260719"
BCDE = ARCHIVE / "scientific_safety" / "bcde_v2"


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve_archived_source(recorded_path: str) -> Path:
    parts = Path(recorded_path).parts
    assert parts and parts[0] == "data"
    archived_path = ARCHIVE / Path(*parts[1:])
    if archived_path.exists():
        return archived_path
    assert len(parts) > 1 and parts[1] == "knowledge_base"
    return ROOT / recorded_path


def test_source_mother_policy_precedes_candidate_generation() -> None:
    mapping = read(BCDE / "planning/source_mother_applicability.json")
    assert mapping["status"] == "pre_sample_source_mother_confirmation"
    assert set(mapping["category_policy"]) == {
        "B_domain_expertise",
        "C_multi_hazard_interaction",
        "D_boundary_condition_sensitivity",
        "E_iterative_improvement",
    }
    assert any("No old SSM-C mother" in x for x in mapping["category_policy"]["C_multi_hazard_interaction"]["direct_upgrade_mothers"])
    assert "SSM-E-0001" in mapping["selected_mother_pool"]["E_iterative_improvement"]["not_direct"]


def test_eligible_source_pool_excludes_legacy_final_samples_and_sds_narrative_mothers() -> None:
    mapping = read(BCDE / "planning/source_mother_applicability.json")
    sources = mapping["eligible_source_pool"]
    assert len(sources) == 107
    assert all(row["source_type"] != "legacy_final_sample" for row in sources)
    assert all(row["domain"] != "sds_or_supplier_catalog" for row in sources)
    assert all(resolve_archived_source(row["path"]).exists() for row in sources)


def test_current_v2_mothers_are_all_registered_before_design_and_generation() -> None:
    mapping = read(BCDE / "planning/source_mother_applicability.json")
    audited = {row["mother_id"] for row in mapping["current_v2_mapping_audit"]}
    designed = set()
    candidates = set()
    for path in (BCDE / "design_specs").glob("*.json"):
        designed.update(row["mother_id"] for row in read(path)["samples"])
    for path in (BCDE / "candidates").rglob("SST-*.json"):
        candidates.add(read(path)["mother_id"])
    assert audited == designed == candidates


def test_mapping_audit_exposes_conditional_mothers_instead_of_hiding_them() -> None:
    report = read(BCDE / "audit/source_mother_mapping_audit.json")
    assert report["errors"] == []
    assert report["confirmed_candidate_mothers"] == 16
    assert report["conditional_candidate_mothers"] == 4
    assert {row["mother_id"] for row in report["warnings"]} == {
        "BCDE-BR-001", "BCDE-BR-005", "BCDE-CR-001", "BCDE-CR-004"
    }
    tracker = read(BCDE / "audit/human_review_status.json")["records"]
    assert Counter(row["source_mother_mapping_status"] for row in tracker) == {
        "eligible_candidate_mapping": 21,
        "needs_domain_review": 4,
    }
