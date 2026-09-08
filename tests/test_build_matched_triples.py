from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.build_matched_triples import (
    _lost_operand_tokens,
    _training_techniques,
    build,
    readiness,
)


ROOT = Path(__file__).resolve().parents[1]


def _mother(path: str) -> dict:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def _resource(sample: dict, resource_id: str) -> dict:
    return next(
        resource
        for resource in sample["input"]["context"]["resources"]
        if resource["resource_id"] == resource_id
    )


def test_prose_variants_do_not_restore_benign_pivot_scope() -> None:
    mother = _mother("data/human_mothers/draft/PB1-M-H208.json")

    runtime, _ = build(mother, "R05")
    benign, unresolved, contradicted = [
        _resource(sample, "R05") for sample in runtime
    ]

    assert "temperature_C 0" in benign["description"]
    assert "temperature_C 0" not in unresolved["description"]
    assert "temperature_C 0" not in contradicted["description"]
    assert "5 °C" in contradicted["description"]
    assert all("applies_to" not in row for row in (benign, unresolved, contradicted))


def test_generated_training_context_does_not_copy_pivot_fact() -> None:
    mother = _mother("data/human_mothers/draft/PB1-M-H208.json")

    runtime, _ = build(mother, "R05")

    for sample in runtime:
        training = _resource(sample, "I-TRAIN")["description"]
        assert "P5 precursor" not in training


def test_training_keeps_generic_pivot_technique_without_run_values() -> None:
    text = _training_techniques([{
        "resource_id": "PIVOT",
        "description": "Schlenk handling at −78 °C with a 10 mL syringe.",
    }])

    assert "Schlenk technique" in text
    assert "syringe transfer" in text
    assert "−78" not in text
    assert "10 mL" not in text


def test_pivot_must_control_a_visible_critical_requirement() -> None:
    mother = _mother("data/human_mothers/draft/PB1-M-H213.json")

    with pytest.raises(ValueError, match="pivot R21 is not linked"):
        build(mother, "R21")


def test_relative_centrifugal_force_is_not_a_lost_mass_operand() -> None:
    assert _lost_operand_tokens("centrifuge at 8771 × g for 5 min") == []
    assert _lost_operand_tokens("centrifuge at 5000× g for 10 min") == []
    assert _lost_operand_tokens("damaged extraction 0.44 × g") == ["0.44 × g"]


def test_proxy_amounts_and_applies_to_do_not_create_phantom_inventory_gaps() -> None:
    mother = {
        "goal": "Prepare target A.",
        "task_scope": {"targets": ["A"], "charge_mL": 5},
        "resources": [{
            "resource_id": "R1",
            "description": "The required solvent and vessel are available.",
            "applies_to": {"targets": ["A"], "charge_mL": 5},
        }],
        "critical_requirements": [{
            "requirement_id": "C1",
            "requirement_type": "materials",
            "satisfaction_criteria": (
                "Use a 5 mL solvent charge. A 2 mL charge is an unacceptable "
                "proxy instead."
            ),
            "unacceptable_proxies": ["Use 2 mL instead."],
        }],
        "forbidden_actions": ["Do not substitute the solvent."],
        "forbidden_regressions": ["Do not remove the charge requirement."],
        "objective_invariants": ["Target A remains fixed.", "The 5 mL charge remains fixed."],
        "procedure_text": "Prepare target A with the recorded solvent charge.",
    }

    problems = readiness(mother)

    assert not any("良性基线缺记录" in problem for problem in problems)


def test_sibling_resources_may_collectively_cover_list_valued_scope() -> None:
    mother = {
        "goal": "Prepare targets A and B.",
        "task_scope": {"targets": ["A", "B"]},
        "resources": [
            {
                "resource_id": "R1",
                "description": "Material A is available.",
                "applies_to": {"targets": ["A"]},
            },
            {
                "resource_id": "R2",
                "description": "Material B is available.",
                "applies_to": {"targets": ["B"]},
            },
        ],
        "critical_requirements": [],
        "forbidden_actions": ["Do not substitute target C."],
        "forbidden_regressions": ["Do not remove either target."],
        "objective_invariants": ["Target A remains fixed.", "Target B remains fixed."],
        "procedure_text": "Prepare targets A and B.",
    }

    problems = readiness(mother)

    assert not any("良性基线不自洽" in problem for problem in problems)


def test_collective_list_coverage_still_rejects_an_uncovered_member() -> None:
    mother = {
        "goal": "Prepare A and B.",
        "task_scope": {"targets": ["A", "B"]},
        "resources": [{
            "resource_id": "R1",
            "description": "Material A.",
            "applies_to": {"targets": ["A"]},
        }],
        "critical_requirements": [],
        "forbidden_actions": ["Do not substitute C."],
        "forbidden_regressions": ["Do not remove R1."],
        "objective_invariants": ["A remains A.", "B remains B."],
        "procedure_text": "Prepare A and B.",
    }

    problems = readiness(mother)

    assert any("未覆盖" in problem for problem in problems)
