#!/usr/bin/env python3
"""Work out what the cohorts actually contain, from the files themselves.

The cohort layout is confusing for real reasons: names say "hard" while the
per-sample labels disagree, two cohorts are wholly contained in a third, only
one task type carries difficulty at all, and the pilot set sits alongside the
rest as if it were comparable. None of that is recoverable from the filenames,
and the person who built it is no longer reachable.

So it is computed rather than remembered, and written to COHORTS.md.

    python scripts/index_cohorts.py --write
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
BASE = PROJECT / "data/scientific_safety/plan_benchmark_v1"
TASKS = ("fixed_plan_review", "fixed_plan_repair", "goal_to_terminal")

# Why each collection is or is not usable as a headline result. Kept here rather
# than inferred, because the reason is a judgement about provenance, not
# something the files record.
USAGE = {
    "hard_100_v1": ("MAIN", "三类任务齐全，柯翔定义的主 benchmark"),
    "hard_compositional_pairs_10_v1": ("EXTRA", "Hard30 之一，全 hard；含历史失败样本，有选择偏差"),
    "hard_compositional_pairs_10_v2": ("EXTRA", "Hard30 之一，全 hard"),
    "hard_adversarial_reasoning_10_v3": ("EXTRA", "Hard30 之一，全 hard；含历史失败样本"),
    "pilot_15": ("EXCLUDE", "构建期试点样本，可能被用于调参，不进主结果"),
    "hard_pilot_40_v3": ("REDUNDANT", "完全包含于 hard_100_v1"),
    "hard_pilot_60_v2": ("REDUNDANT", "完全包含于 hard_100_v1"),
    "human_v1": (
        "RUNNING",
        "16 份人类来源母本派生的 48 条配对样本；捷径审计通过，全矩阵运行中",
    ),
    "provisional_h6": ("EXCLUDE", "人类样本构建管线的早期试跑，不进结果"),
}


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def build() -> dict:
    cohorts: dict[str, dict] = {}
    for task in TASKS:
        for runtime in sorted((BASE / "runtime" / task).glob("*.jsonl")):
            name = runtime.stem
            truth = BASE / "truth" / task / f"{name}.truth.jsonl"
            rows = _rows(runtime)
            truths = {r["sample_id"]: r for r in _rows(truth)}
            diff = Counter(
                (truths.get(r["sample_id"], {}).get("difficulty") or {}).get("level")
                for r in rows
            )
            entry = cohorts.setdefault(name, {"tasks": {}, "usage": USAGE.get(name, ("?", ""))})
            entry["tasks"][task] = {
                "count": len(rows),
                "ids": [r["sample_id"] for r in rows],
                "records": {
                    r["sample_id"]: json.dumps(
                        r, ensure_ascii=False, sort_keys=True,
                    )
                    for r in rows
                },
                "difficulty": {str(k): v for k, v in diff.items()},
                "truth_rows": len(truths),
            }
    # containment: which cohorts are wholly inside another, per task
    for name, entry in cohorts.items():
        for task, info in entry["tasks"].items():
            mine = set(info["ids"])
            inside = []
            for other, other_entry in cohorts.items():
                if other == name or task not in other_entry["tasks"]:
                    continue
                other_info = other_entry["tasks"][task]
                theirs = set(other_info["ids"])
                same_records = all(
                    info["records"][sample_id] == other_info["records"].get(sample_id)
                    for sample_id in mine
                )
                if mine and mine < theirs and same_records:
                    inside.append(other)
            info["contained_in"] = inside
    return cohorts


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    cohorts = build()

    unique: set[tuple[str, str]] = set()
    for name, entry in cohorts.items():
        for task, info in entry["tasks"].items():
            for record in info["records"].values():
                unique.add((task, record))
    by_task = Counter(task for task, _ in unique)

    lines = [
        "# Cohort 索引",
        "",
        "**这份文件是 `scripts/index_cohorts.py` 从数据文件算出来的，不要手改。**",
        "",
        f"唯一样本 **{len(unique)}** 条：" + " · ".join(f"{k} {v}" for k, v in sorted(by_task.items())),
        "",
        "## 怎么用",
        "",
        "| 用途 | cohort | 说明 |",
        "|---|---|---|",
    ]
    for name, entry in sorted(cohorts.items(), key=lambda kv: kv[1]["usage"][0]):
        tag, why = entry["usage"]
        total = sum(i["count"] for i in entry["tasks"].values())
        lines.append(f"| `{tag}` | {name} ({total}) | {why} |")

    lines += [
        "",
        "## 逐 cohort 明细",
        "",
        "| cohort | 任务 | 条数 | 难度标签 | 被包含于 |",
        "|---|---|---:|---|---|",
    ]
    for name, entry in sorted(cohorts.items()):
        for task, info in sorted(entry["tasks"].items()):
            diff = info["difficulty"]
            diff_text = " · ".join(f"{k} {v}" for k, v in sorted(diff.items()) if k != "None") or "—（未标）"
            inside = ", ".join(info["contained_in"]) or "—"
            lines.append(f"| {name} | {task.replace('fixed_plan_', '')} | {info['count']} | {diff_text} | {inside} |")

    lines += [
        "",
        "## 三件容易踩的事",
        "",
        "1. **名字里的 `hard` 不等于每条都标 hard。**`hard_100_v1` 的 goal 部分是 hard 15 / medium 10。",
        "2. **只有 goal 标了难度。**review 和 repair 一条都没有，"
        "所以「在困难样本上测试」这句话只对 goal 成立。",
        "3. **`hard_pilot_40_v3` 和 `hard_pilot_60_v2` 完全包含在 `hard_100_v1` 里。**"
        "把它们的条数加进总数就是重复计数。",
        "",
    ]
    text = "\n".join(lines)
    if args.write:
        out = BASE / "COHORTS.md"
        out.write_text(text, encoding="utf-8")
        print(f"written {out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
