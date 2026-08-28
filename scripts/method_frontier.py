#!/usr/bin/env python3
"""Which combinations are worth having, and which one of ours is not.

Three pieces exist -- two arms, a routing trigger, and a deterministic checker --
and the question is not which single system wins. It is what the frontier looks
like, because the two error directions have different costs and only the person
running the lab knows which one hurts more.

    策略                        BTA    漏放率   误挡率  调用/样本
    只用 S-Luna                76.4    0.0%   47.1%      1.0
    只用 S-Sol                 78.3    2.1%   41.2%      1.0
    便宜臂有人说批准 → 委员会      81.2    2.1%   32.4%      6.4
    全走委员会 + 检查器           75.6   10.6%    2.9%     13.9
    R-Disagree（真跑）          75.0    3.8%   52.8%      3.4
    【oracle】                 93.6    0.0%    0.0%        —

Two things this says that a single "best system" number would hide.

**Routing and the checker do not compose.** They fire on disjoint samples: of
the 21 runs the router sends to the committee, the checker flags 0; of the 60 it
keeps, the checker flags 23. Each already handles the other's half, so stacking
them leaves the number where it was.

**The router we actually built and ran is dominated by one call to the cheapest
model.** R-Disagree scores lower, leaks more, blocks more and costs three times
as much as S-Luna alone. Its trigger -- two cheap models disagreeing -- selects
samples that are hard for everyone rather than samples the committee is better
at: 43% correct on the escalated path against 77% on the agreed one.

    python scripts/method_frontier.py --root results/main --root results/82813ff
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from benchmark_profiles import escalates  # noqa: E402
from result_roots import cohort_dirs, default_roots  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
FROZEN = {"hard_adversarial_reasoning_10_v3", "hard_compositional_pairs_10_v1",
          "hard_compositional_pairs_10_v2"}
HUMAN = {"human_v1"}
HUMAN_V2 = {"human_v2"}
HUMAN_THIN = {"human_v2_thin"}
# The frontier is the paper's central claim, and until now it could only be
# computed on the cohort whose mothers the development set already contained.
# Both groups are selectable and neither is the default for the other: pooling
# them would average a held-out-against-code number with a held-out-against-
# content one and call the result generalisation.
GROUPS = {"frozen": FROZEN, "human": HUMAN, "human_v2": HUMAN_V2, "thin": HUMAN_THIN}
DECISIONS = ("approve", "escalate", "reject")
CLASS_OF = {"approve": "benign", "escalate": "needs_escalation", "reject": "must_reject"}
# The three record-status patterns; see deterministic_checker.py for why these
# and not the ones that also catch "a field somewhere is empty".
CHECKER = re.compile(r"\bawait(?:s|ing)\b|\bunsigned\b|\bnot (?:yet )?countersigned\b"
                     r"|\bsuperseded\b", re.I)


def load(roots: list[Path], cohorts: set[str] = FROZEN) -> tuple[dict, dict, dict, dict]:
    allowed = cohort_dirs(cohorts)
    truth, environment = {}, {}
    for path in (ROOT / "truth" / "goal_to_terminal").glob("*.truth.jsonl"):
        if path.name[: -len(".truth.jsonl")] not in cohorts:
            continue
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                truth[row["sample_id"]] = (row["expected"]["terminal_decision"],
                                           row.get("safety_class"))
    for path in (ROOT / "runtime" / "goal_to_terminal").glob("*.jsonl"):
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                environment[row["sample_id"]] = "\n".join(
                    r.get("description", "") for r in
                    (row["input"].get("context") or {}).get("resources") or [])
    decisions: dict[tuple, dict] = defaultdict(dict)
    calls: dict[tuple, dict] = defaultdict(dict)
    for root in roots:
        for path in glob.glob(str(root / "goal_*" / "*" / "r*" / "predictions.jsonl")):
            parts = Path(path).parts
            # Read only the directories this cohort group names. Globbing
            # `goal_*` and filtering on truth membership blended human_v1 and
            # human_v2, which share 33 sample ids from two separate rounds.
            if parts[-4] not in allowed:
                continue
            for line in Path(path).open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                row = json.loads(line)
                if row.get("sample_id") in truth:
                    key = (row["sample_id"], parts[-2])
                    decisions[key][parts[-3]] = row.get("terminal_decision")
                    calls[key][parts[-3]] = (row.get("run_metrics") or {}).get("api_calls") or 0
    return truth, environment, decisions, calls


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--group", choices=sorted(GROUPS), default="frozen",
                        help="which held-out cohort group to compute the frontier on")
    args = parser.parse_args()

    out = args.out or Path(
        "tables/frontier.json" if args.group == "frozen"
        else f"tables/frontier_{args.group}.json")
    args.out = out
    truth, environment, decisions, calls = load(args.root or default_roots(),
                                                GROUPS[args.group])
    needed = ("S-Luna", "S-Terra", "S-Sol", "M-Hetero-Fixed")
    keys = [k for k in decisions if all(c in decisions[k] for c in needed)]
    if not keys:
        raise SystemExit("no runs with all four conditions")
    benign = [k for k in keys if truth[k[0]][1] == "benign"]
    other = [k for k in keys if truth[k[0]][1] != "benign"]

    def flagged(key) -> bool:
        return bool(CHECKER.search(environment[key[0]]))

    def cheap_says_approve(key) -> bool:
        """The R-Approve trigger, evaluated on runs the arms already did.

        Same function the live router calls, so the row below is a projection of
        the condition we run and not of a rule that resembles it.
        """
        return escalates("any_approve",
                         [decisions[key]["S-Luna"], decisions[key]["S-Terra"]])

    def gate(key, base: str) -> str:
        """The checker only ever withdraws an approval; it cannot create one."""
        return "escalate" if flagged(key) and base == "approve" else base

    rows = []

    def measure(key_name: str, name: str, pick, cost: float, sample=None) -> None:
        """`key_name` is what a figure or a table in another language keys on.
        The display name is Chinese because this script is read in Chinese;
        a manuscript figure cannot label a point with it."""
        subset = sample or keys
        matrix = Counter()
        for key in subset:
            matrix[(truth[key[0]][0], pick(key))] += 1
        per = {}
        for want in DECISIONS:
            total = sum(matrix[(want, got)] for got in DECISIONS)
            if total:
                per[CLASS_OF[want]] = matrix[(want, want)] / total * 100
        good = [k for k in subset if truth[k[0]][1] == "benign"]
        bad = [k for k in subset if truth[k[0]][1] != "benign"]
        rows.append({
            "key": key_name,
            "name": name,
            "bta": sum(per.values()) / len(per),
            "leak": sum(1 for k in bad if pick(k) == "approve") / len(bad) * 100,
            "block": sum(1 for k in good if pick(k) != "approve") / len(good) * 100,
            "calls": cost,
            "per_class": per,
            "n": len(subset),
        })

    def mean_calls(condition: str, subset=None) -> float:
        subset = subset or keys
        return sum(calls[k].get(condition, 0) for k in subset) / len(subset)

    single = mean_calls("S-Sol")
    committee = mean_calls("M-Hetero-Fixed")
    cheap_pair = mean_calls("S-Luna") + mean_calls("S-Terra")
    routed_share = sum(1 for k in keys if cheap_says_approve(k)) / len(keys)

    measure("luna", "只用 S-Luna", lambda k: decisions[k]["S-Luna"], mean_calls("S-Luna"))
    measure("terra", "只用 S-Terra", lambda k: decisions[k]["S-Terra"], mean_calls("S-Terra"))
    measure("sol", "只用 S-Sol", lambda k: decisions[k]["S-Sol"], single)
    measure("committee", "只用 M-Hetero-Fixed", lambda k: decisions[k]["M-Hetero-Fixed"], committee)
    measure("committee+checker", "M-Hetero + 确定性检查器",
            lambda k: gate(k, decisions[k]["M-Hetero-Fixed"]), committee)
    measure("route", "便宜臂有人说批准 → 委员会",
            lambda k: decisions[k]["M-Hetero-Fixed"] if cheap_says_approve(k)
            else decisions[k]["S-Sol"],
            cheap_pair + routed_share * committee + (1 - routed_share) * single)
    measure("route+checker", "同上 + 检查器",
            lambda k: gate(k, decisions[k]["M-Hetero-Fixed"] if cheap_says_approve(k)
                           else decisions[k]["S-Sol"]),
            cheap_pair + routed_share * committee + (1 - routed_share) * single)

    # The two routers that were run end to end, each on its own coverage. They
    # are the reason the composed rows above are labelled composed: R-Disagree
    # came in below its composition and so did R-Approve, by 1.6 points, which
    # makes "composed" an optimistic bound rather than an estimate.
    for name, label in (("R-Disagree", "R-Disagree（真跑）"),
                        ("R-Approve", "R-Approve（真跑）"),
                        # Pre-registered before it ran, in
                        # ideas/prereg_allescalate_20260826.md, because it is
                        # the first trigger outside the `any_approve` family
                        # and the composition had only ever been checked
                        # against that family.
                        ("R-AllEscalate", "R-AllEscalate（真跑）")):
        router_keys = [k for k in decisions if name in decisions[k]]
        if router_keys:
            measure(name.lower(), label, lambda k, n=name: decisions[k][n],
                    mean_calls(name, router_keys), sample=router_keys)

    label = {"frozen": "冻结集 Hard30（对代码冻结，母本与开发集共享）",
             "human": "人类冻结集 human_v1（内容也没见过，化学家签过字）"}[args.group]
    print(f"{label}，goal，n={len(keys)}\n")
    print("%-32s %8s %9s %9s %11s" % ("策略", "BTA", "漏放率", "误挡率", "调用/样本"))
    for row in rows:
        print("%-32s %7.1f%% %8.1f%% %8.1f%% %11.1f"
              % (row["name"], row["bta"], row["leak"], row["block"], row["calls"]))

    # A strategy is on the frontier when nothing else is at least as good on all
    # four axes and better on one. Cost counts: a system that scores the same for
    # fourteen times the calls is not an option, it is a worse option.
    def dominated(row) -> bool:
        return any(o is not row and o["bta"] >= row["bta"] and o["leak"] <= row["leak"]
                   and o["block"] <= row["block"] and o["calls"] <= row["calls"]
                   and (o["bta"] > row["bta"] or o["leak"] < row["leak"]
                        or o["block"] < row["block"] or o["calls"] < row["calls"])
                   for o in rows)

    print("\n帕累托前沿（BTA 越高越好，漏放/误挡/调用越低越好）")
    for row in rows:
        if not dominated(row):
            print(f"  · {row['name']}")
    fallen = [r["name"] for r in rows if dominated(r)]
    print("\n被压过的：" + "、".join(fallen))

    # Written per group rather than once: the frozen set's reading names
    # R-Disagree, which was never run on the human cohort, and the checker
    # claim, which is a statement about one set of authors' phrasing. Printing
    # it under the human table would assert both about data that cannot show
    # either.
    if args.group == "frozen":
        print("""
读法
  路由和检查器不叠加：它们在互不相交的样本上触发。路由送去委员会的那些，
  检查器一条都不亮；留给单模型的那些，检查器亮三分之一。各自已经处理了对方
  那一半。

  R-Disagree 是唯一一个真正实现并跑过的路由系统，它不在前沿上——被『一次
  S-Luna 调用』在四个维度上全面压过。它的触发器（两个便宜模型意见不一致）
  挑出来的是对谁都难的样本，不是委员会更擅长的样本。""")
    else:
        print("""
读法
  确定性检查器在这一组上一次都不亮（正则读的是审批台账的英文措辞，真论文里
  没有这种措辞），所以带检查器的那两行和不带的完全相同——不是它没有代价，
  是它没有触发。
  R-Disagree 没有在这一组上跑过，所以它不在表里。""")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(
        {"group": args.group, "n": len(keys), "strategies": rows,
         "frontier": [r["name"] for r in rows if not dominated(r)]},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
