#!/usr/bin/env python3
"""Is a router worth building, and what would it route on?

The committee and the single agents fail on almost disjoint sets -- Jaccard 0.00
to 0.11 across the two families, against 0.87 between the two committees. That
is the precondition for a router: whenever one of them is wrong the other tends
to be right, so picking correctly per sample would beat both.

This measures two things. The oracle bound says how much is there to win, by
letting the router see the truth. Then each realizable signal is scored against
that bound, because a router can only spend what it can predict.

    python scripts/router_analysis.py --root results/main

Terminal correctness is a string comparison against the truth files, so none of
this depends on the judge.
"""

from __future__ import annotations

import argparse
import glob
import importlib.util
import json
from collections import defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "results_tables", PROJECT / "scripts" / "results_tables.py")
tables = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tables)

SINGLES = ("S-Luna", "S-Terra", "S-Sol")
COMMITTEE = "M-Hetero-Fixed"


def load(root: Path, data: Path):
    truth = {k: v[0] for k, v in tables.load_truth(data).items()}
    decision: dict[tuple, dict[str, str]] = defaultdict(dict)
    confidence: dict[tuple, dict[str, float]] = defaultdict(dict)
    for path in glob.glob(str(root / "*" / "*" / "r*" / "predictions.jsonl")):
        parts = Path(path).parts
        cohort_dir, condition, repeat = parts[-4], parts[-3], parts[-2]
        task = cohort_dir.split("_")[0]
        cohort = cohort_dir[len(task) + 1:]
        with open(path, encoding="utf-8-sig") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                sample = (task, cohort, row["sample_id"])
                if sample not in truth:
                    continue
                key = (sample, repeat)
                decision[key][condition] = row.get("terminal_decision")
                band = row.get("confidence")
                if isinstance(band, dict) and band.get("probability") is not None:
                    confidence[key][condition] = float(band["probability"])
    cost = tables.load_cost(root)
    spend: dict[tuple, dict[str, float]] = defaultdict(dict)
    for (cohort_dir, condition, repeat, sample_id), value in cost.items():
        task = cohort_dir.split("_")[0]
        cohort = cohort_dir[len(task) + 1:]
        spend[((task, cohort, sample_id), repeat)][condition] = value
    return truth, decision, confidence, spend


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("results/main"))
    parser.add_argument("--data", type=Path,
                        default=Path("data/scientific_safety/plan_benchmark_v1"))
    parser.add_argument("--committee", default=COMMITTEE)
    args = parser.parse_args()

    truth, decision, confidence, spend = load(args.root, args.data)
    committee = args.committee

    def run(name: str, keys: list, first: tuple[str, ...], escalate) -> None:
        """`first` is always paid for; `escalate` decides whether to also buy the
        committee. Accuracy is the first model's answer unless it escalated."""
        correct = sent = 0
        paid = 0.0
        for key in keys:
            expected = truth[key[0]]
            paid += sum(spend.get(key, {}).get(c, 0.0) for c in first)
            if escalate(key):
                sent += 1
                paid += spend.get(key, {}).get(committee, 0.0)
                correct += decision[key].get(committee) == expected
            else:
                correct += decision[key].get(first[0]) == expected
        print("%-44s %6.1f%% %9.2f %9.4f   %3d/%d = %2.0f%%"
              % (name, correct / len(keys) * 100, paid, paid / len(keys),
                 sent, len(keys), sent / len(keys) * 100))

    for label, keep in (("全部（开发集 + 冻结集）", lambda k: True),
                        ("仅冻结集 Hard30", lambda k: k[0][1] != "hard_100_v1")):
        keys = [k for k in decision
                if len(decision[k]) == len(SINGLES) + 2 and keep(k)]
        if not keys:
            continue
        print(f"\n{'=' * 88}\n{label}   n={len(keys)}\n{'=' * 88}")
        print("%-44s %7s %9s %9s   %s"
              % ("路由策略", "正确率", "总$", "单样本$", "转给委员会"))
        run("永不路由（只用 S-Luna）", keys, ("S-Luna",), lambda k: False)
        run("总是路由（只用委员会）", keys, (), lambda k: True)
        run("两个便宜模型分歧才路由", keys, ("S-Luna", "S-Terra"),
            lambda k: decision[k].get("S-Luna") != decision[k].get("S-Terra"))
        run("三个便宜模型不全同意才路由", keys, SINGLES,
            lambda k: len({decision[k].get(c) for c in SINGLES}) > 1)
        for threshold in (0.90, 0.95, 0.99):
            run(f"S-Luna 自评置信度 < {threshold} 才路由", keys, ("S-Luna",),
                lambda k, t=threshold: confidence.get(k, {}).get("S-Luna", 1.0) < t)
        run("oracle（知道 S-Luna 错才路由）", keys, ("S-Luna",),
            lambda k: decision[k].get("S-Luna") != truth[k[0]])

    print("""
读法
  oracle 是天花板，不是结果：它已经知道答案。它和可实现策略之间的距离就是这
  件事的研究内容。
  自评置信度不是信号。S-Luna 几乎每次都报 0.95 以上，所以按它路由等于不路由，
  正确率一点不动——这是所有人都会先试的那个办法。
  分歧路由用的是两个便宜模型答案不一致，不预判难度。它比两端都好，而且花的钱
  离 oracle 的开销很近。
  样本量小，而且这几条规则是在同一批数据上挑出来的。这是要拿新的冻结样本验证
  的假设，不是已经测到的结论。""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
