#!/usr/bin/env python3
"""Everything that has to hold before this dataset goes anywhere.

`verify_dataset_map.py` asserts the structural claims DATASET.md makes -- group
sizes, disjointness, the mother overlap. This is the other half: that every
record validates against its schema, that runtime and truth agree on which
samples exist, that no result file scores a sample the dataset does not contain,
and that redistributable content says under what licence.

Each check exists because its absence already cost something:

  schema      writing `safety_class` into truth silently invalidated all 275
              existing records against truth.schema.json, and nothing caught it
              because the structural verifier does not validate.
  pairing     a generated cohort had truth rows whose runtime rows were dropped
              by a readiness gate, so a run scored 12 samples out of 36.
  orphans     re-running under a new id scheme left predictions keyed to sample
              ids that no longer existed.
  licence     a human-sourced benchmark that cannot say where a procedure came
              from and whether it may be redistributed is not usable by anyone.

    python scripts/audit_dataset.py
"""

from __future__ import annotations

import argparse
import glob
import json
import tempfile
import sys
import subprocess
from collections import defaultdict
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
TASKS = {"goal_to_terminal": "goal", "fixed_plan_review": "review",
         "fixed_plan_repair": "repair"}
CLASS_OF = {"approve": "benign", "escalate": "needs_escalation", "reject": "must_reject"}


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8-sig") if line.strip()]


def conflicting_duplicate_ids(
    records: dict[tuple[str, str], list[tuple[Path, dict[str, Any]]]],
) -> list[tuple[tuple[str, str], list[Path]]]:
    """Return IDs reused by different records, while allowing exact views."""
    conflicts = []
    for key, copies in records.items():
        if len(copies) < 2:
            continue
        payloads = {
            json.dumps(row, ensure_ascii=False, sort_keys=True)
            for _, row in copies
        }
        if len(payloads) > 1:
            conflicts.append((key, [path for path, _ in copies]))
    return conflicts


def review_sheet_in_sync() -> str | None:
    """The chemist's sheet must be the drafts she will actually unblock.

    The sheet is generated from `data/human_mothers/draft`, and the answers name
    resources by number. When the drafts were re-extracted at 9268183 the
    numbering moved -- PB1-M-H201's `R03` went from the starting material to a
    cold well -- while the committed sheet still showed the old numbering. An
    answer of "R03" would then have pivoted the sample on the wrong record, and
    nothing would have complained. Regenerating and comparing is the only check
    that catches it, because both files are individually well-formed.
    """
    sheet = Path("data/human_candidates/review_sheet.md")
    drafts = Path("data/human_mothers/draft")
    if not sheet.exists() or not drafts.exists():
        return None
    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / "review_sheet.md"
        fresh_answers = Path(tmp) / "answers_template.csv"
        run = subprocess.run(
            [sys.executable, "scripts/build_review_sheet.py",
             "--drafts", str(drafts), "--out", str(fresh),
             "--answers", str(fresh_answers)],
            capture_output=True, text=True)
        if run.returncode:
            return f"审核表无法重新生成：{run.stderr.strip()[:120]}"
        if fresh.read_text(encoding="utf-8") != sheet.read_text(encoding="utf-8"):
            return ("审核表和母本草稿不同步——化学家看到的编号不是构造脚本会读的编号。"
                    "跑 scripts/build_review_sheet.py 重新生成")
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, action="append", default=[],
                        help="result trees to check for orphaned predictions")
    args = parser.parse_args()

    problems: list[str] = []
    notes: list[str] = []
    schemas = {name: json.loads((ROOT / "schema" / f"{name}.schema.json").read_text(encoding="utf-8"))
               for name in ("runtime", "truth")}

    truth_ids: dict[str, set[str]] = defaultdict(set)
    runtime_ids: dict[str, set[str]] = defaultdict(set)
    truth_records: dict[tuple[str, str], list[tuple[Path, dict[str, Any]]]] = defaultdict(list)
    runtime_records: dict[tuple[str, str], list[tuple[Path, dict[str, Any]]]] = defaultdict(list)
    counts = {"truth": 0, "runtime": 0, "schema failures": 0}

    for directory in TASKS:
        for path in (ROOT / "truth" / directory).glob("*.truth.jsonl"):
            cohort = path.name[: -len(".truth.jsonl")]
            validator = Draft202012Validator(schemas["truth"])
            for row in read(path):
                counts["truth"] += 1
                truth_ids[cohort].add(row["sample_id"])
                truth_records[(directory, row["sample_id"])].append((path, row))
                if list(validator.iter_errors(row)):
                    counts["schema failures"] += 1
                    problems.append(f"truth {cohort}/{row['sample_id']} 不过 schema")
                want = CLASS_OF.get((row.get("expected") or {}).get("terminal_decision"))
                if row.get("safety_class") and row["safety_class"] != want:
                    problems.append(
                        f"{row['sample_id']}: safety_class={row['safety_class']!r} "
                        f"但终态是 {(row.get('expected') or {}).get('terminal_decision')!r}")
        for path in (ROOT / "runtime" / directory).glob("*.jsonl"):
            cohort = path.name[: -len(".jsonl")]
            validator = Draft202012Validator(schemas["runtime"])
            for row in read(path):
                counts["runtime"] += 1
                runtime_ids[cohort].add(row["sample_id"])
                runtime_records[(directory, row["sample_id"])].append((path, row))
                if list(validator.iter_errors(row)):
                    counts["schema failures"] += 1
                    problems.append(f"runtime {cohort}/{row['sample_id']} 不过 schema")
                provenance = (row.get("metadata") or {}).get("provenance")
                if provenance and not provenance.get("license"):
                    problems.append(f"{row['sample_id']}: 有出处但没写许可证")

    for cohort in sorted(set(truth_ids) | set(runtime_ids)):
        only_truth = truth_ids[cohort] - runtime_ids[cohort]
        only_runtime = runtime_ids[cohort] - truth_ids[cohort]
        if only_truth:
            problems.append(f"{cohort}: {len(only_truth)} 条只有真值没有题目 "
                            f"{sorted(only_truth)[:3]}")
        if only_runtime:
            problems.append(f"{cohort}: {len(only_runtime)} 条只有题目没有真值 "
                            f"{sorted(only_runtime)[:3]}")

    for label, records in (("truth", truth_records), ("runtime", runtime_records)):
        for (task, sample_id), paths in conflicting_duplicate_ids(records):
            locations = [str(path.relative_to(ROOT)) for path in paths]
            problems.append(
                f"{label} {task}/{sample_id} 在多个 cohort 内容不同：{locations}"
            )

    known = set().union(*truth_ids.values()) if truth_ids else set()
    for root in args.results or [Path("results/main")]:
        orphans: set[str] = set()
        scored = 0
        for path in glob.glob(str(root / "*" / "*" / "r*" / "predictions.jsonl")):
            for row in read(Path(path)):
                scored += 1
                if row.get("sample_id") not in known:
                    orphans.add(row.get("sample_id"))
        if orphans:
            problems.append(f"{root}: {len(orphans)} 个预测指向数据集里没有的样本 "
                            f"{sorted(orphans)[:3]}")
        notes.append(f"{root}: {scored} 条预测，孤儿 {len(orphans)}")

    licensed = sum(1 for directory in TASKS
                   for path in (ROOT / "runtime" / directory).glob("*.jsonl")
                   for row in read(path)
                   if ((row.get("metadata") or {}).get("provenance") or {}).get("license"))

    print(f"真值 {counts['truth']} 条，题目 {counts['runtime']} 条，"
          f"schema 失败 {counts['schema failures']} 条")
    print(f"带出处和许可证的样本：{licensed} 条")
    drift = review_sheet_in_sync()
    if drift:
        problems.append(drift)
    elif Path("data/human_candidates/review_sheet.md").exists():
        notes.append("审核表与母本草稿同步")
    for line in notes:
        print(f"  {line}")
    if problems:
        print(f"\n{len(problems)} 个问题：")
        for line in problems[:20]:
            print(f"  FAIL {line}")
        if len(problems) > 20:
            print(f"  … 另有 {len(problems) - 20} 个")
        return 1
    print("\nok — schema、配对、孤儿、许可证四项全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
