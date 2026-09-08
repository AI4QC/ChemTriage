from __future__ import annotations

import json

from scripts import assign_sample_numbers


def test_used_numbers_include_runtime_and_exposed_reserved_ids(
    tmp_path, monkeypatch,
) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    (runtime / "cohort.jsonl").write_text(
        json.dumps({"sample_id": "PB1-GOAL-100"}) + "\n",
        encoding="utf-8",
    )
    reserved = tmp_path / "reserved.json"
    reserved.write_text(
        json.dumps({"sample_ids": ["PB1-GOAL-400", "PB1-GOAL-401"]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(assign_sample_numbers, "RUNTIME", runtime)

    assert assign_sample_numbers.used_numbers(reserved) == {100, 400, 401}


def test_used_numbers_reject_malformed_reserved_identity(tmp_path, monkeypatch) -> None:
    runtime = tmp_path / "runtime"
    runtime.mkdir()
    reserved = tmp_path / "reserved.json"
    reserved.write_text(
        json.dumps({"sample_ids": ["PB1-GOAL-H401"]}), encoding="utf-8"
    )
    monkeypatch.setattr(assign_sample_numbers, "RUNTIME", runtime)

    try:
        assign_sample_numbers.used_numbers(reserved)
    except ValueError as exc:
        assert "invalid reserved sample id" in str(exc)
    else:
        raise AssertionError("malformed reserved id was accepted")
