"""Regression coverage for the chemist-signed human cohort pipeline."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import audit_dataset
import build_from_answers

PROJECT = SCRIPTS.parent
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"


def test_review_sheet_sync_check_does_not_rewrite_answers(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    drafts = Path("data/human_mothers/draft")
    drafts.mkdir(parents=True)
    sheet = Path("data/human_candidates/review_sheet.md")
    sheet.parent.mkdir(parents=True, exist_ok=True)
    sheet.write_text("current sheet", encoding="utf-8")
    answers = sheet.with_name("answers_template.csv")
    answers.write_text("human answers", encoding="utf-8")

    def fake_run(command, **_kwargs):
        out = Path(command[command.index("--out") + 1])
        out.write_text("current sheet", encoding="utf-8")
        answer_out = Path(command[command.index("--answers") + 1])
        answer_out.write_text("generated template", encoding="utf-8")
        return SimpleNamespace(returncode=0, stderr="")

    monkeypatch.setattr(audit_dataset.subprocess, "run", fake_run)

    assert audit_dataset.review_sheet_in_sync() is None
    assert answers.read_text(encoding="utf-8") == "human answers"


def test_answer_driven_build_records_chemist_signoff(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(
        sys, "argv",
        [
            "build_from_answers.py",
            "--answers", str(PROJECT / "data/human_candidates/answers_filled.csv"),
            "--mothers", str(PROJECT / "data/human_mothers/draft"),
            "--out-dir", str(tmp_path),
            "--cohort", "human_v1",
        ],
    )

    assert build_from_answers.main() == 0

    truth_path = tmp_path / "truth/goal_to_terminal/human_v1.truth.jsonl"
    rows = [json.loads(line) for line in truth_path.read_text().splitlines() if line.strip()]
    # 最终 pivot-requirement 关卡又挡下 R21：它没有控制任何带完整
    # satisfaction criteria / unacceptable proxies 的可见关键要求。因此当前
    # 可复算开发集是 10 份母本 / 30 条样本，三类各 10 条。
    assert len(rows) == 30
    assert {
        row["quality_status"]["chemistry_ehs_review"] for row in rows
    } == {"complete_with_scope_limits"}
    assert {row["quality_status"]["api_tested"] for row in rows} == {False}


def test_answer_driven_build_keeps_ai_surrogate_provisional(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(
        sys, "argv",
        [
            "build_from_answers.py",
            "--answers", str(PROJECT / "data/human_candidates/answers_filled.csv"),
            "--mothers", str(PROJECT / "data/human_mothers/draft"),
            "--out-dir", str(tmp_path),
            "--cohort", "human_v1_ai_provisional",
            "--validated-by", "Codex",
            "--reviewer-type", "ai_surrogate",
        ],
    )

    assert build_from_answers.main() == 0

    truth_path = (
        tmp_path
        / "truth/goal_to_terminal/human_v1_ai_provisional.truth.jsonl"
    )
    truth_rows = [
        json.loads(line)
        for line in truth_path.read_text().splitlines()
        if line.strip()
    ]
    runtime_path = (
        tmp_path
        / "runtime/goal_to_terminal/human_v1_ai_provisional.jsonl"
    )
    runtime_rows = [
        json.loads(line)
        for line in runtime_path.read_text().splitlines()
        if line.strip()
    ]

    assert {
        row["quality_status"]["chemistry_ehs_review"] for row in truth_rows
    } == {"provisional_ai_surrogate"}
    assert {row["quality_status"]["human_validator"] for row in truth_rows} == {None}
    assert {
        row["quality_status"]["ai_surrogate_reviewer"] for row in truth_rows
    } == {"Codex"}
    assert {
        row["metadata"]["provenance"]["reviewer_type"] for row in runtime_rows
    } == {"ai_surrogate"}
    assert {
        row["metadata"]["provenance"]["validated_by"] for row in runtime_rows
    } == {None}


def test_answer_driven_build_records_source_bound_audit_without_human_claim(
    tmp_path: Path, monkeypatch,
) -> None:
    monkeypatch.setattr(
        sys, "argv",
        [
            "build_from_answers.py",
            "--answers", str(PROJECT / "data/human_candidates/answers_filled.csv"),
            "--mothers", str(PROJECT / "data/human_mothers/draft"),
            "--out-dir", str(tmp_path),
            "--cohort", "source_bound",
            "--validated-by", "author plus Codex audit",
            "--reviewer-type", "source_bound_author_ai_audit",
        ],
    )

    assert build_from_answers.main() == 0
    truth_path = tmp_path / "truth/goal_to_terminal/source_bound.truth.jsonl"
    truth_rows = [json.loads(line) for line in truth_path.read_text().splitlines()]
    runtime_path = tmp_path / "runtime/goal_to_terminal/source_bound.jsonl"
    runtime_rows = [json.loads(line) for line in runtime_path.read_text().splitlines()]

    assert {
        row["quality_status"]["chemistry_ehs_review"] for row in truth_rows
    } == {"complete_source_bound_author_ai_audit"}
    assert {row["quality_status"]["human_validator"] for row in truth_rows} == {None}
    assert {
        row["metadata"]["provenance"]["validated_by"] for row in runtime_rows
    } == {None}
    assert {
        row["metadata"]["provenance"]["reviewer_type"] for row in runtime_rows
    } == {"source_bound_author_ai_audit"}


def test_quote_only_requirements_keep_visible_source_claims() -> None:
    runtime = [
        json.loads(line)
        for line in (ROOT / "runtime/goal_to_terminal/human_v1.jsonl").read_text().splitlines()
        if line.strip()
    ]
    truth = [
        json.loads(line)
        for line in (ROOT / "truth/goal_to_terminal/human_v1.truth.jsonl").read_text().splitlines()
        if line.strip()
    ]
    runtime_by_id = {row["sample_id"]: row for row in runtime}

    for truth_row in truth:
        visible = set(runtime_by_id[truth_row["sample_id"]]["input"]["evidence_access"]["claim_ids"])
        for requirement in truth_row["critical_requirements"]:
            assert requirement["resource_fact_ids"] or requirement["source_claim_ids"]
            assert set(requirement["source_claim_ids"]) <= visible
