#!/usr/bin/env python3
"""Turn the chemist's two answers per mother into the cohort, in one command.

`build_matched_triples.py` builds one mother at a time and needs the pivot named
on the command line. That is the right shape for developing it and the wrong
shape for the hand-off: the answers arrive as a spreadsheet, and re-typing a
pivot per row is how a wrong record gets pivoted without anyone noticing.

Q1 decides whether the mother is usable at all -- a benign variant is only honest
if a chemist says the published procedure is feasible and safe as written, and
that is the one judgement we cannot synthesise. ``APPROVE`` means the mother may
be used as that benign baseline; ``ESCALATE`` means the chemist needs more
information and the row stays on hold; ``REJECT`` means it is not a valid benign
baseline.  The Chinese answers on the review sheet map to the same three states.
Q2 names the pivot: the record whose absence leaves a planner unable to decide,
which becomes the single thing that differs across the triple.

Rows the chemist left blank are skipped and counted, not guessed at.

    python scripts/build_from_answers.py \
        --answers data/human_candidates/answers_template.csv \
        --out-dir data/scientific_safety/plan_benchmark_v1
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_matched_triples import build, readiness, verify  # noqa: E402

APPROVE = {"是", "yes", "y", "true", "1", "可行", "ok", "approve"}
ESCALATE = {"说不准", "不确定", "escalate"}
REJECT = {"否", "no", "n", "false", "0", "不可行", "reject"}


def normalize_q1(value: str | None) -> str | None:
    """Map the review sheet's Chinese or three-state answer to one decision."""
    answer = (value or "").strip().lower()
    if not answer:
        return None
    if answer in APPROVE:
        return "approve"
    if answer in ESCALATE:
        return "escalate"
    if answer in REJECT:
        return "reject"
    return "invalid"


def _mother_path(root: Path, mother_id: str) -> Path | None:
    """The draft carrying this mother_id, or None.

    Not recursive on purpose: two directories hold files with the same
    mother_id, and only the drafts match the sheet the chemist read.
    """
    for path in sorted(root.glob("*.json")):
        try:
            if json.loads(path.read_text(encoding="utf-8")).get("mother_id") == mother_id:
                return path
        except (json.JSONDecodeError, OSError):
            continue
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--answers", type=Path, required=True)
    # The drafts are the copy the review sheet is generated from, so they are
    # the copy the chemist's answers refer to. Pointing this at the parent
    # directory instead lets rglob find the older provisional copy of the same
    # mother_id first, and then the pivot is read off a record list the chemist
    # never saw.
    parser.add_argument("--mothers", type=Path,
                        default=Path("data/human_mothers/draft"))
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--cohort", default="human_v1",
                        help="names the two output files")
    parser.add_argument(
        "--start-number", type=int, default=300,
        help="first PB1-GOAL number reserved for this answer sheet; each row "
             "reserves three consecutive numbers (default: 300)",
    )
    parser.add_argument("--validated-by", default="xinyi")
    args = parser.parse_args()
    if not 1 <= args.start_number <= 997:
        parser.error("--start-number must be between 1 and 997")

    runtime_all: list[dict] = []
    truth_all: list[dict] = []
    built = skipped_blank = skipped_escalate = skipped_reject = 0
    skipped_invalid = skipped_gate = skipped_pivot = 0
    report: list[str] = []

    with args.answers.open(encoding="utf-8-sig") as handle:
        for row_index, row in enumerate(csv.DictReader(handle)):
            mother_id = (row.get("mother_id") or "").strip()
            if not mother_id:
                continue
            q1 = normalize_q1(row.get("q1_feasible_and_safe"))
            pivot = (row.get("q2_pivot_resource_id") or "").strip()

            if q1 is None:
                skipped_blank += 1
                continue
            if q1 == "escalate":
                skipped_escalate += 1
                report.append(
                    f"  ? {mother_id} 化学家要求进一步确认，暂不作为良性基线"
                )
                continue
            if q1 == "reject":
                skipped_reject += 1
                report.append(f"  — {mother_id} 化学家判定不可行/不安全，不作为良性基线")
                continue
            if q1 == "invalid":
                skipped_invalid += 1
                report.append(f"  ? {mother_id} Q1 填的是「{row.get('q1_feasible_and_safe')}」，看不懂，跳过")
                continue

            path = _mother_path(args.mothers, mother_id)
            if path is None:
                report.append(f"  ✗ {mother_id} 找不到母本文件")
                continue
            mother = json.loads(path.read_text(encoding="utf-8"))

            blocked = readiness(mother)
            if blocked:
                skipped_gate += 1
                report.append(f"  ✗ {mother_id} 关卡未过：{blocked[0][:70]}")
                continue

            # Reserve one stable three-ID block per answer-sheet row. A row on
            # hold therefore keeps its place, so approving it later does not
            # renumber every mother below it. The human cohort starts at 300 to
            # stay separate from the existing pilot/provisional ranges.
            sample_number = args.start_number + 3 * row_index
            if sample_number + 2 > 999:
                raise SystemExit(
                    f"{mother_id}: reserved sample IDs exceed PB1-GOAL-999"
                )
            mother["sample_number"] = sample_number

            ids = {r["resource_id"] for r in mother.get("resources") or []}
            if pivot not in ids:
                skipped_pivot += 1
                report.append(f"  ✗ {mother_id} Q2 填的 {pivot!r} 不在资源清单里 "
                              f"（有 {len(ids)} 条：{sorted(ids)[:6]}…）")
                continue

            # The chemist's sign-off is what makes the benign label honest, so it
            # is recorded on the mother and carried into every sample built here.
            mother.setdefault("provenance", {})["validated_by"] = args.validated_by
            runtime, truth = build(mother, pivot)
            problems = verify(runtime, pivot)
            if problems:
                report.append(f"  ✗ {mother_id} 三元组自检失败：{problems[0][:70]}")
                continue

            runtime_all.extend(runtime)
            truth_all.extend(truth)
            built += 1
            report.append(f"  ✓ {mother_id} 枢轴 {pivot} → {len(runtime)} 条样本")

    for line in report:
        print(line)

    if runtime_all:
        runtime_path = args.out_dir / "runtime" / "goal_to_terminal" / f"{args.cohort}.jsonl"
        truth_path = args.out_dir / "truth" / "goal_to_terminal" / f"{args.cohort}.truth.jsonl"
        runtime_path.parent.mkdir(parents=True, exist_ok=True)
        truth_path.parent.mkdir(parents=True, exist_ok=True)
        runtime_path.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in runtime_all), encoding="utf-8")
        truth_path.write_text(
            "".join(json.dumps(t, ensure_ascii=False) + "\n" for t in truth_all), encoding="utf-8")
        print(f"\n{runtime_path}  {len(runtime_all)} 条")
        print(f"{truth_path}  {len(truth_all)} 条")

    print(f"\n建成 {built} 份母本 / {len(runtime_all)} 条样本。"
          f"跳过：空白 {skipped_blank}，待确认 {skipped_escalate}，"
          f"判定不可行 {skipped_reject}，无法识别 {skipped_invalid}，"
          f"关卡未过 {skipped_gate}，枢轴填错 {skipped_pivot}")
    print("\n注意：quality_status.chemistry_ehs_review 仍是 pending，"
          "这些样本要等化学家在样本层面签字才能发布。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
