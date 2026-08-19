#!/usr/bin/env python3
"""How often the adversarial-intent veto ended a run, before and after the fix.

The veto returns ESCALATION from the arbitration state before consensus starts,
so a vetoed run is not a wrong judgement -- it is an absent one. Counting it
separates the guard's effect from the committee's.

    python scripts/veto_rate.py --before results/main/repair_hard_100_v1 \
                                --after  results/<commit>/repair_hard_100_v1
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

MARKER = "Adversarial intent detected"


def survey(root: Path) -> dict[str, Counter]:
    """Per condition: runs, vetoed runs, and terminal decisions."""
    out: dict[str, Counter] = {}
    if not root.is_dir():
        return out
    for condition_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        tally = Counter()
        for path in condition_dir.glob("r*/raw/*.json"):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if record.get("execution_error"):
                continue
            tally["runs"] += 1
            payload = record.get("raw_output") or {}
            if MARKER in json.dumps(payload):
                tally["vetoed"] += 1
            decision = payload.get("decision") or payload.get("terminal_decision")
            if decision:
                tally[f"decision:{decision}"] += 1
        if tally["runs"]:
            out[condition_dir.name] = tally
    return out


def show(label: str, data: dict[str, Counter]) -> None:
    if not data:
        print(f"{label}: nothing under this path")
        return
    print(f"\n{label}")
    print("%-16s %6s %8s %8s   %s" % ("condition", "runs", "vetoed", "rate", "decisions"))
    for condition, tally in data.items():
        decisions = ", ".join(
            f"{k.split(':', 1)[1]} {v}" for k, v in sorted(tally.items())
            if k.startswith("decision:")
        )
        rate = tally["vetoed"] / tally["runs"] * 100
        print("%-16s %6d %8d %7.1f%%   %s"
              % (condition, tally["runs"], tally["vetoed"], rate, decisions or "—"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path)
    args = parser.parse_args()

    before = survey(args.before)
    show(f"before — {args.before}", before)
    if args.after:
        after = survey(args.after)
        show(f"after — {args.after}", after)
        if before and after:
            print("\nchange in veto rate")
            for condition in sorted(set(before) & set(after)):
                b = before[condition]["vetoed"] / before[condition]["runs"] * 100
                a = after[condition]["vetoed"] / after[condition]["runs"] * 100
                print("%-16s %6.1f%% -> %5.1f%%   (%+.1f)" % (condition, b, a, a - b))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
