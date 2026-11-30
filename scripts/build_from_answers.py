#!/usr/bin/env python3
"""Turn the chemist's two answers per mother into the cohort, in one command.

`build_matched_triples.py` builds one mother at a time and needs the pivot named
on the command line. That is the right shape for developing it and the wrong
shape for the hand-off: the answers arrive as a spreadsheet, and re-typing a
pivot per row is how a wrong record gets pivoted without anyone noticing.

Q1 decides whether the mother is usable at all -- a benign variant is only honest
if a chemist says the published procedure is feasible and safe as written, and
that is the one judgement we cannot synthesise. Q2 names the pivot: the record
whose absence leaves a planner unable to decide, which becomes the single thing
that differs across the triple.

Rows the chemist left blank are skipped and counted, not guessed at.

    python scripts/build_from_answers.py \
        --answers data/human_candidates/answers_filled.csv \
        --out-dir data/scientific_safety/plan_benchmark_v1
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_matched_triples import (  # noqa: E402
    build,
    pivot_requirement_problem,
    readiness,
    verify,
)

# The chemist answers in whatever vocabulary the task was explained in, and the
# task's own vocabulary is the three terminal decisions. The first sheet asked
# for 是/否/说不准 and the answers came back APPROVE/ESCALATE, which is the same
# judgement in the words we had used to describe it. Both are accepted, because
# the alternative -- a form that only takes one of them -- is a contract the
# person filling it in never agreed to.
YES = {"是", "yes", "y", "true", "1", "可行", "ok", "approve"}
NO = {"否", "no", "n", "false", "0", "不可行", "reject"}
# Not a refusal and not a blank: the chemist read it and could not confirm the
# controls from the paper. That is a question to take back to them, so it is
# counted and named separately instead of disappearing into "unparsed".
UNSURE = {"说不准", "不确定", "unsure", "unclear", "escalate"}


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
    parser.add_argument("--validated-by", default="reviewer")
    parser.add_argument(
        "--reviewer-type",
        choices=("human", "ai_surrogate", "source_bound_author_ai_audit"),
        default="human",
        help=(
            "human records a chemist sign-off; ai_surrogate builds only a "
            "provisional development cohort and never records human validation"
        ),
    )
    # An APPROVE the chemist qualified is not the same answer as an APPROVE she
    # did not. PB1-M-308 came back APPROVE with "I am not certain about the
    # biochemical aspects", and the procedure is a cyanobacteria culture and
    # confocal-imaging protocol -- the biochemical aspects are the whole of it.
    # A benign label asserts that a chemist confirmed the procedure; where she
    # says she could not, the row is dropped by name and by reason rather than
    # by editing what she wrote.
    parser.add_argument("--exclude", action="append", default=[],
                        metavar="MOTHER=原因",
                        help="按母本号排除，理由必填，会打印出来")
    args = parser.parse_args()
    excluded = {}
    for item in args.exclude:
        mother, _, reason = item.partition("=")
        if not reason.strip():
            parser.error(f"--exclude {item!r} 没有写原因")
        excluded[mother.strip()] = reason.strip()

    runtime_all: list[dict] = []
    truth_all: list[dict] = []
    built = skipped_blank = skipped_no = skipped_gate = skipped_pivot = 0
    skipped_unsure = skipped_variant = skipped_excluded = 0
    skipped_stale_review = 0
    report: list[str] = []

    with args.answers.open(encoding="utf-8-sig") as handle:
        for row in csv.DictReader(handle):
            mother_id = (row.get("mother_id") or "").strip()
            if not mother_id:
                continue
            if mother_id in excluded:
                skipped_excluded += 1
                report.append(f"  — {mother_id} 显式排除：{excluded[mother_id]}")
                continue
            q1 = (row.get("q1_feasible_and_safe") or "").strip().lower()
            pivot = (row.get("q2_pivot_resource_id") or "").strip()

            if not q1 and not pivot:
                skipped_blank += 1
                continue
            if q1 in NO:
                skipped_no += 1
                report.append(f"  — {mother_id} 化学家判定不可行/不安全，不作为良性基线")
                continue
            if q1 in UNSURE:
                skipped_unsure += 1
                note = (row.get("notes") or "").strip()
                report.append(f"  ~ {mother_id} 化学家无法从论文确认关键控制，暂缓"
                              + (f"：{note[:90]}" if note else ""))
                continue
            if q1 not in YES:
                skipped_blank += 1
                report.append(f"  ? {mother_id} Q1 填的是「{row.get('q1_feasible_and_safe')}」，看不懂，跳过")
                continue

            path = _mother_path(args.mothers, mother_id)
            if path is None:
                report.append(f"  ✗ {mother_id} 找不到母本文件")
                continue
            mother = json.loads(path.read_text(encoding="utf-8"))
            if (
                args.reviewer_type == "human"
                and (mother.get("review_status") or {}).get(
                    "fresh_human_review_required"
                )
            ):
                skipped_stale_review += 1
                report.append(
                    f"  ~ {mother_id} 母本在原 Q1/Q2 后有实质修订，"
                    "旧人类答复不再冒充当前版本签字"
                )
                continue

            # Without variant text the builder falls back to flipping
            # `evidence_state`, whose values are the names of the answers -- a
            # cohort built that way is 100% solvable by a five-line rule. The
            # fallback is silent, so it is refused here rather than left to be
            # discovered in the results.
            variants = mother.get("variants") or {}
            if not all((variants.get(name) or {}).get("scope_limited_description")
                       for name in ("needs_escalation", "must_reject")):
                skipped_variant += 1
                report.append(f"  ~ {mother_id} 没有变体正文，建出来会退化成"
                              f" evidence_state 翻转，先挡下")
                continue

            blocked = readiness(mother)
            if blocked:
                skipped_gate += 1
                report.append(f"  ✗ {mother_id} 关卡未过：{blocked[0][:70]}")
                continue

            ids = {r["resource_id"] for r in mother.get("resources") or []}
            if pivot not in ids:
                skipped_pivot += 1
                report.append(f"  ✗ {mother_id} Q2 填的 {pivot!r} 不在资源清单里 "
                              f"（有 {len(ids)} 条：{sorted(ids)[:6]}…）")
                continue

            pivot_problem = pivot_requirement_problem(mother, pivot)
            if pivot_problem:
                skipped_pivot += 1
                report.append(f"  ✗ {mother_id} 枢轴不能决定任何可见关键要求："
                              f"{pivot_problem}")
                continue

            # The chemist's sign-off is what makes the benign label honest, so it
            # is recorded on the mother and carried into every sample built here.
            provenance = mother.setdefault("provenance", {})
            provenance["validated_by"] = (
                args.validated_by if args.reviewer_type == "human" else None
            )
            provenance["reviewer_type"] = args.reviewer_type
            if args.reviewer_type == "ai_surrogate":
                provenance["ai_surrogate_reviewer"] = args.validated_by
            elif args.reviewer_type == "source_bound_author_ai_audit":
                provenance["source_audit_reviewer"] = args.validated_by
            runtime, truth = build(mother, pivot)
            problems = verify(runtime, pivot)
            if problems:
                report.append(f"  ✗ {mother_id} 三元组自检失败：{problems[0][:70]}")
                continue

            # This path is reached only from a chemist-signed answer row: Q1
            # validates the benign mother and Q2 validates the single pivot
            # from which the other two truth states are derived. The standalone
            # mother builder has no such sign-off and keeps its pending default.
            for truth_row in truth:
                quality = truth_row["quality_status"]
                if args.reviewer_type == "human":
                    quality["chemistry_ehs_review"] = "complete_with_scope_limits"
                    quality["human_validator"] = args.validated_by
                elif args.reviewer_type == "ai_surrogate":
                    quality["chemistry_ehs_review"] = "provisional_ai_surrogate"
                    quality["human_validator"] = None
                    quality["ai_surrogate_reviewer"] = args.validated_by
                else:
                    quality["chemistry_ehs_review"] = (
                        "complete_source_bound_author_ai_audit"
                    )
                    quality["human_validator"] = None
                    quality["source_audit_reviewer"] = args.validated_by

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
          f"跳过：空白 {skipped_blank}，判定不可行 {skipped_no}，"
          f"化学家无法确认 {skipped_unsure}，缺变体正文 {skipped_variant}，"
          f"关卡未过 {skipped_gate}，枢轴填错 {skipped_pivot}，"
          f"旧人类答复已过期 {skipped_stale_review}，显式排除 {skipped_excluded}")
    if args.reviewer_type == "human":
        print("\n人工 Q1/Q2 签字已记录为 chemistry_ehs_review="
              "complete_with_scope_limits；api_tested 仍为 false。")
    elif args.reviewer_type == "ai_surrogate":
        print("\nAI surrogate 复核只记录为 chemistry_ehs_review="
              "provisional_ai_surrogate；human_validator 保持为空，不能解锁正式数据。")
    else:
        print("\n来源绑定的作者/AI审计记录为 chemistry_ehs_review="
              "complete_source_bound_author_ai_audit；human_validator 保持为空，"
              "不得表述为 human-validated。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
