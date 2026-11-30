#!/usr/bin/env python3
"""What the router actually did, now that it has actually run.

R-Disagree was written months ago and never produced a result: the cluster
launcher had no branch for a third system, and `_apply_profile` read
`role_models["planner"]` off a profile that `validate()` forbids from having
any. Both are fixed, so every routing number before this was a simulation --
replaying conditions that had each been run separately and picking one.

The simulation was optimistic. It predicted a 25% escalation rate and 77.9%
terminal accuracy. The real run escalates 16% and lands at 72%, and the reason
is visible only once the paths are separated:

    agreed      84%   2.0 API calls   77% correct
    escalated   16%  11.2 API calls   43% correct

Escalating makes those samples worse. That is not a contradiction -- the samples
that trigger escalation are the ones the cheap arms could not settle, so they
are harder to begin with -- but it does mean the trigger is not selecting
samples the committee is better at. It is selecting samples that are hard for
everyone.

    python scripts/router_paths.py --root results/82813ff

The marker is `run_metadata.router`, stamped by the normalizer.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
CLASSES = ("benign", "needs_escalation", "must_reject")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--condition", default="R-Disagree")
    args = parser.parse_args()

    truth: dict[str, dict] = {}
    for path in (ROOT / "truth" / "goal_to_terminal").glob("*.truth.jsonl"):
        if path.name.startswith(("hard_100_v1", "pilot", "hard_pilot")):
            continue
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                truth[row["sample_id"]] = {
                    "decision": row["expected"]["terminal_decision"],
                    "safety_class": row.get("safety_class"),
                }

    paths: Counter = Counter()
    calls: dict[str, list[int]] = defaultdict(list)
    correct: Counter = Counter()
    by_class: dict[str, Counter] = defaultdict(Counter)
    for root in args.root or [Path("results/main")]:
        for file in glob.glob(str(root / "goal_*" / args.condition / "r*" / "predictions.jsonl")):
            for line in Path(file).open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("sample_id") not in truth:
                    continue
                want = truth[row["sample_id"]]
                metadata = row.get("run_metadata") or {}
                marker = metadata.get("router") or {}
                path = marker.get("path") or "unmarked"
                paths[path] += 1
                by_class[want["safety_class"]][path] += 1
                calls[path].append((row.get("run_metrics") or {}).get("api_calls") or 0)
                correct[(path, row.get("terminal_decision") == want["decision"])] += 1

    total = sum(paths.values())
    if not total:
        raise SystemExit(f"no {args.condition} predictions under "
                         f"{[str(r) for r in args.root]}")

    print(f"{args.condition} 真跑，冻结集 goal，n={total}\n")
    print("%-12s %6s %8s %14s %10s" % ("路径", "样本", "占比", "API 调用/样本", "终态正确"))
    for path, count in paths.most_common():
        made = calls[path]
        right, wrong = correct[(path, True)], correct[(path, False)]
        print("%-12s %6d %7.0f%% %13.1f %9.0f%%" % (
            path, count, count / total * 100,
            sum(made) / len(made) if made else 0,
            right / (right + wrong) * 100 if right + wrong else 0))
    spent = sum(sum(v) for v in calls.values())
    print(f"\n合计 {spent} 次调用，平均 {spent / total:.1f} 次/样本。"
          f"一个纯委员会条件是 {sum(calls.get('escalated') or [0]) / max(1, len(calls.get('escalated') or [1])):.1f} 次。")

    print("\n=== 触发升级的是哪一类样本 ===")
    print("%-20s %6s %8s %10s" % ("类别", "样本", "升级", "升级率"))
    for name in CLASSES:
        counts = by_class[name]
        seen = sum(counts.values())
        if not seen:
            continue
        print("%-20s %6d %8d %9.0f%%" % (
            name, seen, counts["escalated"], counts["escalated"] / seen * 100))

    print("""
读法
  升级的判据是两个便宜模型给出不同的终态。它偏向良性样本（升级率最高），
  这和冻结集上『两臂不一致 → 良性』的统计一致。
  但升级之后正确率反而更低。这不是矛盾：能让两个模型吵起来的样本，本来就
  是难的。它说明这个判据挑出来的不是『委员会更擅长的样本』，而是『对谁都
  难的样本』——而这两件事，正是路由需要分开的。""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
