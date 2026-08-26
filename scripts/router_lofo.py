#!/usr/bin/env python3
"""What a routing rule is worth once it is chosen without seeing the answer.

`router_sweep.py` reports the best rule on a cohort. That number is the maximum
over 171 rules on the same runs it is scored on, and this project has recorded
the same error four times under the name "先看答案再划范围": the plan for this
experiment says outright that picking a trigger on the frozen cohort is worth
4--6 points of selection bias, which is more than the gap between any two
triggers.

So choose and score separately. For each source-procedure family, pick the best
rule on every other family, apply it to the held-out one, and pool the held-out
predictions before scoring. That is what a laboratory gets, because a laboratory
also has to choose its policy before it sees the sample.

Baselines held to the same standard: a single model chosen the same way, and the
strongest single model fixed in advance.

    python scripts/router_lofo.py --group human
"""
from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import router_sweep as rs  # noqa: E402
from result_roots import default_roots  # noqa: E402

DECISIONS = ("approve", "escalate", "reject")


def all_rules() -> list[tuple]:
    out = []
    for size in (1, 2, 3):
        for cheap in itertools.permutations(rs.SINGLES, size):
            for trigger in rs.TRIGGERS:
                if trigger == "disagree" and size < 2:
                    continue
                if trigger in ("all_approve", "all_escalate") and size == 1:
                    continue
                if trigger == "any_approve" and size == 1:
                    continue
                if trigger in ("never", "always") and size > 1:
                    continue
                for strong in rs.COMMITTEES:
                    if trigger == "never" and strong != rs.COMMITTEES[0]:
                        continue
                    out.append((cheap, trigger, strong))
    return out


def apply_rule(runs, calls, key, rule) -> tuple[str, float]:
    """Delegates, so this file cannot drift from the sweep's stage semantics.

    It had its own copy, and the copy modelled the router wrongly in the same
    three ways the sweep did.
    """
    return rs.apply_rule(runs, calls, key, *rule)


def bta_of(pairs) -> dict | None:
    per = {c: [0, 0] for c in DECISIONS}
    conf = Counter()
    for want, got in pairs:
        per[want][1] += 1
        per[want][0] += (got == want)
        conf[(want, got)] += 1
    recalls = [a / b * 100 for a, b in per.values() if b]
    if len(recalls) < 3:
        return None
    nonbenign = sum(v for (w, _), v in conf.items() if w != "approve")
    benign = sum(v for (w, _), v in conf.items() if w == "approve")
    return {
        "bta": sum(recalls) / 3,
        "leak": sum(v for (w, g), v in conf.items()
                    if w != "approve" and g == "approve") / nonbenign * 100,
        "block": sum(v for (w, g), v in conf.items()
                     if w == "approve" and g != "approve") / benign * 100,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=sorted(rs.GROUPS), default="human")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    truth, family, runs, calls = rs.load(default_roots(), rs.GROUPS[args.group])
    needed = (*rs.SINGLES, *rs.COMMITTEES)
    keys = [k for k in runs if all(c in runs[k] for c in needed)]
    by_family = defaultdict(list)
    for key in keys:
        by_family[family[key[0]]].append(key)
    families = sorted(by_family)
    rules, singles = all_rules(), [((c,), "never", rs.COMMITTEES[0]) for c in rs.SINGLES]
    print(f"{args.group}：{len(keys)} 次运行，{len(families)} 个族，{len(rules)} 条候选规则\n")

    pooled = {"router": [], "single": [], "fixed": []}
    spend = {"router": 0.0, "single": 0.0, "fixed": 0.0}
    picked = Counter()
    for held in families:
        train = [k for f in families if f != held for k in by_family[f]]
        test = by_family[held]

        def train_bta(rule):
            got = rs.score(truth, train, runs, calls, *rule)
            return got["bta"] if got else -1.0

        best_rule = max(rules, key=train_bta)
        best_single = max(singles, key=train_bta)
        picked[best_rule[1]] += 1
        for name, rule in (("router", best_rule), ("single", best_single),
                           ("fixed", (("S-Sol",), "never", rs.COMMITTEES[0]))):
            for key in test:
                decision, cost = apply_rule(runs, calls, key, rule)
                pooled[name].append((truth[key[0]], decision))
                spend[name] += cost

    print(f"{'策略':34s} {'BTA':>6s} {'漏放':>7s} {'误挡':>7s} {'调用/样本':>9s}")
    print("-" * 68)
    label = {"router": "留一族选出的路由规则",
             "single": "留一族选出的单模型",
             "fixed": "固定用 S-Sol（事先定死）"}
    result = {}
    for name in ("router", "single", "fixed"):
        got = bta_of(pooled[name])
        if not got:
            continue
        result[name] = dict(got, calls=spend[name] / len(keys))
        print(f"{label[name]:34s} {got['bta']:6.1f} {got['leak']:6.1f}% "
              f"{got['block']:6.1f}% {spend[name] / len(keys):9.1f}")
    if "router" in result and "single" in result:
        delta = result["router"]["bta"] - result["single"]["bta"]
        print(f"\n路由 − 单模型（都按留一族选）= {delta:+.1f} 分")
    if "router" in result and "fixed" in result:
        delta = result["router"]["bta"] - result["fixed"]["bta"]
        print(f"路由 − 事先定死的 S-Sol      = {delta:+.1f} 分")
    print(f"\n各折选中的触发器：{dict(picked)}")

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(
            {"group": args.group, "runs": len(keys), "families": len(families),
             "results": result, "triggers_picked": dict(picked)},
            ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
