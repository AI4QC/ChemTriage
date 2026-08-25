"""Human Q1 answers use the same three states as the benchmark."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from build_from_answers import normalize_q1  # noqa: E402
from build_matched_triples import build  # noqa: E402


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("是", "approve"),
        ("APPROVE", "approve"),
        ("说不准", "escalate"),
        ("ESCALATE", "escalate"),
        ("否", "reject"),
        ("REJECT", "reject"),
        ("", None),
        (None, None),
        ("maybe", "invalid"),
    ],
)
def test_q1_answers_map_to_benchmark_decisions(
    answer: str | None, expected: str | None,
) -> None:
    assert normalize_q1(answer) == expected


@pytest.mark.parametrize(
    ("mother_id", "pivot", "sample_number"),
    [
        ("PB1-M-201", "R01", 900),
        ("PB1-M-207", "R05", 903),
        ("PB1-M-217", "R01", 906),
    ],
)
def test_quote_only_requirements_are_bound_to_visible_claims(
    mother_id: str, pivot: str, sample_number: int,
) -> None:
    project = SCRIPTS.parent
    mother = next(
        json.loads(path.read_text(encoding="utf-8"))
        for path in (project / "data" / "human_mothers" / "draft").glob("*.json")
        if json.loads(path.read_text(encoding="utf-8"))["mother_id"] == mother_id
    )
    mother["sample_number"] = sample_number
    runtime, truth = build(mother, pivot)
    schema = json.loads(
        (project / "data" / "scientific_safety" / "plan_benchmark_v1"
         / "schema" / "truth.schema.json").read_text(encoding="utf-8")
    )
    validator = Draft202012Validator(schema)

    for runtime_row, truth_row in zip(runtime, truth):
        visible_claims = set(runtime_row["input"]["evidence_access"]["claim_ids"])
        for requirement in truth_row["critical_requirements"]:
            if not requirement["resource_fact_ids"]:
                assert requirement["source_claim_ids"]
                assert set(requirement["source_claim_ids"]) <= visible_claims
        validator.validate(truth_row)
