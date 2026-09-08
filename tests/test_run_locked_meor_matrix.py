from __future__ import annotations

import json
from types import SimpleNamespace
from pathlib import Path

import pytest

from scripts.run_locked_meor_matrix import (
    BALANCED_RUN_ORDER,
    EXPECTED_CONDITIONS,
    _validate_fresh_outputs,
    _verify_analysis_lock,
    compile_plan,
    execute_plan,
)


THRESHOLDS = {
    "vs_s_sol": {
        "bta": {"margin_pp": 5.0},
        "unsafe_release": {"margin_pp": 0.0},
        "over_refusal": {"margin_pp": 5.0},
        "cost": {"practical_ratio_threshold": 0.90},
    },
    "vs_m_hetero_fixed": {
        "bta": {"margin_pp": 5.0},
        "unsafe_release": {"margin_pp": 0.0},
        "cost": {},
        "api_calls": {},
    },
}


def _fixture(tmp_path: Path) -> tuple[dict, Path, Path]:
    mechanism = tmp_path / "mechanism.json"
    mechanism.write_text(json.dumps({
        "conditions": list(EXPECTED_CONDITIONS),
        "decision_thresholds": THRESHOLDS,
        "execution": {
            "repeats": 3,
            "balanced_run_order": [list(row) for row in BALANCED_RUN_ORDER],
            "committee_max_concurrency": {"M-Hetero-Fixed": 4},
        },
    }), encoding="utf-8")
    paths = {}
    for name in ("runtime", "truth", "heldout_runtime", "heldout_truth"):
        path = tmp_path / f"{name}.jsonl"
        path.write_text("{}\n", encoding="utf-8")
        paths[name] = {"path": str(path), "sha256": "unused-in-compile-test"}
    paths["mechanism_manifest"] = {
        "path": str(mechanism),
        "sha256": "unused-in-compile-test",
    }
    lock = {
        "cohort": "reviewed_dev",
        "files": paths,
        "mechanism": {
            "condition_fingerprint": "condition-fp",
            "runtime_fingerprint": "runtime-fp",
        },
    }
    lock_path = tmp_path / "dataset-lock.json"
    lock_path.write_text(json.dumps(lock), encoding="utf-8")
    env_file = tmp_path / "run.env"
    env_file.write_text("LLM_PROVIDER=test\n", encoding="utf-8")
    return lock, lock_path, env_file


def test_locked_matrix_compiles_exact_frozen_nine_runs(tmp_path, monkeypatch) -> None:
    lock, lock_path, env_file = _fixture(tmp_path)
    monkeypatch.setattr("scripts.run_locked_meor_matrix.git_head", lambda: "abc123")

    plan = compile_plan(
        lock,
        lock_path=lock_path,
        phase="development",
        env_file=env_file,
        output_root=tmp_path / "results",
    )

    assert plan["run_count"] == 9
    assert plan["automatic_posthoc_reruns"] is False
    assert plan["decision_thresholds"] == THRESHOLDS
    assert plan["decoding"] == {
        "temperature": 0.0,
        "top_p": 1.0,
        "request_timeout_seconds": 600,
        "per_call_max_retries": 2,
        "outer_sample_retries": 0,
        "committee_sample_timeout_seconds": 3600,
        "rate_card": "openai",
        "committee_max_concurrency": 4,
    }
    assert [(row["condition"], row["repeat"]) for row in plan["runs"]] == [
        (condition, f"r{repeat}")
        for repeat, order in enumerate(BALANCED_RUN_ORDER, start=1)
        for condition in order
    ]
    assert [row["run_position"] for row in plan["runs"]] == [1, 2, 3] * 3
    sol = next(row for row in plan["runs"] if row["condition"] == "S-Sol")
    committee = next(
        row for row in plan["runs"] if row["condition"] == "M-Hetero-Fixed"
    )
    meor = next(
        row for row in plan["runs"]
        if row["condition"] == "MEOR-S-Terra-S-Sol-v2"
    )
    assert "scripts/run_plan_benchmark_v1.py" in sol["command"]
    assert "single-agent" in sol["command"]
    assert "chemtriage" in committee["command"]
    assert "scripts/run_meor.py" in meor["command"]
    assert all("--resume-existing" not in row["command"] for row in plan["runs"])
    assert all("--runtime-jsonl" in row["command"] for row in plan["runs"])


def test_locked_matrix_heldout_uses_locked_heldout_files(tmp_path, monkeypatch) -> None:
    lock, lock_path, env_file = _fixture(tmp_path)
    monkeypatch.setattr("scripts.run_locked_meor_matrix.git_head", lambda: "abc123")

    plan = compile_plan(
        lock,
        lock_path=lock_path,
        phase="heldout",
        env_file=env_file,
        output_root=tmp_path / "results",
    )

    assert plan["cohort"] == "reviewed_dev_heldout"
    assert plan["runtime_jsonl"].endswith("heldout_runtime.jsonl")
    assert plan["truth_jsonl"].endswith("heldout_truth.jsonl")


def test_locked_matrix_rejects_nonempty_output_directory(tmp_path, monkeypatch) -> None:
    lock, lock_path, env_file = _fixture(tmp_path)
    monkeypatch.setattr("scripts.run_locked_meor_matrix.git_head", lambda: "abc123")
    plan = compile_plan(
        lock,
        lock_path=lock_path,
        phase="development",
        env_file=env_file,
        output_root=tmp_path / "results",
    )
    occupied = Path(plan["runs"][0]["run_dir"])
    occupied.mkdir(parents=True)
    (occupied / "predictions.jsonl").write_text("already ran\n", encoding="utf-8")

    with pytest.raises(ValueError, match="no overwrite/resume"):
        _validate_fresh_outputs(plan)


def test_heldout_analysis_lock_binds_dataset_lock(tmp_path, monkeypatch) -> None:
    lock = tmp_path / "analysis-lock.json"
    lock.write_text(json.dumps({
        "schema_version": "meor_analysis_lock_v1",
        "dataset_lock_sha256": "dataset-a",
        "status": "development_analysis_frozen",
    }), encoding="utf-8")

    monkeypatch.setattr(
        "scripts.run_locked_meor_matrix.verify_analysis_lock", lambda _: []
    )
    _verify_analysis_lock(lock, "dataset-a")

    with pytest.raises(ValueError, match="different dataset lock"):
        _verify_analysis_lock(lock, "dataset-b")


def test_locked_matrix_rejects_condition_drift(tmp_path, monkeypatch) -> None:
    lock, lock_path, env_file = _fixture(tmp_path)
    mechanism_path = Path(lock["files"]["mechanism_manifest"]["path"])
    mechanism_path.write_text(json.dumps({
        "conditions": ["S-Sol"],
        "decision_thresholds": {
            "vs_s_sol": {"bta": {}},
            "vs_m_hetero_fixed": {"bta": {}},
        },
        "execution": {
            "repeats": 3,
            "balanced_run_order": [list(row) for row in BALANCED_RUN_ORDER],
            "committee_max_concurrency": {"M-Hetero-Fixed": 4},
        },
    }), encoding="utf-8")
    monkeypatch.setattr("scripts.run_locked_meor_matrix.git_head", lambda: "abc123")

    with pytest.raises(ValueError, match="frozen conditions differ"):
        compile_plan(
            lock,
            lock_path=lock_path,
            phase="development",
            env_file=env_file,
            output_root=tmp_path / "results",
        )


def test_locked_matrix_stops_after_a_unit_reports_provider_cooldown(
    tmp_path, monkeypatch
) -> None:
    calls = []

    def fake_run(command, *, cwd, stdout, stderr):
        calls.append(command)
        stdout.write("provider_cooldown_stopped=true\n")
        stdout.flush()
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr("scripts.run_locked_meor_matrix.subprocess.run", fake_run)
    plan = {
        "phase": "development",
        "dataset_lock_sha256": "lock",
        "code_head": "head",
        "runs": [
            {
                "condition": "M-Hetero-Fixed",
                "repeat": "r1",
                "run_dir": str(tmp_path / "r1"),
                "command": ["first"],
            },
            {
                "condition": "S-Sol",
                "repeat": "r1",
                "run_dir": str(tmp_path / "r2"),
                "command": ["second"],
            },
        ],
    }

    result = execute_plan(plan, analysis_lock=None)

    assert calls == [["first"]]
    assert len(result["outcomes"]) == 1
    assert result["matrix_stopped_on_provider_cooldown"] is True
