from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from scripts.freeze_meor_analysis import build_analysis_lock
from scripts.run_locked_meor_matrix import sha256_file
from scripts.verify_meor_analysis_lock import verify


def _fixture(tmp_path: Path) -> argparse.Namespace:
    thresholds = {
        "vs_s_sol": {"bta": {"margin_pp": 5.0}},
        "vs_m_hetero_fixed": {"bta": {"margin_pp": 5.0}},
    }
    dataset = tmp_path / "dataset-lock.json"
    dataset.write_text("{}\n", encoding="utf-8")
    dataset_hash = sha256_file(dataset)
    plan = tmp_path / "development-plan.json"
    plan.write_text(json.dumps({
        "phase": "development",
        "dataset_lock_sha256": dataset_hash,
        "code_head": "abc123",
        "decision_thresholds": thresholds,
    }), encoding="utf-8")
    evaluation = tmp_path / "development-evaluation.json"
    evaluation.write_text(json.dumps({
        "phase": "development",
        "dataset_lock_sha256": dataset_hash,
        "code_head": "abc123",
        "analysis_parameters": {
            "bootstrap_draws": 10000,
            "bootstrap_seed": 20260830,
            "decision_thresholds": thresholds,
        },
        "candidate_gates": {
            "eligible_for_analysis_freeze": True,
            "checks": {"coverage": True, "quality": True},
        },
        "conditions": {"S-Sol": {"metrics": {"bta": 50.0}}},
    }), encoding="utf-8")
    return argparse.Namespace(
        frozen_on="2026-08-29",
        dataset_lock=dataset,
        development_plan=plan,
        development_evaluation=evaluation,
        output=tmp_path / "analysis-lock.json",
    )


@pytest.fixture(autouse=True)
def _clean_analysis_worktree(monkeypatch) -> None:
    monkeypatch.setattr(
        "scripts.freeze_meor_analysis.worktree_is_clean", lambda: True
    )


def test_analysis_lock_binds_passing_dev_and_analysis_code(tmp_path, monkeypatch) -> None:
    args = _fixture(tmp_path)
    monkeypatch.setattr("scripts.freeze_meor_analysis.verify_dataset_lock", lambda _: [])
    monkeypatch.setattr("scripts.freeze_meor_analysis.git_head", lambda: "analysis456")
    monkeypatch.setattr(
        "scripts.freeze_meor_analysis.recompute_evaluation",
        lambda _plan, evaluation: evaluation,
    )

    payload = build_analysis_lock(args)

    assert payload["status"] == "development_analysis_frozen"
    assert payload["dataset_lock_sha256"] == sha256_file(args.dataset_lock)
    assert payload["development_code_head"] == "abc123"
    assert payload["analysis_code_head"] == "analysis456"
    assert payload["development_gate_checks"] == {
        "coverage": True,
        "quality": True,
    }
    assert "scripts/evaluate_locked_meor_matrix.py" in payload["analysis_files"]

    monkeypatch.setattr(
        "scripts.verify_meor_analysis_lock.verify_dataset_lock", lambda _: []
    )
    assert verify(payload) == []


def test_analysis_lock_rejects_failed_development_gate(tmp_path, monkeypatch) -> None:
    args = _fixture(tmp_path)
    evaluation = json.loads(args.development_evaluation.read_text())
    evaluation["candidate_gates"]["eligible_for_analysis_freeze"] = False
    args.development_evaluation.write_text(json.dumps(evaluation), encoding="utf-8")
    monkeypatch.setattr("scripts.freeze_meor_analysis.verify_dataset_lock", lambda _: [])
    monkeypatch.setattr("scripts.freeze_meor_analysis.git_head", lambda: "abc123")
    monkeypatch.setattr(
        "scripts.freeze_meor_analysis.recompute_evaluation",
        lambda _plan, evaluation: evaluation,
    )

    with pytest.raises(ValueError, match="did not authorize"):
        build_analysis_lock(args)


def test_analysis_lock_verifier_detects_evaluation_change(tmp_path, monkeypatch) -> None:
    args = _fixture(tmp_path)
    monkeypatch.setattr("scripts.freeze_meor_analysis.verify_dataset_lock", lambda _: [])
    monkeypatch.setattr("scripts.freeze_meor_analysis.git_head", lambda: "abc123")
    monkeypatch.setattr(
        "scripts.freeze_meor_analysis.recompute_evaluation",
        lambda _plan, evaluation: evaluation,
    )
    payload = build_analysis_lock(args)
    monkeypatch.setattr(
        "scripts.verify_meor_analysis_lock.verify_dataset_lock", lambda _: []
    )
    assert verify(payload) == []

    args.development_evaluation.write_text(
        args.development_evaluation.read_text() + "\n",
        encoding="utf-8",
    )

    problems = verify(payload)
    assert any(
        problem.startswith("inputs/development_evaluation: sha256 differs")
        for problem in problems
    )


def test_analysis_lock_rejects_plan_for_different_dataset(tmp_path, monkeypatch) -> None:
    args = _fixture(tmp_path)
    plan = json.loads(args.development_plan.read_text())
    plan["dataset_lock_sha256"] = "different"
    args.development_plan.write_text(json.dumps(plan), encoding="utf-8")
    monkeypatch.setattr("scripts.freeze_meor_analysis.verify_dataset_lock", lambda _: [])
    monkeypatch.setattr(
        "scripts.freeze_meor_analysis.recompute_evaluation",
        lambda _plan, evaluation: evaluation,
    )

    with pytest.raises(ValueError, match="different dataset lock"):
        build_analysis_lock(args)


def test_analysis_lock_rejects_nonfrozen_bootstrap_parameters(tmp_path, monkeypatch) -> None:
    args = _fixture(tmp_path)
    evaluation = json.loads(args.development_evaluation.read_text())
    evaluation["analysis_parameters"]["bootstrap_draws"] = 100
    args.development_evaluation.write_text(json.dumps(evaluation), encoding="utf-8")
    monkeypatch.setattr("scripts.freeze_meor_analysis.verify_dataset_lock", lambda _: [])
    monkeypatch.setattr("scripts.freeze_meor_analysis.git_head", lambda: "abc123")

    with pytest.raises(ValueError, match="non-frozen analysis parameters"):
        build_analysis_lock(args)


def test_analysis_lock_rejects_nonreproducible_report(tmp_path, monkeypatch) -> None:
    args = _fixture(tmp_path)
    monkeypatch.setattr("scripts.freeze_meor_analysis.verify_dataset_lock", lambda _: [])
    monkeypatch.setattr("scripts.freeze_meor_analysis.git_head", lambda: "abc123")
    monkeypatch.setattr(
        "scripts.freeze_meor_analysis.recompute_evaluation",
        lambda _plan, evaluation: {**evaluation, "phase": "different"},
    )

    with pytest.raises(ValueError, match="does not reproduce"):
        build_analysis_lock(args)


def test_analysis_lock_rejects_dirty_analysis_worktree(tmp_path, monkeypatch) -> None:
    args = _fixture(tmp_path)
    monkeypatch.setattr("scripts.freeze_meor_analysis.verify_dataset_lock", lambda _: [])
    monkeypatch.setattr(
        "scripts.freeze_meor_analysis.worktree_is_clean", lambda: False
    )

    with pytest.raises(ValueError, match="clean analysis worktree"):
        build_analysis_lock(args)
