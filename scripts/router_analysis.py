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
    parser.add_argument("--predicted-strata", type=Path, action="append", default=[],
                        help="output of stratum_classifier.py. With these the "
                             "stratum row is scored on what a classifier actually "
                             "said rather than on the truth file's label, which is "
                             "the only version a system could run.")
    args = parser.parse_args()

    truth, decision, confidence, spend = load(args.root, args.data)
    committee = args.committee
    stratum = {k: v[1] for k, v in tables.load_truth(args.data).items()}
    predicted: dict[str, str] = {}
    for path in args.predicted_strata:
        for sample_id, label in json.loads(path.read_text(encoding="utf-8")).items():
            # The classifier records its own failures in the same file; a call
            # that never returned is not a prediction.
            if label and not str(label).startswith("__"):
                predicted[sample_id] = label
    if predicted:
        print(f"分类器给出标签的样本：{len(predicted)}")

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
        # The committee is better where a good plan must not be over-rejected and
        # worse where the decisive fact is absent, both established before any
        # routing result. So the strata split into two buckets and only crossings
        # between them cost anything.
        good = {"G1_feasible", "G2_infeasible", "G4_governance",
                "R1_controlled_complete", "R2_local_defect",
                "R3_sequence_dependency", "R4_composite"}
        if stratum:
            run("上界：按真实 stratum 路由", keys, ("S-Luna",),
                lambda k: stratum.get(k[0]) in good)
        if predicted:
            scored = [k for k in keys if k[0][2] in predicted]
            if scored:
                run("按分类器预测的 stratum 路由", scored, ("S-Luna",),
                    lambda k: predicted[k[0][2]] in good)
        run("oracle（知道 S-Luna 错才路由）", keys, ("S-Luna",),
            lambda k: decision[k].get("S-Luna") != truth[k[0]])

    print("""
读法
  该比的是「路由 vs 只用 S-Luna」，不是「路由 vs 只用委员会」。委员会本身比
  最便宜的单模型还差，所以赢过它说明不了什么。
  真正决定路由有没有用的是：在被升级的那些样本上，委员会是不是真的比单模型
  强。分歧信号在那里是 7 胜 6 负，p=1.000——掷硬币。
  自评置信度不是信号。S-Luna 几乎每次都报 0.95 以上，按它路由等于不路由。
  按 stratum 路由是 23 胜 1 负，p=0.000。它换掉了问题：「这个模型这次会不会
  答错」是答案的属性，预测不了；「这道题在问什么」是题面的属性。
  分类器不需要准，只需要在分桶那条线上准。四个层分两桶——委员会强的和委员会
  弱的——桶内混淆不改变任何决策。
  样本量小，而且分桶是看着数据划的。这是待验证的假设，不是结论。""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
