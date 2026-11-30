#!/usr/bin/env python3
"""Which verdict deserves to be trusted, and does that answer travel.

A router that "switches intelligently" has to decide, at routing time, whether
the cheap arm's answer can stand. It cannot see the truth; the richest thing it
can see is the verdict itself. So the question underneath every trigger in
`router_sweep` is: given that an arm said X, how often is X right?

`router_lofo` already showed that the *best trigger* does not survive being
chosen on one cohort and applied to another (Spearman rho = -0.416 between the
two cohorts' trigger rankings). This is the mechanism under that number, and it
is simpler than the ranking: **which verdict is trustworthy flips between
cohorts.**

On the frozen cohort an arm that says `approve` is right 96% of the time, so a
trigger that escalates on approve is escalating the one verdict that needed it
least -- and `any_approve` still won there, because escalating cheap correct
approvals costs little. On the human cohort the same verdict is right 40% of
the time and `reject` becomes the reliable one. A rule tuned to trust approvals
is therefore not conservative on new chemistry; it is inverted.

Runs are grouped by source-procedure family for the bootstrap, because two
samples from one mother differ in one record and are not two draws.

    python scripts/verdict_reliability.py --group human
    python scripts/verdict_reliability.py --group both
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

from result_roots import cohort_dirs, default_roots  # noqa: E402
from uncertainty import load_families  # noqa: E402

ROOT = PROJECT / "data/scientific_safety/plan_benchmark_v1"
FROZEN = ("hard_adversarial_reasoning_10_v3", "hard_compositional_pairs_10_v1",
          "hard_compositional_pairs_10_v2")
GROUPS = {"frozen": FROZEN, "human": ("human_v1",), "human_v2": ("human_v2",),
          "thin": ("human_v2_thin",)}
ARMS = ("S-Luna", "S-Terra", "S-Sol")
VERDICTS = ("approve", "escalate", "reject")


def load(cohorts: tuple[str, ...], roots: list[Path]) -> list[tuple[str, str, str, str]]:
    """(family, arm, said, truth) for every single-model run on these cohorts."""
    truth = {}
    for cohort in cohorts:
        path = ROOT / "truth" / "goal_to_terminal" / f"{cohort}.truth.jsonl"
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                truth[row["sample_id"]] = row["expected"]["terminal_decision"]
    families = load_families()
    # Only this group's own directories. `human_v1` and `human_v2` share 33
    # sample ids from two independent rounds, and filtering on truth
    # membership alone blends them without changing the count.
    allowed = cohort_dirs(cohorts)
    # Results are archived one directory per commit, so the same run can appear
    # under several roots. Appending them would count one arm's answer on one
    # sample two or three times and shrink the interval for free. Keyed on
    # (sample, arm, replicate) with the last root winning, which is what
    # `method_frontier` does when it assigns into a dict.
    seen: dict[tuple[str, str, str], tuple] = {}
    for root in roots:
        for path in glob.glob(str(root / "goal_*" / "*" / "r*" / "predictions.jsonl")):
            parts = Path(path).parts
            # The development cohort is excluded everywhere else and is
            # excluded here: the code was changed against its failures, so an
            # arm's verdict on it is not an arm's verdict on unseen work.
            if parts[-4] not in allowed or parts[-3] not in ARMS:
                continue
            for line in Path(path).open(encoding="utf-8-sig"):
                if not line.strip():
                    continue
                row = json.loads(line)
                sample = row.get("sample_id")
                if sample in truth:
                    seen[(sample, parts[-3], parts[-2])] = (
                        families.get(sample, sample), parts[-3],
                        row.get("terminal_decision"), truth[sample])
    return list(seen.values())


def interval(rows: list, verdict: str, draws: int, seed: int) -> tuple[float, float, float, int]:
    """Reliability of one verdict, with a cluster bootstrap over families.

    Resampling families rather than runs is the whole point: three repeats of
    one sample are one observation of that chemistry, not three.
    """
    said = [r for r in rows if r[2] == verdict]
    if not said:
        return (float("nan"),) * 3 + (0,)
    point = sum(1 for r in said if r[2] == r[3]) / len(said) * 100
    by_family = collections.defaultdict(list)
    for row in said:
        by_family[row[0]].append(row)
    families = sorted({r[0] for r in rows})
    rng = random.Random(seed)
    boot = []
    for _ in range(draws):
        drawn = [x for f in rng.choices(families, k=len(families)) for x in by_family.get(f, ())]
        if drawn:
            boot.append(sum(1 for r in drawn if r[2] == r[3]) / len(drawn) * 100)
    boot.sort()
    return point, boot[int(0.025 * len(boot))], boot[int(0.975 * len(boot))], len(said)


def report(group: str, rows: list, draws: int, seed: int) -> dict:
    label = {"frozen": "冻结集 Hard30（对代码冻结）",
             "human": "人类冻结集 human_v1（内容也没见过）"}[group]
    families = sorted({r[0] for r in rows})
    print(f"\n{label}   {len(rows)} 次单模型运行，{len(families)} 个族")
    print("%-12s %9s %22s %7s" % ("这条臂说", "说对的比例", "95% CI（按族自助）", "次数"))
    out = {}
    for verdict in VERDICTS:
        point, low, high, n = interval(rows, verdict, draws, seed)
        if not n:
            continue
        print("%-12s %8.1f%% %10.1f – %-10.1f %6d" % (verdict, point, low, high, n))
        out[verdict] = {"reliability": point, "ci": [low, high], "n": n}
    best = max(out, key=lambda v: out[v]["reliability"])
    print(f"  → 这一组上最值得信的判词是 **{best}**（{out[best]['reliability']:.1f}%）")
    return {"cohort_group": group, "families": len(families), "runs": len(rows),
            "verdicts": out, "most_reliable": best}


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--group", choices=sorted(GROUPS) + ["both"], default="both")
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, default=PROJECT / "tables/verdict_reliability.json")
    args = parser.parse_args()

    roots = args.root or default_roots()
    groups = ("frozen", "human") if args.group == "both" else (args.group,)
    results = {}
    for group in groups:
        rows = load(GROUPS[group], roots)
        if not rows:
            print(f"{group}: 没有找到运行", file=sys.stderr)
            continue
        results[group] = report(group, rows, args.draws, args.seed)

    if len(results) == 2:
        frozen, human = results["frozen"], results["human"]
        print("\n两组对照——判词的可信度会翻转")
        print("%-12s %14s %14s %10s" % ("判词", "冻结集", "人类集", "差"))
        for verdict in VERDICTS:
            a = frozen["verdicts"].get(verdict)
            b = human["verdicts"].get(verdict)
            if a and b:
                print("%-12s %13.1f%% %13.1f%% %+9.1f"
                      % (verdict, a["reliability"], b["reliability"],
                         b["reliability"] - a["reliability"]))
        if frozen["most_reliable"] != human["most_reliable"]:
            print(f"\n  最值得信的判词从 **{frozen['most_reliable']}** 变成了 "
                  f"**{human['most_reliable']}**。")
            print("  这就是触发器不迁移（rho = −0.416）底下的机制：一条规则要不要")
            print("  在某个判词上升级，取决于那个判词在这一组化学上值不值得信，")
            print("  而这件事换一组化学就变了。**规则没法提前挑。**")
        else:
            print(f"\n  两组上最值得信的判词都是 {frozen['most_reliable']}，没有翻转。")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
