#!/usr/bin/env python3
"""Honour the one verdict that transfers, and see whether that is worth anything.

`verdict_reliability.py` found that `reject` is the only verdict whose
reliability survives the move to unseen chemistry -- 84.3% on the frozen cohort
and 84.5% on the human one, while `approve` falls 52.7 points. The rule that
follows is the simplest one that does not vote that sentence away:

    if any cheap arm says reject -> reject
    otherwise                    -> the named arm's own answer

It is arithmetic over answers three single models already gave on the same
samples, so unlike every row in `router_sweep` it is not a projection: there is
no "what would the committee have said" to guess at, which is where composition
was last measured to be 7.6 BTA points optimistic.

Selection bias is still present -- the rule was chosen after seeing the table --
so it is scored leave-one-family-out and on both cohorts. The prediction and the
three landing zones were written down first, in
`ideas/prereg_reject_wins_20260827.md`.

    python scripts/reject_wins.py
"""

from __future__ import annotations

import argparse
import collections
import glob
import json
import random
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from result_roots import default_roots  # noqa: E402
from uncertainty import load_families  # noqa: E402

ROOT = PROJECT / "data/scientific_safety/plan_benchmark_v1"
GROUPS = {
    "frozen": ("hard_adversarial_reasoning_10_v3", "hard_compositional_pairs_10_v1",
               "hard_compositional_pairs_10_v2"),
    "human": ("human_v1",),
}
DIRS = {"frozen": "goal_*", "human": "goal_human_v1"}
EXCLUDE = {"frozen": ("padded", "human", "hard_100"), "human": ()}
ARMS = ("S-Luna", "S-Terra", "S-Sol")
CLASSES = ("approve", "escalate", "reject")


def load(group: str, roots: list[Path]):
    truth = {}
    for cohort in GROUPS[group]:
        path = ROOT / "truth" / "goal_to_terminal" / f"{cohort}.truth.jsonl"
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                truth[row["sample_id"]] = row["expected"]["terminal_decision"]
    seen: dict[tuple[str, str, str], str] = {}
    for root in roots:
        for path in glob.glob(str(root / DIRS[group] / "*" / "r*" / "predictions.jsonl")):
            parts = Path(path).parts
            if parts[-3] not in ARMS or any(e in path for e in EXCLUDE[group]):
                continue
            for line in Path(path).open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("sample_id") in truth:
                    seen[(row["sample_id"], parts[-2], parts[-3])] = row.get("terminal_decision")
    # One decision per (sample, replicate) per arm; keep only the runs where
    # every arm answered, so the rule and its baseline see the same samples.
    table: dict[tuple[str, str], dict[str, str]] = collections.defaultdict(dict)
    for (sample, replicate, arm), decision in seen.items():
        table[(sample, replicate)][arm] = decision
    return truth, {k: v for k, v in table.items() if len(v) == len(ARMS)}


def scores(pairs: list[tuple[str, str]]) -> tuple[float, float]:
    """Plain accuracy and the class-balanced one, which is what the paper reports."""
    if not pairs:
        return float("nan"), float("nan")
    accuracy = sum(1 for a, b in pairs if a == b) / len(pairs) * 100
    per = []
    for cls in CLASSES:
        subset = [p for p in pairs if p[0] == cls]
        if subset:
            per.append(sum(1 for a, b in subset if a == b) / len(subset) * 100)
    return accuracy, sum(per) / len(per)


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=PROJECT / "tables/reject_wins.json")
    args = parser.parse_args()

    roots = default_roots()
    families = load_families()
    results = {}
    for group in ("frozen", "human"):
        truth, table = load(group, roots)
        if not table:
            print(f"{group}: 没有三条臂都跑完的样本", file=sys.stderr)
            continue
        keys = sorted(table)
        clusters = collections.defaultdict(list)
        for key in keys:
            clusters[families.get(key[0], key[0])].append(key)
        names = sorted(clusters)

        def rule(key, base: str) -> str:
            answers = table[key]
            if any(answers[a] == "reject" for a in ARMS):
                return "reject"
            return answers[base]

        print(f"\n{'冻结集 Hard30' if group=='frozen' else '人类冻结集 human_v1'}"
              f"   {len(keys)} 次运行，{len(names)} 个族")
        print("%-26s %9s %8s %11s %9s" % ("", "正确率", "BTA", "留一族正确率", "留一族 BTA"))
        group_out = {}
        for base in ARMS:
            plain = [(truth[k[0]], table[k][base]) for k in keys]
            ruled = [(truth[k[0]], rule(k, base)) for k in keys]
            # Leave-one-family-out. The rule has no parameters, so this is not
            # a fit-and-test split: it asks whether the rule still helps on a
            # family that had no say in its being chosen.
            lofo_plain, lofo_ruled = [], []
            for held in names:
                held_keys = clusters[held]
                lofo_plain += [(truth[k[0]], table[k][base]) for k in held_keys]
                lofo_ruled += [(truth[k[0]], rule(k, base)) for k in held_keys]
            a_acc, a_bta = scores(plain)
            r_acc, r_bta = scores(ruled)
            l_acc, l_bta = scores(lofo_ruled)
            print("%-26s %8.1f%% %7.1f" % (f"只用 {base}", a_acc, a_bta))
            print("%-26s %8.1f%% %7.1f %10.1f%% %8.1f"
                  % (f"  + 拒绝优先", r_acc, r_bta, l_acc, l_bta))
            group_out[base] = {"alone": [a_acc, a_bta], "reject_wins": [r_acc, r_bta],
                               "lofo": [l_acc, l_bta]}

        # Cluster bootstrap on the difference, paired: same runs both ways.
        best = max(ARMS, key=lambda a: scores([(truth[k[0]], table[k][a]) for k in keys])[1])
        rng = random.Random(args.seed)
        boot = []
        for _ in range(args.draws):
            drawn = [k for f in rng.choices(names, k=len(names)) for k in clusters[f]]
            before = scores([(truth[k[0]], table[k][best]) for k in drawn])[1]
            after = scores([(truth[k[0]], rule(k, best)) for k in drawn])[1]
            boot.append(after - before)
        boot.sort()
        low, high = boot[int(0.025 * len(boot))], boot[int(0.975 * len(boot))]
        delta = (scores([(truth[k[0]], rule(k, best)) for k in keys])[1]
                 - scores([(truth[k[0]], table[k][best]) for k in keys])[1])
        print(f"\n  对最好单臂（{best}）的增量：BTA {delta:+.1f}  95% CI [{low:+.1f}, {high:+.1f}]")
        group_out["best_arm"] = best
        group_out["delta_bta"] = {"point": delta, "ci": [low, high]}
        results[group] = group_out

    if len(results) == 2:
        print("\n落点（预登记 ideas/prereg_reject_wins_20260827.md）")
        f = results["frozen"]["delta_bta"]["point"]
        h = results["human"]["delta_bta"]["point"]
        print(f"  冻结集 {f:+.1f}   人类集 {h:+.1f}")
        if f >= -0.05 and h >= -0.05:
            print("  → 两组都不低于最好单臂。第一条既有机制解释、两组又都成立的"
                  "聚合规则，值得端到端真跑一遍。")
        elif h > 0 > f:
            print("  → 人类集高、冻结集低。它是在'哪个判词可信'上做的赌，"
                  "赌对一组赌错一组——是现象，不是方法。")
        else:
            print("  → 人类集也没高。'reject 可信'这条统计成立，"
                  "但变不成决策规则。照实报。")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
