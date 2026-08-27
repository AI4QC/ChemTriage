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
    # main 的关卡收紧后（84b2d9c：11 份母本 / 33 条样本，三类各 11 条），
    # 五份母本被挡下：枢轴量没有单位、目标指代没绑定、缺变体正文。
    # 分支写这个测试时关卡还没收紧，48 是收紧前的数。
    assert len(rows) == 33
    assert {
        row["quality_status"]["chemistry_ehs_review"] for row in rows
    } == {"complete_with_scope_limits"}
    assert {row["quality_status"]["api_tested"] for row in rows} == {False}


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
