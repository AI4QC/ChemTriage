from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path


PROJECT = Path(__file__).resolve().parents[1]
BENCHMARK = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
SOURCE_ROOT = PROJECT / "data" / "sources" / "hard_500_v1"
MATERIAL_ROOT = BENCHMARK / "materials" / "hard_500_v1"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_jsonl(path: Path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def test_hard_500_material_acquisition_is_green_without_claiming_truth_ready() -> None:
    report = load_json(BENCHMARK / "audit" / "hard_500_v1" / "material_validation_report.json")
    assert report["acquisition_valid"] is True
    assert report["acquisition_ready"] is True
    assert report["valid"] is False
    assert report["truth_ready"] is False
    assert report["status"] == "material_capacity_candidate"
    assert report["truth_status"] == "not_truth_ready"
    assert report["errors"] == []
    assert report["checks"]["mother_bundle_count"] == 100
    assert report["checks"]["planned_sample_count"] == 500
    assert report["checks"]["planned_task_allocation"] == {
        "review": 250,
        "repair": 150,
        "goal": 100,
    }
    assert report["checks"]["supplemental_downloads"] == 33
    assert report["checks"]["supplemental_processed_texts"] == 33
    assert report["checks"]["supplemental_content_identity_verified"] == 33
    assert report["checks"]["truth_ready_mother_count"] == 25
    assert report["checks"]["not_truth_ready_mother_count"] == 75


def test_source_inventory_has_unique_ids_valid_files_and_hashes() -> None:
    catalog = load_json(SOURCE_ROOT / "source_catalog.json")
    sources = catalog["sources"]
    assert len(sources) == catalog["source_record_count"] == 156
    assert len({row["source_id"] for row in sources}) == len(sources)
    assert len({row["content_group_sha256"] for row in sources}) == catalog["unique_content_count"] == 153
    for source in sources:
        path = PROJECT / source["local_path"]
        assert path.is_file(), source["source_id"]
        assert sha256(path) == source["actual_sha256"] == source["sha256"]
        if source["origin"] == "hard_500_v1_expansion":
            assert source["processed_text_exists"] is True
            assert source["content_identity_verified"] is True
            assert source["checksum_verified"] is True
            assert source["expected_sha256"] == source["actual_sha256"]
            assert source["truth_readiness"] == "claim_locator_authoring_required"


def test_mother_capacity_is_unique_and_exactly_allocates_500() -> None:
    mothers = load_jsonl(MATERIAL_ROOT / "mother_source_capacity.jsonl")
    assert len(mothers) == 100
    assert len({row["mother_id"] for row in mothers}) == 100
    assert len({row["family_id"] for row in mothers}) == 100
    assert Counter(row["bundle_class"] for row in mothers) == {
        "frozen_hard_100_seed": 25,
        "retained_capacity_50_candidate": 40,
        "hard_500_expansion_candidate": 35,
    }
    allocation = Counter()
    for mother in mothers:
        allocation.update(mother["planned_task_mix"])
        assert mother["planned_sample_count"] == sum(mother["planned_task_mix"].values())
        if mother["bundle_class"] == "frozen_hard_100_seed":
            assert mother["readiness"] == "frozen_truth_ready"
            assert mother["claim_ids"]
            assert mother["authoring_gates_remaining"] == []
        else:
            assert mother["readiness"] != "frozen_truth_ready"
            assert mother["authoring_gates_remaining"]
    assert allocation == {"review": 250, "repair": 150, "goal": 100}


def test_source_to_mother_map_is_exact_inverse() -> None:
    mothers = load_jsonl(MATERIAL_ROOT / "mother_source_capacity.jsonl")
    inverse = load_jsonl(MATERIAL_ROOT / "source_to_mother_capacity.jsonl")
    expected: dict[str, set[str]] = defaultdict(set)
    for mother in mothers:
        for source_id in mother["source_ids"]:
            expected[source_id].add(mother["mother_id"])
    actual = {
        row["source_id"]: {mother["mother_id"] for mother in row["mothers"]}
        for row in inverse
    }
    assert actual == expected
    assert all(row["mother_count"] == len(row["mothers"]) for row in inverse)


def test_new_sources_do_not_leak_into_verified_claim_inventory() -> None:
    claims = load_json(MATERIAL_ROOT / "verified_claim_inventory.json")["claims"]
    assert len(claims) == 267
    assert not any(claim["source_id"].startswith("PB1-SRC-H500-") for claim in claims)
    queue = load_json(MATERIAL_ROOT / "claim_authoring_queue.json")
    assert queue["source_count"] == 33
    assert all(row["status"] == "pending_atomic_claim_and_locator_review" for row in queue["sources"])


def test_duplicate_capacity_slots_are_explicitly_replaced() -> None:
    excluded = load_json(MATERIAL_ROOT / "excluded_duplicate_mother_slots.json")
    assert len(excluded["slots"]) == 10
    mother_ids = {row["mother_id"] for row in load_jsonl(MATERIAL_ROOT / "mother_source_capacity.jsonl")}
    assert mother_ids == {f"PB1-M-{index:03d}" for index in range(1, 101)}


def test_known_evidence_and_family_risks_remain_explicitly_blocked() -> None:
    mothers = {
        row["mother_id"]: row
        for row in load_jsonl(MATERIAL_ROOT / "mother_source_capacity.jsonl")
    }
    assert "retained_claim_bundle_contains_method_irrelevant_equipment_claims" in (
        mothers["PB1-M-001"]["readiness_audit"]["source_role_blocks"]
    )
    assert "epa_method_1010b_is_a_standard_reference_wrapper_not_a_complete_operating_procedure" in (
        mothers["PB1-M-083"]["readiness_audit"]["source_role_blocks"]
    )
    semantic = load_json(MATERIAL_ROOT / "semantic_family_audit.json")
    assert semantic["audit_count"] == 11
    assert all(row["status"].startswith("review_required") for row in semantic["audits"])
