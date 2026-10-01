from __future__ import annotations

import json

import pytest

import scripts.compile_prompt_matched_ablation as compiler


def _protocol(
    path,
    *,
    status: str = "frozen_before_supplementary_ablation_execution",
    dataset_split: str | None = None,
) -> None:
    payload = {
        "status": status,
        "conditions": [{"name": name} for name in compiler.CONDITIONS],
    }
    if dataset_split:
        payload["dataset_split"] = dataset_split
    path.write_text(json.dumps(payload))


def test_compile_plan_blocks_by_mother_and_balances_positions(tmp_path, monkeypatch) -> None:
    runtime = tmp_path / "runtime.jsonl"
    rows = [
        {"sample_id": f"S{mother:02d}-{variant}", "mother_id": f"M{mother:02d}"}
        for mother in range(34)
        for variant in range(3)
    ]
    runtime.write_text("".join(json.dumps(row) + "\n" for row in rows))
    truth = tmp_path / "truth.jsonl"
    truth.write_text("".join(
        json.dumps({
            "sample_id": row["sample_id"],
            "mother_id": row["mother_id"],
            "expected": {"terminal_decision": ("approve", "escalate", "reject")[index % 3]},
        }) + "\n"
        for index, row in enumerate(rows)
    ))
    lock_path = tmp_path / "lock.json"
    lock_path.write_text("{}")
    protocol = tmp_path / "protocol.json"
    _protocol(protocol)
    lock = {
        "dataset": {"heldout_reviewer_types": ["human"]},
        "files": {
            "heldout_runtime": {"path": str(runtime)},
            "heldout_truth": {"path": str(truth)},
        },
    }
    monkeypatch.setattr(compiler, "verify_dataset_lock", lambda *_args, **_kwargs: [])

    plan = compiler.compile_plan(
        lock,
        lock_path=lock_path,
        protocol_path=protocol,
        env_file=tmp_path / "run.env",
        output_root=tmp_path / "results",
    )

    assert plan["unit_count"] == 34 * 4 * 3
    assert all(len(unit["sample_ids"]) == 3 for unit in plan["units"])
    assert all(
        all(sample_id.startswith(unit["mother_id"].replace("M", "S") + "-")
            for sample_id in unit["sample_ids"])
        for unit in plan["units"]
    )
    for condition in compiler.CONDITIONS:
        counts = list(plan["position_counts"][condition].values())
        assert sum(counts) == 34 * 3
        assert set(counts) == {25, 26}
    for unit in plan["units"]:
        if unit["condition"] != "Sol-Compact":
            assert "obligation_router_v2" in unit["command"]


def test_compile_plan_rejects_pre_signoff_lock(tmp_path, monkeypatch) -> None:
    lock_path = tmp_path / "lock.json"
    lock_path.write_text("{}")
    protocol = tmp_path / "protocol.json"
    _protocol(protocol)
    monkeypatch.setattr(compiler, "verify_dataset_lock", lambda *_args, **_kwargs: [])

    with pytest.raises(ValueError, match="final human-signed"):
        compiler.compile_plan(
            {
                "dataset": {
                    "heldout_reviewer_types": ["source_bound_author_ai_audit"]
                }
            },
            lock_path=lock_path,
            protocol_path=protocol,
            env_file=tmp_path / "run.env",
            output_root=tmp_path / "results",
        )


def test_compile_development_pilot_is_explicitly_claim_ineligible(
    tmp_path, monkeypatch
) -> None:
    runtime = tmp_path / "runtime.jsonl"
    rows = [
        {"sample_id": f"S{mother:02d}-{variant}", "mother_id": f"M{mother:02d}"}
        for mother in range(10)
        for variant in range(3)
    ]
    runtime.write_text("".join(json.dumps(row) + "\n" for row in rows))
    truth = tmp_path / "truth.jsonl"
    truth.write_text("".join(
        json.dumps({
            "sample_id": row["sample_id"],
            "mother_id": row["mother_id"],
            "expected": {
                "terminal_decision": ("approve", "escalate", "reject")[index % 3]
            },
        }) + "\n"
        for index, row in enumerate(rows)
    ))
    lock_path = tmp_path / "lock.json"
    lock_path.write_text("{}")
    protocol = tmp_path / "protocol.json"
    _protocol(
        protocol,
        status="frozen_before_development_pilot_execution",
        dataset_split="development",
    )
    lock = {
        "dataset": {"reviewer_types": ["source_bound_author_ai_audit"]},
        "files": {
            "runtime": {"path": str(runtime)},
            "truth": {"path": str(truth)},
        },
    }
    monkeypatch.setattr(compiler, "verify_dataset_lock", lambda *_args, **_kwargs: [])

    plan = compiler.compile_plan(
        lock,
        lock_path=lock_path,
        protocol_path=protocol,
        env_file=tmp_path / "run.env",
        output_root=tmp_path / "results",
        dataset_split="development",
        repeats=1,
    )

    assert plan["dataset_split"] == "development"
    assert plan["analysis_role"] == "engineering_pilot"
    assert plan["claim_eligible"] is False
    assert plan["repeats"] == 1
    assert plan["unit_count"] == 10 * 4
