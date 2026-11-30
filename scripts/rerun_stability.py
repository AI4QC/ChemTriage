"""How much does an answer move when you just run it again?

Every comparison in this project is a difference between two accuracies, and a
difference is only a finding if it is larger than what re-running the same
experiment would produce on its own. That floor has never been measured here,
and it turns out not to be small.

Two things are measured, and they check each other:

  within  three replicates of one sample inside one round -- the nondeterminism
          the three-replicate design was put there to average out
  across  the same samples and conditions run as two independent rounds weeks
          apart (`human_v1` then `human_v2`, which contains those samples byte
          for byte). If `across` were much worse than `within`, something other
          than sampling noise -- a code change, provider drift -- would be
          moving the numbers.

Temperature is 0.0 and top_p is 1.0 in every condition, so none of this is
sampling temperature. It is what a hosted model does when asked twice.

    python scripts/rerun_stability.py
"""

from __future__ import annotations

import argparse
import collections
import glob
import itertools
import json
import random
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

ROOT = PROJECT / "data/scientific_safety/plan_benchmark_v1"
ARMS = ("S-Luna", "S-Terra", "S-Sol")
CLASSES = ("approve", "escalate", "reject")


def truth_of(cohort: str) -> dict[str, str]:
    out = {}
    path = ROOT / "truth" / "goal_to_terminal" / f"{cohort}.truth.jsonl"
    for line in path.open(encoding="utf-8-sig"):
        if line.strip():
            row = json.loads(line)
            out[row["sample_id"]] = row["expected"]["terminal_decision"]
    return out


def load(cohort_dir: str, arm: str, keep: set[str]) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = collections.defaultdict(dict)
    for path in glob.glob(f"results/main/{cohort_dir}/{arm}/r*/predictions.jsonl"):
        replicate = Path(path).parts[-2]
        for line in open(path, encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                if row["sample_id"] in keep:
                    out[row["sample_id"]][replicate] = row.get("terminal_decision")
    return out


def bta(pairs) -> float:
    per = []
    for cls in CLASSES:
        subset = [p for p in pairs if p[0] == cls]
        if subset:
            per.append(sum(1 for a, b in subset if a == b) / len(subset) * 100)
    return sum(per) / len(per) if per else float("nan")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=PROJECT / "tables/rerun_stability.json")
    args = parser.parse_args()

    truth = truth_of("human_v1")
    keep = set(truth)
    results = {}

    print("同一批 33 条样本、同样条件、温度 0.0\n")
    print("%-10s %14s %14s %12s %12s" % (
        "条件", "轮内两两一致", "跨轮一致", "第一轮正确率", "第二轮正确率"))
    for arm in ARMS:
        first, second = load("goal_human_v1", arm, keep), load("goal_human_v2", arm, keep)
        if not second:
            continue
        within_pairs = within_same = 0
        for table in (first, second):
            for answers in table.values():
                for a, b in itertools.combinations(list(answers.values()), 2):
                    within_pairs += 1
                    within_same += a == b
        shared = [(s, r) for s in first for r in first[s] if r in second.get(s, {})]
        across_same = sum(1 for s, r in shared if first[s][r] == second[s][r])
        acc = lambda tbl: (
            sum(1 for s, r in shared if tbl[s][r] == truth[s]) / len(shared) * 100)
        print("%-10s %13.1f%% %13.1f%% %11.1f%% %11.1f%%" % (
            arm, 100 * within_same / within_pairs, 100 * across_same / len(shared),
            acc(first), acc(second)))
        results[arm] = {
            "within_replicate_agreement": 100 * within_same / within_pairs,
            "across_round_agreement": 100 * across_same / len(shared),
            "accuracy": [acc(first), acc(second)],
            "paired_runs": len(shared),
        }

    # The floor itself: resample which replicate answers each sample, and see
    # how far a three-replicate estimate can move without anything changing.
    print("\n三重复估计值的自身抖动（对每条样本重抽它自己的三个答案）")
    print("%-10s %12s %26s" % ("条件", "点估计 BTA", "95% 区间（纯重跑噪声）"))
    rng = random.Random(args.seed)
    for arm in ARMS:
        table = load("goal_human_v2", arm, keep)
        table = {s: v for s, v in table.items() if v}
        if not table:
            continue
        point = bta([(truth[s], v[r]) for s, v in table.items() for r in v])
        boot = []
        for _ in range(args.draws):
            drawn = []
            for sample, answers in table.items():
                choices = list(answers.values())
                drawn += [(truth[sample], rng.choice(choices)) for _ in choices]
            boot.append(bta(drawn))
        boot.sort()
        low, high = boot[int(0.025 * len(boot))], boot[int(0.975 * len(boot))]
        print("%-10s %11.1f %13.1f – %-11.1f  宽 %.1f 分" % (
            arm, point, low, high, high - low))
        results.setdefault(arm, {})["rerun_noise_ci"] = [low, high]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
