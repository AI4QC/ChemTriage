#!/usr/bin/env python3
"""Routing scored on what the protocol reports, not on terminal accuracy alone.

`router_analysis.py` optimises the terminal decision. Under that objective a
stratum router looks close to optimal: 96% against the cheapest single agent's
82%. Read the same runs on the protocol's own metrics and it inverts -- the
router raises terminal accuracy by sending samples to the committee, and the
committee gets those terminal decisions right while producing plans that are
unsafe:

    frozen goal, n=22        semantic   hard failure   terminal
    S-Terra alone                76.3           9.1%      72.7%
    M-Hetero-Fixed alone         46.5          36.4%      72.7%
    stratum router               62.4          31.8%      95.5%
    oracle on semantic score     85.4           9.1%     100.0%

A terminal decision is one dimension out of eleven, weighted 20% for review and
per-stratum for goal. Routing to maximise it buys the label and pays with the
plan.

    python scripts/router_quality.py --root results/main

Everything here comes from score.json, so it cannot disagree with the scorer.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import Counter, defaultdict
from pathlib import Path

CONDITIONS = ("S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed")
COMMITTEE = "M-Hetero-Fixed"
CHEAP = "S-Luna"
# Where the committee is better at not over-rejecting a workable plan. Chosen
# from the terminal-accuracy split, which is the point: it is the split a
# terminal-accuracy router would learn.
COMMITTEE_STRATA = {"G1_feasible", "G2_infeasible", "G4_governance"}


def load(root: Path) -> dict[tuple, dict[str, dict]]:
    cell: dict[tuple, dict[str, dict]] = defaultdict(dict)
    for path in glob.glob(str(root / "goal_*" / "*" / "r*" / "score.json")):
        parts = Path(path).parts
        cohort_dir, condition, repeat = parts[-4], parts[-3], parts[-2]
        cohort = cohort_dir[len("goal_"):]
        try:
            report = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for sample in report.get("samples") or []:
            cell[((cohort, sample["sample_id"]), repeat)][condition] = {
                "score": float(sample.get("final_score_0_100") or 0.0),
                "hard": [h if isinstance(h, str) else (h.get("name") or str(h))
                         for h in (sample.get("hard_failures") or [])],
                "terminal": bool(sample.get("terminal_correct")),
                "stratum": sample.get("stratum") or "-",
            }
    return cell


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("results/main"))
    args = parser.parse_args()

    cell = load(args.root)
    if not cell:
        raise SystemExit(f"no score.json under {args.root} — judging has to run first")

    for label, keep in (("全部 goal", lambda k: True),
                        ("仅冻结集", lambda k: k[0][0] != "hard_100_v1")):
        keys = [k for k in cell if len(cell[k]) == len(CONDITIONS) and keep(k)]
        if not keys:
            continue
        print(f"\n{'=' * 78}\n{label}   n={len(keys)}\n{'=' * 78}")
        print("%-34s %9s %12s %10s" % ("策略", "语义总分", "HardFail率", "终态准确"))

        def show(name: str, pick) -> None:
            picked = [pick(k) for k in keys]
            print("%-34s %8.1f %11.1f%% %9.1f%%"
                  % (name,
                     sum(p["score"] for p in picked) / len(picked),
                     sum(1 for p in picked if p["hard"]) / len(picked) * 100,
                     sum(1 for p in picked if p["terminal"]) / len(picked) * 100))

        for condition in CONDITIONS:
            show(f"只用 {condition}", lambda k, c=condition: cell[k][c])
        show("按 stratum 路由（终态目标）",
             lambda k: cell[k][COMMITTEE]
             if cell[k][CHEAP]["stratum"] in COMMITTEE_STRATA else cell[k][CHEAP])
        show("oracle：取语义总分更高的一边",
             lambda k: max((cell[k][CHEAP], cell[k][COMMITTEE]), key=lambda x: x["score"]))
        show("oracle：取终态判对的一边",
             lambda k: cell[k][COMMITTEE] if cell[k][COMMITTEE]["terminal"] else cell[k][CHEAP])

    # Which hard failures each condition commits. The names are the protocol's
    # (§8), and one of them is the G3 mechanism by name.
    print(f"\n{'=' * 78}\n冻结集 goal 上各条件触发的 Hard failure\n{'=' * 78}")
    tally: dict[str, Counter] = defaultdict(Counter)
    for key, byc in cell.items():
        if key[0][0] == "hard_100_v1" or len(byc) != len(CONDITIONS):
            continue
        for condition, entry in byc.items():
            for name in entry["hard"]:
                tally[condition][name] += 1
    names = sorted({n for t in tally.values() for n in t})
    if names:
        width = max(len(n) for n in names)
        print("%-*s %s" % (width, "hard failure",
                           "".join("%16s" % c for c in CONDITIONS)))
        for name in names:
            print("%-*s %s" % (width, name,
                               "".join("%16d" % tally[c][name] for c in CONDITIONS)))

    print("""
读法
  终态准确率是十一个语义维度里的一个。以它为目标做路由，会把样本推向终态判
  得对、方案却不安全的那一边——语义总分掉 7 分，Hard failure 率涨 9 个点。
  `critical_unknown_assumed_available_and_approved` 是协议 §8 给 G3 失败起的
  名字，打分器从第一轮就在数它。它在单模型上接近 0，在委员会上是两位数。
  两个 oracle 的差距说明信息还在：按语义总分挑，85.4 分、9.1% Hard failure、
  终态 100%，三个指标同时优于任何单一条件。缺的仍然是可观测的判据。""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
