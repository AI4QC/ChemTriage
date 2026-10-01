"""Check the actual reviewed corrections preserve the rest of the experiment."""

import copy
import json
from pathlib import Path

from scripts.build_matched_triples import verify
from scripts.build_targeted_review_amendment import amend_family

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication"


def _inputs():
    spec = json.loads((ROOT / "ideas/human_review_targeted_20260928/amendment_spec_20260929.json").read_text())
    runtime = {
        row["sample_id"]: row for row in map(json.loads, (
            BASE / "runtime/goal_to_terminal/h3_publication_source_bound.jsonl"
        ).read_text().splitlines())
    }
    truth = {
        row["sample_id"]: row for row in map(json.loads, (
            BASE / "truth/goal_to_terminal/h3_publication_source_bound.truth.jsonl"
        ).read_text().splitlines())
    }
    return spec["families"], runtime, truth


def test_h424_keeps_existing_success_criteria_when_adding_water_requirement():
    specs, runtime, truth = _inputs()
    spec = next(item for item in specs if item["mother_id"] == "PB1-M-H424")
    revised, answers = amend_family(spec, runtime, truth)
    assert verify(revised, "R6") == []
    for row, answer in zip(revised, answers):
        original = runtime[row["sample_id"]]
        assert row["input"]["success_criteria"] == (
            original["input"]["success_criteria"] + [spec["add_requirement"]["satisfaction_criteria"]]
        )
        assert row["input"]["evidence_access"] == original["input"]["evidence_access"]
        assert answer["critical_requirements"][:-1] == truth[row["sample_id"]]["critical_requirements"]
        assert answer["critical_requirements"][-1]["source_claim_ids"] == ["PB1-CLM-H424-19"]
        assert answer["expected"] == truth[row["sample_id"]]["expected"]


def test_h501_removes_local_duplicates_without_removing_or_renumbering_source_claims():
    specs, runtime, truth = _inputs()
    spec = next(item for item in specs if item["mother_id"] == "PB1-M-H501")
    source_copy = copy.deepcopy(runtime)
    revised, answers = amend_family(spec, runtime, truth)
    assert runtime == source_copy
    assert verify(revised, "RES-005") == []
    for row, answer in zip(revised, answers):
        original = runtime[row["sample_id"]]
        before = {r["resource_id"]: r for r in original["input"]["context"]["resources"]}
        after = {r["resource_id"]: r for r in row["input"]["context"]["resources"]}
        assert before.keys() - after.keys() == {"R01", "R02", "R03", "R04", "R05"}
        assert all(value == before[key] for key, value in after.items() if key != "RES-005")
        assert row["input"]["success_criteria"] == original["input"]["success_criteria"]
        assert row["input"]["evidence_access"] == original["input"]["evidence_access"]
        assert answer["critical_requirements"] == truth[row["sample_id"]]["critical_requirements"]
        assert answer["expected"] == truth[row["sample_id"]]["expected"]
