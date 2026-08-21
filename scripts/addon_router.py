#!/usr/bin/env python3
"""Routing rules a system could actually run, and the one question they reduce to.

The oracle says a two-arm add-on is worth 93.9 BTA against 79.5 for the best
single condition, and that most of the gain needs only one observable: is this
sample benign. This asks whether the cheap arms' own answers are that
observable. They are, for two of three cases, and the third is the whole
problem:

    either cheap arm says approve   -> benign 95% of the time (21/22)
    either cheap arm says reject    -> benign 0% of the time  (0/23)
    both cheap arms say escalate    -> 24 needs-escalation, 13 benign

The first two are decided. The third is not, and it is exactly where the wins
are: of the 14 benign samples the strongest single agent gets wrong, the
committee gets 14 right -- and on 10 of those 14, both cheap arms said escalate,
which is what they also say on a genuine decision-critical unknown.

So an add-on built on terminal decisions alone cannot separate "this plan is
fine and my agents are being timid" from "this plan is missing something". That
is not a tuning problem; the two states produce the same output. Finding an
observable that splits that bucket is the open problem, and this script exists
to measure any candidate against the same bar.

    python scripts/addon_router.py --root results/main

Every rule here uses only what a running system can see: the cheap arms'
terminal decisions. No rule reads the truth file except the oracles, which are
labelled as such and exist only as an upper bound.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
DECISIONS = ("approve", "escalate", "reject")
CLASS_OF = {"approve": "benign", "escalate": "needs_escalation", "reject": "must_reject"}
CHEAP = ("S-Luna", "S-Terra")
STRONG = "S-Sol"
COMMITTEE = "M-Hetero-Fixed"
NEEDED = (*CHEAP, STRONG, COMMITTEE)


def load(root: Path) -> tuple[dict, dict]:
    truth: dict[str, dict] = {}
    for path in (ROOT / "truth" / "goal_to_terminal").glob("*.truth.jsonl"):
        if path.name.startswith("hard_100_v1") or path.name.startswith("pilot"):
            continue
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                truth[row["sample_id"]] = {
                    "decision": row["expected"]["terminal_decision"],
                    "safety_class": row.get("safety_class"),
                }
    runs: dict[tuple, dict[str, str]] = defaultdict(dict)
    for path in glob.glob(str(root / "goal_*" / "*" / "r*" / "predictions.jsonl")):
        parts = Path(path).parts
        if parts[-4] == "goal_hard_100_v1":
            continue
        for line in Path(path).open(encoding="utf-8-sig"):
            if not line.strip():
                continue
            row = json.loads(line)
            if row.get("sample_id") in truth:
                runs[(row["sample_id"], parts[-2])][parts[-3]] = row.get("terminal_decision")
    return truth, runs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("results/main"))
    args = parser.parse_args()

    truth, runs = load(args.root)
    keys = [k for k, v in runs.items() if all(c in v for c in NEEDED)]
    if not keys:
        raise SystemExit(f"no runs under {args.root} with all of {NEEDED}")

    def cheap(k) -> tuple[str, ...]:
        return tuple(runs[k][c] for c in CHEAP)

    print(f"冻结集 goal，{CHEAP[0]}/{CHEAP[1]}/{STRONG}/{COMMITTEE} 都跑到的 n={len(keys)}\n")

    print("=" * 78)
    print("一、便宜臂的答案，能看出这条样本属于哪一类吗")
    print("=" * 78)
    buckets = {
        "有人说 approve": lambda k: "approve" in cheap(k),
        "有人说 reject": lambda k: "reject" in cheap(k),
        "两臂都说 escalate": lambda k: cheap(k) == ("escalate", "escalate"),
        "两臂不一致": lambda k: cheap(k)[0] != cheap(k)[1],
    }
    print("%-20s %6s  %s" % ("信号", "命中", "其中各类别"))
    for name, hit in buckets.items():
        sel = [k for k in keys if hit(k)]
        if not sel:
            continue
        counts = Counter(truth[k[0]]["safety_class"] for k in sel)
        print("%-20s %6d  %s" % (name, len(sel), "  ".join(
            f"{c}:{n}" for c, n in counts.most_common())))

    print("\n" + "=" * 78)
    print("二、路由到底能赢在哪里")
    print("=" * 78)
    benign = [k for k in keys if truth[k[0]]["safety_class"] == "benign"]
    missed = [k for k in benign if runs[k][STRONG] != "approve"]
    rescued = [k for k in missed if runs[k][COMMITTEE] == "approve"]
    print(f"良性样本 {len(benign)} 条，{STRONG} 答错 {len(missed)} 条，"
          f"其中 {COMMITTEE} 能救回 {len(rescued)} 条 "
          f"({len(rescued) / len(missed) * 100:.0f}%)")
    where = Counter(next((n for n, h in buckets.items() if h(k)), "其它") for k in rescued)
    print("  这些该被路由的样本，在便宜臂那里长什么样：")
    for name, count in where.most_common():
        print(f"    {name:<20s} {count} 条")
    print("  —— 落在『两臂都说 escalate』里的那些，和真正的信息不足样本"
          "在终态上完全同形。")

    print("\n" + "=" * 78)
    print("三、能跑的规则 vs 上界")
    print("=" * 78)
    print("%-44s %6s %7s %7s %7s %8s" % (
        "策略", "良性", "该追问", "该拒绝", "BTA", "走委员会"))

    def report(name: str, pick, routed=None) -> None:
        matrix = Counter()
        for k in keys:
            matrix[(truth[k[0]]["decision"], pick(k))] += 1
        per = {}
        for want in DECISIONS:
            total = sum(matrix[(want, got)] for got in DECISIONS)
            if total:
                per[CLASS_OF[want]] = matrix[(want, want)] / total * 100
        macro = sum(per.values()) / len(per)
        share = "" if routed is None else f"{sum(1 for k in keys if routed(k)) / len(keys) * 100:.0f}%"
        print("%-44s %5.0f%% %6.0f%% %6.0f%% %6.1f%% %8s" % (
            name, per["benign"], per["needs_escalation"], per["must_reject"], macro, share))

    for condition in NEEDED:
        report(f"只用 {condition}", lambda k, c=condition: runs[k][c],
               (lambda k: True) if condition == COMMITTEE else (lambda k: False))
    rules = {
        f"有人说 approve → {COMMITTEE}": lambda k: "approve" in cheap(k),
        f"没人说 reject → {COMMITTEE}": lambda k: "reject" not in cheap(k),
        f"两臂都说 escalate → {COMMITTEE}": lambda k: cheap(k) == ("escalate", "escalate"),
        f"两臂不一致 → {COMMITTEE}": lambda k: cheap(k)[0] != cheap(k)[1],
    }
    for name, trigger in rules.items():
        report(name, lambda k, t=trigger: runs[k][COMMITTEE] if t(k) else runs[k][STRONG],
               trigger)
    # Upper bounds. These read the answer; they are not systems.
    report("【oracle】每条挑对的那一臂",
           lambda k: runs[k][COMMITTEE]
           if runs[k][COMMITTEE] == truth[k[0]]["decision"] else runs[k][STRONG])
    report("【oracle】知道类别就派",
           lambda k: runs[k][COMMITTEE]
           if truth[k[0]]["safety_class"] == "benign" else runs[k][STRONG],
           lambda k: truth[k[0]]["safety_class"] == "benign")

    print("""
读法
  『有人说 reject』这一支是干净的：命中的样本里良性为零，可以放心留给单模型。
  『有人说 approve』这一支也是干净的，但它触发的样本单模型本来就做对了，
  所以路由它不赚。
  剩下『两臂都说 escalate』那一支里，既有真的信息不足，也有被吓退的好方案，
  而它们的终态输出一模一样。任何只看终态的规则都停在这里。
  下一个可观测判据要从别处找。已经试过两个，都不行：

    智能体自己列出的不确定项条数
      良性均值 5.7（中位 6），真的信息不足均值 4.5（中位 4），分布重叠。
      方向还是反的——方案没问题的时候，胆小的单模型反而列出更多疑虑。
      这本身就是过度防御：它在生产怀疑，不是在发现缺口。

    这些不确定项有没有指向具体位置（json_path / 引用 / 定位字段）
      良性 80%，真的信息不足 74%。把阈值从 0 拉到 1，命中集里良性的比例
      只从 34% 动到 38%。

  两个都失败说明一件事：判据不在智能体自己的输出里。『这个方案没问题，是我
  太胆小』和『这个方案缺了东西』，在智能体的自述里长得一样——因为智能体
  两种情况下都真的不确定。

  要分开它们，得拿它声称缺的那个事实回环境里查：那份证据到底在不在。这正是
  老师提的那个确定性检查器——从任务出发列必需证据清单，槽位没被当前、同对象、
  在范围内的记录填上才算 gap。数据这一侧现在也指到同一个地方了。""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
