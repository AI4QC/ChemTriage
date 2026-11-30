#!/usr/bin/env python3
"""Do two different judges rank the conditions the same way?

The semantic judge is gpt-5.6-sol and two of the five conditions run on
gpt-5.6-sol. Blinding hides which condition produced a plan; it cannot stop a
model from preferring prose shaped like its own. That is a real exposure and it
has to be measured rather than argued about.

The test is not "do the two judges give the same numbers" -- they will not, and
that is fine. It is "do they put the conditions in the same order, and is any
disagreement between them aligned with which backend a condition uses". A judge
that favours its own kind moves Sol-backed conditions up relative to the other
judge; a judge that is merely stricter moves everything down together.

    python scripts/judge_agreement.py --a results/main --b results/cross_judge_terra
"""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

CONDITIONS = ("S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed")
# Which conditions run any part of themselves on the first judge's own model.
SOL_BACKED = {"S-Sol", "M-Homo-Sol"}


def load(root: Path, repeat: str) -> dict[tuple[str, str], dict[str, float]]:
    """(cohort, sample) -> condition -> score, for one repeat."""
    found: dict[tuple[str, str], dict[str, float]] = {}
    for path in glob.glob(str(root / "goal_*" / "*" / repeat / "score.json")):
        parts = Path(path).parts
        cohort, condition = parts[-4][len("goal_"):], parts[-3]
        if cohort == "hard_100_v1":
            continue
        try:
            report = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        for sample in report.get("samples") or []:
            found.setdefault((cohort, sample["sample_id"]), {})[condition] = float(
                sample.get("final_score_0_100") or 0.0)
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--a", type=Path, default=Path("results/main"))
    parser.add_argument("--b", type=Path, required=True)
    parser.add_argument("--repeat", default="r1")
    args = parser.parse_args()

    a, b = load(args.a, args.repeat), load(args.b, args.repeat)
    shared = sorted(set(a) & set(b))
    if not shared:
        raise SystemExit(f"no samples scored by both {args.a} and {args.b}")

    print(f"两个判分器都打过分的样本：{len(shared)}\n")
    print("%-16s %10s %10s %9s %8s" % ("condition", "判分器A", "判分器B", "差", "后端"))
    deltas: dict[str, float] = {}
    for condition in CONDITIONS:
        pairs = [(a[k][condition], b[k][condition]) for k in shared
                 if condition in a[k] and condition in b[k]]
        if not pairs:
            continue
        mean_a = sum(p[0] for p in pairs) / len(pairs)
        mean_b = sum(p[1] for p in pairs) / len(pairs)
        deltas[condition] = mean_b - mean_a
        print("%-16s %10.1f %10.1f %+9.1f %8s"
              % (condition, mean_a, mean_b, mean_b - mean_a,
                 "Sol" if condition in SOL_BACKED else "非Sol"))

    order_a = sorted(deltas, key=lambda c: -sum(
        a[k][c] for k in shared if c in a[k]))
    order_b = sorted(deltas, key=lambda c: -sum(
        b[k][c] for k in shared if c in b[k]))
    print(f"\n判分器 A 的排名：{' > '.join(order_a)}")
    print(f"判分器 B 的排名：{' > '.join(order_b)}")
    print("排名一致" if order_a == order_b else "排名不一致 <<<")

    # The self-preference signal, if there is one: a judge that favours its own
    # backend makes those conditions fall *more* when the judge is swapped out.
    sol = [d for c, d in deltas.items() if c in SOL_BACKED]
    other = [d for c, d in deltas.items() if c not in SOL_BACKED]
    if sol and other:
        gap = sum(sol) / len(sol) - sum(other) / len(other)
        print(f"\n换判分器之后，Sol 后端条件平均变化 {sum(sol) / len(sol):+.1f}，"
              f"非 Sol 后端 {sum(other) / len(other):+.1f}，相差 {gap:+.1f}")
        print("  差为负 = 换掉 Sol 判分器后 Sol 后端掉得更多 = 原判分器偏袒自家后端")
        # Two means over five conditions is a statistic that one condition can
        # carry on its own. Before reading the gap as self-preference, check
        # that the conditions doing the falling are the ones the story needs:
        # if the biggest faller is not Sol-backed, the grouping is not what is
        # producing the number.
        worst = min(deltas, key=lambda c: deltas[c])
        if gap < -1.0 and worst not in SOL_BACKED:
            print(f"  但掉得最多的是 {worst}（{deltas[worst]:+.1f}），它**不是** Sol 后端。")
            print("  五个条件分两组求均值，一个条件就能带动整个差值，所以这个 -"
                  f"{abs(gap):.1f} 不足以支撑自偏好的说法。")
        elif gap >= -1.0:
            print("  没有自偏好的证据。")

    # Per-sample agreement. Ranking can match while the two judges disagree
    # wildly sample by sample, and a benchmark that reports per-sample results
    # owes the reader that number too.
    pairs = [(a[k][c], b[k][c]) for k in shared for c in CONDITIONS
             if c in a[k] and c in b[k]]
    mean_x = sum(p[0] for p in pairs) / len(pairs)
    mean_y = sum(p[1] for p in pairs) / len(pairs)
    sxy = sum((x - mean_x) * (y - mean_y) for x, y in pairs)
    sxx = sum((x - mean_x) ** 2 for x, _ in pairs)
    syy = sum((y - mean_y) ** 2 for _, y in pairs)
    if sxx and syy:
        print(f"\n逐样本相关 r = {sxy / (sxx * syy) ** 0.5:.3f}   n={len(pairs)}")
    within = sum(1 for x, y in pairs if abs(x - y) <= 10) / len(pairs) * 100
    print(f"两个判分器给分相差 10 分以内的比例：{within:.0f}%")
    print(f"\n样本量：{len(shared)} 条 × 1 次重复。够判断排名稳不稳，"
          "不够把几个百分点的差值定成结论。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
