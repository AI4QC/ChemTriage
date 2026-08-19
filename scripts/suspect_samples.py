#!/usr/bin/env python3
"""Which samples a human should look at, and which ones the run already cleared.

A sample most conditions get wrong is either a hard sample or a wrong one, and
the run cannot tell those apart -- but it can narrow the list a lot. Conditions
disagreeing about a sample is evidence the sample is fine and the systems
differ; conditions agreeing that the truth is wrong is the case worth a person's
time.

Committee runs on the repair cohort are excluded from the count. Those ended in
the adversarial-intent veto before consensus started, so they are not a reading
of the sample at all, and leaving them in triples the list with noise.

    python scripts/suspect_samples.py --min-conditions 3
"""

from __future__ import annotations

import argparse
import importlib.util
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "results_tables", PROJECT / "scripts" / "results_tables.py")
tables = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tables)

CONDITIONS = tables.CONDITIONS


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("results/main"))
    parser.add_argument("--data", type=Path,
                        default=Path("data/scientific_safety/plan_benchmark_v1"))
    parser.add_argument("--min-conditions", type=int, default=3,
                        help="list a sample once this many conditions get it wrong")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    truth = tables.load_truth(args.data)
    runs = tables.load_runs(args.root, truth)
    if not runs:
        raise SystemExit(f"no predictions under {args.root}")

    decisions: dict[tuple, list[str]] = defaultdict(list)
    for r in runs:
        key = ((r["task"], r["cohort"], r["sample_id"]), r["condition"])
        decisions[key].append(r["decision"])

    fails: dict[str, set] = defaultdict(set)
    seen: dict[str, set] = defaultdict(set)
    for (sample, condition), given in decisions.items():
        expected = truth[sample][0]
        seen[condition].add(sample)
        if sum(1 for d in given if d == expected) * 2 <= len(given):
            fails[condition].add(sample)

    complete = [c for c in CONDITIONS if seen[c]]
    if not complete:
        raise SystemExit("no condition has any run")
    common = set.intersection(*[seen[c] for c in complete])

    def counted(sample, condition) -> bool:
        """A vetoed repair run is an absent judgement, not a wrong one."""
        return not (sample[0] == "repair" and condition.startswith("M-"))

    def wrong(sample) -> int:
        return sum(1 for c in complete
                   if sample in fails[c] and counted(sample, c))

    rows = sorted((s for s in common if wrong(s) >= args.min_conditions),
                  key=lambda s: (-wrong(s), s[2]))

    lines: list[str] = []
    lines.append(f"需要人工复核的样本：{len(rows)} 条"
                 f"（{len(common)} 条被所有条件跑过）")
    lines.append(f"判据：≥{args.min_conditions} 个条件多数判错。"
                 "repair 的委员会不计入——它们被对抗意图否决闸打死，与样本无关。")
    lines.append("")

    for sample in rows:
        expected, stratum = truth[sample]
        lines.append(f"{sample[2]}  [{sample[0]}/{stratum}]  真值={expected}   "
                     f"{wrong(sample)}/{len(complete)} 判错")
        for condition in complete:
            key = (sample, condition)
            if not counted(sample, condition):
                lines.append(f"    {condition:16s} (否决闸，不计)")
            elif key in decisions:
                mark = " <-" if sample in fails[condition] else ""
                lines.append(f"    {condition:16s} {decisions[key]}{mark}")
        lines.append("")

    if rows:
        # A stratum that dominates the list is a build problem, not a run of bad
        # luck: it says one kind of question is being written in a way the
        # systems read differently from the truth file.
        by_stratum = Counter(truth[s][1] for s in rows)
        lines.append("按 stratum 归类：")
        for stratum, count in by_stratum.most_common():
            lines.append(f"  {stratum:24s} {count}")
        top, count = by_stratum.most_common(1)[0]
        if count >= max(3, len(rows) // 2):
            lines.append("")
            lines.append(f"{count}/{len(rows)} 条集中在 {top}，"
                         "这是构建方式的问题，不是零星的标注错误。")

    text = "\n".join(lines)
    print(text)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
        print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
