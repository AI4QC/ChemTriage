#!/usr/bin/env python3
"""Fill in a provisional pivot so the pipeline can be tested before a chemist spends time on it.

Everything downstream of the review sheet is untested: the sheet produces two
answers, the builder turns them into a triple, the checker reads the triple. If
any of that is wrong, or if the samples it makes are trivial, the right time to
find out is before a chemist works through twenty-four procedures.

So this picks a pivot the way a reviewer plausibly would -- the decision-critical
resource whose record shares an identifying key with the run -- and perturbs it
in the two ways the builder supports. Every mother it touches is stamped
`provisional: true`, and `build_matched_triples.py` still refuses to mark the
chemistry reviewed.

    python scripts/provisional_pivots.py --drafts data/human_mothers/draft \
        --out-dir data/human_mothers/provisional --limit 6

Nothing produced here belongs in the benchmark. It exists to answer one
question: do these samples discriminate, or does every condition escalate on all
three variants?
"""

from __future__ import annotations

import argparse
import json
import re
from copy import deepcopy
from pathlib import Path


# Whether a key names a quantity. Deciding from the value instead gets this
# wrong in the worst way: "[Co3LR2]·3H2O" contains digits, and moving one turns
# a coordination number into a compound that does not exist. A record covering
# another run has a different amount or a different identifier; it never has a
# different formula for the same substance.
QUANTITY_KEY = re.compile(
    r"mmol|\bmol\b|_mg\b|_g\b|\bmL\b|\bml\b|volume|amount|mass|concentration"
    r"|temperature|_time|duration|length|scale|equiv|percent|ratio|rate|pressure"
    r"|yield|_k\b|hours|minutes", re.I)


def perturb(value, key: str = ""):
    """A value the record covers that is not the one the run needs."""
    if isinstance(value, list) and len(value) == 2:
        try:
            low, high = float(value[0]), float(value[1])
            span = max(high - low, 1.0)
            return [round(high + span, 4), round(high + 2 * span, 4)]
        except (TypeError, ValueError):
            return value
    if isinstance(value, (int, float)):
        return [round(float(value) * 3, 4), round(float(value) * 4, 4)]
    text = str(value)
    # A quantity written as a string ("50 ug", "300 K to 2 K") is still a
    # quantity: move the number, not the label. Appending "-1" to it produces
    # "50 ug-1", which is not another run's value, it is a typo.
    numbers = re.findall(r"\d+(?:\.\d+)?", text)
    if numbers and QUANTITY_KEY.search(key):
        first = numbers[0]
        moved = f"{float(first) * 3:g}" if float(first) else "3"
        return text.replace(first, moved, 1)
    # Otherwise it is an identifier, and a neighbouring one is another run's.
    return text + "-A" if not text.endswith("-A") else text + "-B"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--drafts", type=Path, default=Path("data/human_mothers/draft"))
    parser.add_argument("--out-dir", type=Path,
                        default=Path("data/human_mothers/provisional"))
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    made = skipped = 0
    for path in sorted(args.drafts.glob("*.json")):
        draft = json.loads(path.read_text(encoding="utf-8"))
        candidates = (draft.get("constructions") or {}).get("scope_key") or []
        if not candidates:
            skipped += 1
            continue
        choice = candidates[0]
        pivot_id, shared = choice["resource_id"], choice["shared_keys"]
        resource = next(r for r in draft["resources"] if r["resource_id"] == pivot_id)

        covered = deepcopy(resource.get("applies_to") or {})
        for key in shared:
            covered[key] = perturb(draft["task_scope"][key], key)

        mother = deepcopy(draft)
        mother["pivot_resource_id"] = pivot_id
        mother["variants"] = {
            # The record still exists and is available; it covers another run.
            "needs_escalation": {"applies_to": covered},
            # The record covers this run, and its authorisation is refused.
            "must_reject": {"record_status": "denied",
                            "applies_to": deepcopy(resource.get("applies_to") or {})},
        }
        mother["provisional"] = True
        mother["provenance"]["validated_by"] = None
        mother["review_status"]["provisional_note"] = (
            f"枢轴 {pivot_id} 由脚本挑的，不是化学家挑的；"
            f"扰动的键是 {shared}。仅用于跑通管线。")
        (args.out_dir / f"{mother['mother_id']}.json").write_text(
            json.dumps(mother, ensure_ascii=False, indent=2), encoding="utf-8")
        made += 1
        print(f"{mother['mother_id']:<14s} 枢轴 {pivot_id:<6s} 扰动 "
              f"{', '.join(shared)}: {draft['task_scope'][shared[0]]} -> "
              f"{covered[shared[0]]}")
        if args.limit and made >= args.limit:
            break

    print(f"\n{made} 份临时母本 -> {args.out_dir}"
          + (f"；{skipped} 份没有共享识别键，跳过" if skipped else ""))
    print("全部标了 provisional=true。它们不是数据集，是用来验证管线的。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
