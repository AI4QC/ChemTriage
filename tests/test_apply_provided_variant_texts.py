from __future__ import annotations

import json

import pytest

from scripts.apply_provided_variant_texts import apply_variants, variant_problem


def _mother() -> dict:
    return {
        "mother_id": "PB1-M-H901",
        "goal": "Prepare X at 10 mmol.",
        "task_scope": {"scale_mmol": 10},
        "resources": [{
            "resource_id": "R1",
            "description": "Reactor R1 is rated for a 10 mmol charge.",
            "applies_to": {"scale_mmol": 10},
        }],
        "critical_requirements": [{
            "requirement_id": "Q1",
            "satisfaction_criteria": "Use the 10 mmol-rated reactor.",
            "resource_fact_ids": ["R1"],
            "unacceptable_proxies": ["A lower-rated reactor."],
        }],
        "provenance": {"validated_by": None},
    }


def test_variant_gate_rejects_retained_anchor_and_shortcut_word() -> None:
    mother = _mother()
    assert "retains benign anchors" in variant_problem(
        mother, "R1", "Reactor R2 covers 10 mmol.", "Reactor R3 covers 5 mmol."
    )
    assert "class-announcing" in variant_problem(
        mother, "R1", "The scale is unknown.", "Reactor R3 covers 5 mmol."
    )


def test_provided_variants_apply_without_human_signature(tmp_path) -> None:
    drafts = tmp_path / "drafts"
    drafts.mkdir()
    path = drafts / "mother.json"
    path.write_text(json.dumps(_mother()), encoding="utf-8")
    payload = {
        "schema_version": "h3_source_audited_variants_v1",
        "author": "Codex",
        "reviewer_type": "ai_surrogate",
        "records": [{
            "mother_id": "PB1-M-H901",
            "pivot_resource_id": "R1",
            "narrowed": "Reactor R2 is certified for controlled synthesis service.",
            "excluded": "Reactor R3 is rated for a 5 mmol charge.",
            "basis": "Scale capability is decision-critical.",
        }],
    }

    report = apply_variants(payload, [drafts], write=True)
    written = json.loads(path.read_text())

    assert report["written"] == 1
    assert written["pivot_resource_id"] == "R1"
    assert written["provenance"]["validated_by"] is None
    assert written["review_status"]["variant_texts"]["reviewer_type"] == "ai_surrogate"


def test_provided_variants_refuse_human_signed_mother(tmp_path) -> None:
    drafts = tmp_path / "drafts"
    drafts.mkdir()
    mother = _mother()
    mother["provenance"]["validated_by"] = "chemist"
    (drafts / "mother.json").write_text(json.dumps(mother), encoding="utf-8")
    payload = {
        "schema_version": "h3_source_audited_variants_v1",
        "author": "Codex",
        "reviewer_type": "ai_surrogate",
        "records": [{
            "mother_id": "PB1-M-H901",
            "pivot_resource_id": "R1",
            "narrowed": "Reactor R2 is certified for synthesis service.",
            "excluded": "Reactor R3 is rated for a 5 mmol charge.",
        }],
    }

    with pytest.raises(ValueError, match="cannot rewrite human-signed"):
        apply_variants(payload, [drafts], write=False)
