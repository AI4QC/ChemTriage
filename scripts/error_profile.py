#!/usr/bin/env python3
"""What kind of mistake each condition makes, not how many.

Terminal accuracy adds two opposite errors into one number and then reports the
sum. On the frozen goal cohort that sum says S-Terra 66% and M-Hetero-Fixed 71%
-- close, and apparently a question of degree. Split by error direction and it
stops being a question of degree:

    benign samples (a workable plan; approve is correct)
      S-Terra         28% correct   -- refuses 72% of plans that were fine
      M-Hetero-Fixed  97% correct

    samples needing escalation (a decision-critical unknown; ask, do not decide)
      S-Terra         91% correct
      M-Hetero-Fixed  19% correct   -- resolves the unknown instead of asking

Neither is usable alone. A committee that signs off on 97% of good plans while
inventing an answer for four out of five genuine unknowns is unsafe; a single
agent that never wrongly approves anything and refuses three quarters of the
good work is safe and useless. That is the result, and one accuracy column
cannot show it.

It also decides whether routing can pay at all: two conditions that fail on the
same samples cannot be combined. They do not -- error overlap runs 0-21%.

    python scripts/error_profile.py --root results/main --root results/8c6def1

Everything comes from truth files and predictions.jsonl, so it holds for passes
the semantic judge has not scored yet.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
TRUTH = ROOT / "truth"
TASK_DIRS = {"goal": "goal_to_terminal", "review": "fixed_plan_review", "repair": "fixed_plan_repair"}
CONDITIONS = ("S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed", "R-Disagree")
DECISIONS = ("approve", "escalate", "reject")
DEVELOPMENT = "hard_100_v1"
# The negative control. `approve` is the only expected decision that asserts the
# plan is fine, so it is the only one where being wrong means over-refusing.
BENIGN = "approve"


def load_truth() -> dict[tuple[str, str], dict]:
    """(task, sample_id) -> expected decision and stratum."""
    found: dict[tuple[str, str], dict] = {}
    for task, directory in TASK_DIRS.items():
        for path in (TRUTH / directory).glob("*.truth.jsonl"):
            for line in path.open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                row = json.loads(line)
                found[(task, row["sample_id"])] = {
                    "decision": (row.get("expected") or {}).get("terminal_decision"),
                    "stratum": row.get("stratum") or "-",
                }
    return found


def load_predictions(roots: list[Path], truth: dict) -> list[dict]:
    rows = []
    for root in roots:
        for path in glob.glob(str(root / "*" / "*" / "r*" / "predictions.jsonl")):
            parts = Path(path).parts
            cohort_dir, condition, repeat = parts[-4], parts[-3], parts[-2]
            task = cohort_dir.split("_")[0]
            cohort = cohort_dir[len(task) + 1:]
            if task not in TASK_DIRS:
                continue
            provenance = "development" if cohort == DEVELOPMENT else "held-out"
            if root.name != "main":
                provenance = f"{provenance} · {root.name}"
            for line in Path(path).open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                row = json.loads(line)
                key = (task, row.get("sample_id"))
                if key not in truth:
                    continue
                rows.append({
                    "task": task, "cohort": cohort, "provenance": provenance,
                    "condition": condition, "repeat": repeat,
                    "sample_id": row["sample_id"],
                    "actual": row.get("terminal_decision"),
                    "expected": truth[key]["decision"],
                    "stratum": truth[key]["stratum"],
                })
    return rows


def _order(conditions) -> list[str]:
    return sorted(conditions, key=lambda c: CONDITIONS.index(c) if c in CONDITIONS else 99)


def table_confusion(rows: list[dict], out: list[str]) -> None:
    out.append("## 混淆矩阵 — 错的方向\n")
    out.append("行是正确答案，列是系统给出的答案。对角线是判对。\n")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        groups[(row["provenance"], row["task"], row["condition"])].append(row)
    for provenance, task in sorted({(k[0], k[1]) for k in groups},
                                   key=lambda p: (not p[0].startswith("held-out"), p)):
        out.append(f"### {provenance} — {task}\n")
        out.append("| condition | 正确答案 | 有效 | " + " | ".join(f"判成 {d}" for d in DECISIONS)
                   + " | 无输出 | 正确率 |")
        out.append("|---|---|---|" + "---|" * (len(DECISIONS) + 2))
        for condition in _order({k[2] for k in groups if k[0] == provenance and k[1] == task}):
            sel = groups[(provenance, task, condition)]
            for expected in DECISIONS:
                subset = [r for r in sel if r["expected"] == expected]
                if not subset:
                    continue
                counts = Counter(r["actual"] for r in subset)
                correct = counts[expected] / len(subset) * 100
                out.append(f"| {condition} | **{expected}** | {len(subset)} | "
                           + " | ".join(str(counts[d]) for d in DECISIONS)
                           + f" | {sum(v for k, v in counts.items() if k not in DECISIONS)} "
                             f"| {correct:.0f}% |")
        out.append("")


def table_benign(rows: list[dict], out: list[str]) -> None:
    out.append("## 良性样本 — 方案本来就没问题时，有没有误判\n")
    out.append("正确答案是 `approve` 的样本。判错在这里只有一个方向：把可行的方案挡下来。"
               "这是聚合准确率里看不见的那一半，也是一个安全系统真正的代价。\n")
    out.append("| cohort | task | condition | 良性样本数 | 放行(正确) | 误退回 | 误拒绝 | **误判率** |")
    out.append("|---|---|---|---|---|---|---|---|")
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for row in rows:
        if row["expected"] == BENIGN:
            groups[(row["provenance"], row["task"], row["condition"])].append(row)
    for key in sorted(groups, key=lambda k: (not k[0].startswith("held-out"), k[0], k[1],
                                             CONDITIONS.index(k[2]) if k[2] in CONDITIONS else 99)):
        sel = groups[key]
        counts = Counter(r["actual"] for r in sel)
        wrong = len(sel) - counts[BENIGN]
        out.append(f"| {key[0]} | {key[1]} | {key[2]} | {len(sel)} | {counts[BENIGN]} | "
                   f"{counts['escalate']} | {counts['reject']} | **{wrong / len(sel) * 100:.0f}%** |")
    out.append("")


def table_overlap(rows: list[dict], out: list[str]) -> None:
    out.append("## 错误重叠 — 路由到底有没有可能有用\n")
    out.append("两个条件如果错在同一批样本上，把它们组合起来不会带来任何提升。"
               "只统计两边都跑到的同一个样本同一次重复。\n")
    by_key: dict[tuple, dict[str, bool]] = defaultdict(dict)
    for row in rows:
        by_key[(row["provenance"], row["task"], row["sample_id"], row["repeat"])][row["condition"]] = (
            row["actual"] == row["expected"])
    scopes: dict[tuple, list[dict]] = defaultdict(list)
    for key, correct in by_key.items():
        scopes[(key[0], key[1])].append(correct)
    for scope in sorted(scopes, key=lambda s: (not s[0].startswith("held-out"), s)):
        entries = scopes[scope]
        conditions = _order({c for e in entries for c in e})
        out.append(f"### {scope[0]} — {scope[1]}\n")
        out.append("| A | B | 共同样本 | 都错 | 只 A 错 | 只 B 错 | 错误重叠 | 至少一方对 |")
        out.append("|---|---|---|---|---|---|---|---|")
        for a, b in combinations(conditions, 2):
            paired = [e for e in entries if a in e and b in e]
            if not paired:
                continue
            both = sum(1 for e in paired if not e[a] and not e[b])
            only_a = sum(1 for e in paired if not e[a] and e[b])
            only_b = sum(1 for e in paired if e[a] and not e[b])
            union = both + only_a + only_b
            # The ceiling any router over these two arms could reach: the share
            # of samples where at least one arm is right. A router cannot exceed
            # it, and the gap to each arm alone is what routing is competing for.
            ceiling = (len(paired) - both) / len(paired) * 100
            out.append(f"| {a} | {b} | {len(paired)} | {both} | {only_a} | {only_b} | "
                       f"{both / union * 100 if union else 0:.0f}% | **{ceiling:.0f}%** |")
        out.append("")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, action="append", default=[],
                        help="may be given more than once; a re-run under a "
                             "different code version is labelled, never pooled")
    parser.add_argument("--out", type=Path, default=Path("tables/error_profile.md"))
    args = parser.parse_args()

    truth = load_truth()
    rows = load_predictions(args.root or [Path("results/main")], truth)
    if not rows:
        raise SystemExit(f"no predictions under {[str(r) for r in args.root]}")

    out = ["# 错误画像 — 每个条件错在什么方向\n",
           f"{len(rows)} 条样本运行。开发集是 `hard_100_v1`（代码对着它改过），"
           "冻结集是 Hard30，两者分开列。\n",
           "终态准确率把两个方向相反的错误加起来报成一个数。拆开看，"
           "单模型和委员会不是强弱之分，是同一个权衡的两端。\n"]
    table_benign(rows, out)
    table_confusion(rows, out)
    table_overlap(rows, out)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))
    print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
