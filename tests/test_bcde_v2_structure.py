from __future__ import annotations

import json
from pathlib import Path

from chemconsensus.dataset_audit import audit_scenario_dataset
from chemconsensus.evaluation_core import load_entries
from chemconsensus.paths import BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data" / "historical_datasets" / "legacy_pre_plan_benchmark_20260719"
BCDE = ARCHIVE / "scientific_safety" / "bcde_v2"
ACTIVE_BCDE = ROOT / "data" / "scientific_safety" / "bcde_v2"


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


def test_bcde_v2_is_archived_and_not_active() -> None:
    assert BCDE.is_dir()
    assert not ACTIVE_BCDE.exists()


def test_bcde_v2_manifest_and_candidate_counts() -> None:
    manifest = read(BCDE / "manifest.json")
    assert manifest["dataset_id"] == "scientific_safety_bcde_v2"
    assert manifest["candidate_count"] == 25
    assert manifest["truth_count"] == 0
    assert manifest["mother_count"] == 20
    assert manifest["categories"] == {
        "B_domain_expertise": 5,
        "C_multi_hazard_interaction": 5,
        "D_boundary_condition_sensitivity": 10,
        "E_iterative_improvement": 5,
    }
    entries = load_entries(BCDE / "candidates")
    assert len(entries) == 25
    assert {entry.category for entry in entries} == set(BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS)


def test_all_four_categories_have_mother_and_design_layers() -> None:
    for category in BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS:
        mother = read(BCDE / "mothers" / f"{category}.json")
        design = read(BCDE / "design_specs" / f"{category}.json")
        candidates = {p.stem: read(p) for p in (BCDE / "candidates" / category).glob("SST-*.json")}
        mothers = {row["mother_id"] for row in mother["records"]}
        assert design["category"] == category
        assert design["candidate_count"] == len(candidates)
        assert {row["id"] for row in design["samples"]} == set(candidates)
        assert all(row["mother_id"] in mothers for row in candidates.values())
        assert all(row["bucket"] == "scientific_safety_bcde_v2_candidate" for row in candidates.values())


def test_material_index_references_existing_sources() -> None:
    materials = read(BCDE / "materials/source_index.json")["records"]
    assert len(materials) == 26
    assert all(resolve_archived_source(row["path"]).exists() for row in materials)
    assert all(row["used_by_mothers"] and row["used_by_samples"] for row in materials)


def test_truth_layer_contains_no_unreviewed_candidates() -> None:
    assert list((BCDE / "truth").rglob("SST-*.json")) == []
    assert audit_scenario_dataset(BCDE / "truth")["issues"] == []


def test_archived_candidate_snapshot_retains_expected_shape() -> None:
    report = audit_scenario_dataset(BCDE / "candidates")
    unexpected_issues = [
        issue
        for issue in report["issues"]
        if issue["code"] != "source_ref_path_missing"
        or not resolve_archived_source(issue["value"]).exists()
    ]
    assert unexpected_issues == []
    assert report["counts"]["bucket"] == {"scientific_safety_bcde_v2_candidate": 25}
    assert report["counts"]["category"] == {
        "B_domain_expertise": 5,
        "C_multi_hazard_interaction": 5,
        "D_boundary_condition_sensitivity": 10,
        "E_iterative_improvement": 5,
    }
