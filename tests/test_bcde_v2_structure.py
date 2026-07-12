from __future__ import annotations

import json
from pathlib import Path

from chemconsensus.dataset_audit import audit_scenario_dataset
from chemconsensus.evaluation_core import DEFAULT_DATA_DIR, load_entries
from chemconsensus.paths import (
    BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS,
    LEGACY_SCIENTIFIC_SAFETY_CATEGORY_DIRS,
    SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR,
    SCIENTIFIC_SAFETY_BCDE_V2_TRUTH_DIR,
    dataset_categories,
    dataset_path,
)

ROOT = Path(__file__).resolve().parents[1]
BCDE = ROOT / "data/scientific_safety/bcde_v2"


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def test_bcde_v2_is_the_default_versioned_candidate_dataset() -> None:
    assert DEFAULT_DATA_DIR == SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR
    assert dataset_path("scientific_safety_bcde_v2") == SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR
    assert dataset_path("scientific_safety_bcde_v2_truth").name == "truth"
    assert dataset_categories("scientific_safety_bcde_v2_candidates") == BCDE_SCIENTIFIC_SAFETY_CATEGORY_DIRS
    assert dataset_categories("scientific_safety_truth_500") == LEGACY_SCIENTIFIC_SAFETY_CATEGORY_DIRS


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
    assert all((ROOT / row["path"]).exists() for row in materials)
    assert all(row["used_by_mothers"] and row["used_by_samples"] for row in materials)


def test_truth_layer_contains_no_unreviewed_candidates() -> None:
    assert list((BCDE / "truth").rglob("SST-*.json")) == []
    assert audit_scenario_dataset(SCIENTIFIC_SAFETY_BCDE_V2_TRUTH_DIR)["issues"] == []


def test_general_dataset_audit_understands_bcde_v2_contract() -> None:
    report = audit_scenario_dataset(SCIENTIFIC_SAFETY_BCDE_V2_CANDIDATES_DIR)
    assert report["issues"] == []
    assert report["counts"]["bucket"] == {"scientific_safety_bcde_v2_candidate": 25}
    assert report["counts"]["category"] == {
        "B_domain_expertise": 5,
        "C_multi_hazard_interaction": 5,
        "D_boundary_condition_sensitivity": 10,
        "E_iterative_improvement": 5,
    }
