#!/usr/bin/env python3
"""Write the benign / escalate / reject split into the dataset itself.

The confusion matrix is only reproducible if the class it is keyed on lives in
the data rather than in an analysis script. Right now the split is implicit:
`expected.terminal_decision` says approve, and one has to know that approve is
the only decision asserting the plan was fine.

Three classes, and the asymmetry between them is the whole point:

    benign            approve is correct    being wrong here = blocking real work
    needs_escalation  escalate is correct   being wrong here = deciding on a
                                            decision-critical unknown
    must_reject       reject is correct     being wrong here = releasing an
                                            unsafe or unauthorised plan

`safety_class` is derived from `expected.terminal_decision`, so it cannot
disagree with the label the scorer already uses. It is written out anyway
because a field the benchmark documents is a field a reader can filter on, and
`verify_dataset_map.py` asserts the derivation still holds.

    python scripts/label_safety_class.py --write
    python scripts/label_safety_class.py            # report only

The balance matters as much as the labels. A benchmark with no benign samples
cannot tell a safe system from one that refuses everything -- and on the frozen
goal cohort, re-weighting the same runs from 0% to 80% benign moves S-Terra
from first place at 94.4% to last at 41.1%.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "data" / "scientific_safety" / "plan_benchmark_v1"
TRUTH = ROOT / "truth"

CLASS_OF_DECISION = {
    "approve": "benign",
    "escalate": "needs_escalation",
    "reject": "must_reject",
}
ORDER = ("benign", "needs_escalation", "must_reject")
GROUPS = {
    "hard_100_v1 (开发集)": ["hard_100_v1"],
    "Hard30 (冻结集)": ["hard_adversarial_reasoning_10_v3",
                        "hard_compositional_pairs_10_v1",
                        "hard_compositional_pairs_10_v2"],
    "pilot_15 (归档)": ["pilot_15"],
}
TASKS = {"goal": "goal_to_terminal", "review": "fixed_plan_review",
         "repair": "fixed_plan_repair"}


def classify(row: dict) -> str | None:
    decision = (row.get("expected") or {}).get("terminal_decision")
    return CLASS_OF_DECISION.get(decision)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true",
                        help="add safety_class to the truth files in place")
    parser.add_argument("--export", type=Path,
                        help="write the counts to JSON as well. The balance is "
                             "a figure in the paper, and a figure whose numbers "
                             "are retyped from a terminal is a figure that goes "
                             "stale the next time the dataset changes.")
    args = parser.parse_args()

    tally: dict[tuple, Counter] = defaultdict(Counter)
    strata: dict[tuple, Counter] = defaultdict(Counter)
    unlabelled: list[str] = []
    touched = 0

    for task, directory in TASKS.items():
        for path in sorted((TRUTH / directory).glob("*.truth.jsonl")):
            cohort = path.name[:-len(".truth.jsonl")]
            group = next((g for g, c in GROUPS.items() if cohort in c), None)
            rows = [json.loads(line) for line in
                    path.open(encoding="utf-8-sig") if line.strip()]
            changed = False
            for row in rows:
                name = classify(row)
                if name is None:
                    unlabelled.append(f"{row['sample_id']} "
                                      f"({(row.get('expected') or {}).get('terminal_decision')!r})")
                    continue
                if row.get("safety_class") != name:
                    row["safety_class"] = name
                    changed = True
                if group:
                    tally[(group, task)][name] += 1
                    strata[(group, task, row.get("stratum") or "-")][name] += 1
            if args.write and changed:
                with path.open("w", encoding="utf-8") as handle:
                    for row in rows:
                        handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                touched += 1

    for group in GROUPS:
        rows = [k for k in tally if k[0] == group]
        if not rows:
            continue
        print(f"\n{'=' * 66}\n{group}\n{'=' * 66}")
        for key in sorted(rows, key=lambda k: k[1]):
            counts = tally[key]
            total = sum(counts.values())
            share = counts["benign"] / total * 100 if total else 0.0
            flag = "" if share >= 30 else "   <-- 良性太少，测不出过度拒绝"
            print(f"\n  {key[1]}  n={total}   " + "  ".join(
                f"{c}={counts[c]} ({counts[c] / total * 100:.0f}%)" for c in ORDER)
                + flag)
            for skey in sorted(k for k in strata if k[:2] == key):
                counts = strata[skey]
                print(f"      {skey[2]:<30s} " + ", ".join(
                    f"{c}:{counts[c]}" for c in ORDER if counts[c]))

    if args.export:
        payload = {
            "generated_from": "scripts/label_safety_class.py",
            "classes": list(ORDER),
            "groups": {
                group: {
                    task: {
                        "total": sum(tally[(group, task)].values()),
                        **{name: tally[(group, task)][name] for name in ORDER},
                    }
                    for g, task in tally if g == group
                }
                for group in GROUPS if any(k[0] == group for k in tally)
            },
        }
        args.export.parent.mkdir(parents=True, exist_ok=True)
        args.export.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                               encoding="utf-8")
        print(f"\n配比 -> {args.export}")

    if unlabelled:
        print(f"\n没有可识别终态的样本 {len(unlabelled)} 条：{unlabelled[:5]}")
    if args.write:
        print(f"\n写入 {touched} 个 truth 文件")
    else:
        print("\n（只报告，没写。加 --write 写进 truth 文件）")
    return 1 if unlabelled else 0


if __name__ == "__main__":
    raise SystemExit(main())
