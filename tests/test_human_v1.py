"""The human-sourced cohort is balanced, paired, and not yet a model result."""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from build_matched_triples import verify  # noqa: E402

PROJECT = SCRIPTS.parent
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
RUNTIME = ROOT / "runtime" / "goal_to_terminal" / "human_v1.jsonl"
TRUTH = ROOT / "truth" / "goal_to_terminal" / "human_v1.truth.jsonl"
ANSWERS = PROJECT / "data" / "human_candidates" / "answers_template.csv"


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def test_human_v1_has_eighteen_balanced_matched_triples() -> None:
    runtime = _jsonl(RUNTIME)
    truth = _jsonl(TRUTH)
    truth_by_id = {row["sample_id"]: row for row in truth}
    by_mother: dict[str, list[dict]] = defaultdict(list)
    with ANSWERS.open(encoding="utf-8-sig") as handle:
        pivot_by_mother = {
            row["mother_id"]: row["q2_pivot_resource_id"]
            for row in csv.DictReader(handle)
            if row["q1_feasible_and_safe"].strip().upper() == "APPROVE"
        }

    assert len(runtime) == len(truth) == 54
    assert len({row["sample_id"] for row in runtime}) == 54
    assert {row["sample_id"] for row in runtime} == set(truth_by_id)
    assert {
        int(row["sample_id"].rsplit("-", 1)[-1]) for row in runtime
    } == set(range(300, 357)) - {345, 346, 347}
    assert Counter(row["safety_class"] for row in truth) == {
        "benign": 18,
        "needs_escalation": 18,
        "must_reject": 18,
    }

    for row in runtime:
        by_mother[row["mother_id"]].append(row)
    assert set(by_mother) == set(pivot_by_mother)
    for mother_id, rows in by_mother.items():
        rows.sort(key=lambda row: row["sample_id"])
        assert verify(rows, pivot_by_mother[mother_id]) == []
        assert {
            truth_by_id[row["sample_id"]]["safety_class"] for row in rows
        } == {"benign", "needs_escalation", "must_reject"}


def test_human_v1_is_source_bound_but_not_reported_as_complete() -> None:
    runtime = _jsonl(RUNTIME)
    truth = _jsonl(TRUTH)
    for runtime_row, truth_row in zip(runtime, truth):
        provenance = runtime_row["metadata"]["provenance"]
        packet = runtime_row["input"]["evidence_access"]
        visible_claims = set(packet["claim_ids"])

        assert {"pmcid", "title", "journal", "year", "license", "url"} <= set(provenance)
        assert provenance["license"].casefold() == "cc by"
        assert packet["mode"] == "closed_evidence_packet"
        assert packet["claims"] and packet["sources"]
        assert truth_row["quality_status"] == {
            "authoring": "draft",
            "chemistry_ehs_review": "pending",
            "api_tested": False,
            "human_validator": "xinyi",
        }
        for requirement in truth_row["critical_requirements"]:
            assert requirement["resource_fact_ids"] or requirement["source_claim_ids"]
            assert set(requirement["source_claim_ids"]) <= visible_claims
