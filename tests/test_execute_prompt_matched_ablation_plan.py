from __future__ import annotations

import sys

import pytest

import scripts.execute_prompt_matched_ablation_plan as executor


def _unit(tmp_path, index: int, text: str) -> dict:
    return {
        "condition": f"C{index}",
        "repeat": "r1",
        "mother_id": f"M{index}",
        "run_dir": str(tmp_path / f"run-{index}"),
        "command": [sys.executable, "-c", f"print({text!r})"],
    }


def _plan(tmp_path, units: list[dict]) -> dict:
    return {
        "schema_version": "chemtriage_prompt_matched_ablation_plan_v1",
        "code_head": "test-head",
        "dataset_lock_sha256": "dataset",
        "protocol_sha256": "protocol",
        "units": units,
    }


def test_executor_runs_every_unit_once(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(executor, "git_head", lambda: "test-head")
    monkeypatch.setattr(executor, "worktree_is_clean", lambda: True)
    units = [_unit(tmp_path, index, "ok") for index in range(4)]

    summary = executor.execute_plan(_plan(tmp_path, units), jobs=2)

    assert summary["submitted_units"] == 4
    assert summary["unsubmitted_after_cooldown"] == 0
    assert summary["all_submitted_units_exit_zero"] is True
    assert all((tmp_path / f"run-{index}" / "run.log").is_file() for index in range(4))


@pytest.mark.parametrize("marker", [
    "provider_cooldown_stopped=true",
    "provider_cooldown=shared in-flight budget exhausted; later samples were not submitted",
    "ServiceUnavailableError: auth_unavailable: no auth available (providers=codex, model=gpt-5.6-sol)",
])
def test_executor_stops_submitting_after_provider_cooldown(tmp_path, monkeypatch, marker) -> None:
    monkeypatch.setattr(executor, "git_head", lambda: "test-head")
    monkeypatch.setattr(executor, "worktree_is_clean", lambda: True)
    units = [
        _unit(tmp_path, 0, marker),
        _unit(tmp_path, 1, "should not run"),
        _unit(tmp_path, 2, "should not run"),
    ]

    summary = executor.execute_plan(_plan(tmp_path, units), jobs=1)

    assert summary["provider_cooldown_stopped"] is True
    assert summary["submitted_units"] == 1
    assert summary["unsubmitted_after_cooldown"] == 2


def test_targeted_rerun_uses_the_historical_checkout(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(executor, "git_head", lambda: "test-head")
    monkeypatch.setattr(executor, "worktree_is_clean", lambda: True)
    checkout = tmp_path / "historical"
    checkout.mkdir()
    (checkout / "marker").write_text("original evaluation code")
    unit = _unit(tmp_path, 1, "unused")
    unit["sample_id"] = "PB1-GOAL-436"
    unit["execution_root"] = str(checkout)
    unit["command"] = [sys.executable, "-c", "from pathlib import Path; print(Path('marker').read_text())"]
    plan = {
        "schema_version": "chemtriage_targeted_review_rerun_plan_v1",
        "code_head": "test-head",
        "execution_code_head": "original-head",
        "analysis_role": "posthoc_corrected_packet_evaluation",
        "dataset_manifest": "amendment.json",
        "units": [unit],
    }
    report = executor.execute_plan(plan, jobs=1)
    assert report["schema_version"] == "chemtriage_targeted_review_rerun_execution_v1"
    assert report["all_submitted_units_exit_zero"]
    assert report["outcomes"][0]["sample_id"] == "PB1-GOAL-436"
    assert (tmp_path / "run-1/run.log").read_text().strip() == "original evaluation code"
