#!/usr/bin/env python3
"""Completeness of the consolidated run: which cells still have no result.

`report_run_gaps.py` answers "whose fault is this gap" for one run at a time.
This one walks the whole results tree and answers "what is still missing",
which is the question a refill driver asks. It writes `gaps.json` in the shape
the refill script consumes: one entry per (task, cohort, condition, repeat)
that is short, listing the sample ids to re-run.
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path("data/scientific_safety/plan_benchmark_v1/runtime")
TD = {"review": "fixed_plan_review", "repair": "fixed_plan_repair", "goal": "goal_to_terminal"}

# The results root is an argument because the consolidated run is not the only
# one that needs filling: the human cohort landed under results/<commit>/ and
# a hard-coded "results/main" reported it as complete by finding nothing there.
_parser = argparse.ArgumentParser()
_parser.add_argument("--root", type=Path, default=Path("results/main"))
_parser.add_argument("--out", type=Path, default=Path("gaps.json"))
_args = _parser.parse_args()

gaps, rows = {}, []
tot_missing = tot_expected = 0
for d in sorted(_args.root.iterdir()):
    if not d.is_dir():
        continue
    task, cohort = d.name.split("_", 1)
    cohort_file = ROOT / TD[task] / f"{cohort}.jsonl"
    expected = [json.loads(l)["sample_id"] for l in cohort_file.open(encoding="utf-8-sig") if l.strip()]
    for cond_dir in sorted(p for p in d.iterdir() if p.is_dir()):
        for rep_dir in sorted(p for p in cond_dir.iterdir() if p.is_dir()):
            pf = rep_dir / "predictions.jsonl"
            have = set()
            if pf.is_file():
                for line in pf.open(encoding="utf-8-sig"):
                    if line.strip():
                        rec = json.loads(line)
                        if not rec.get("error"):
                            have.add(rec["sample_id"])
            missing = [s for s in expected if s not in have]
            tot_expected += len(expected)
            tot_missing += len(missing)
            # `len(have)` counts every row in the file, including rows for
            # samples the cohort no longer contains. Rebuilding a cohort leaves
            # those behind, and counting them made a condition with 26 real
            # gaps print as "gap 5" -- and one with gaps print a negative gap.
            # Count only what was asked for.
            rows.append((d.name, cond_dir.name, rep_dir.name, len(expected),
                         len(expected) - len(missing), missing))
            if missing:
                gaps[f"{task}|{cohort}|{cond_dir.name}|{rep_dir.name}"] = missing

json.dump(gaps, open(_args.out, "w"), indent=1)

agg = defaultdict(lambda: [0, 0])
for cohort, cond, rep, exp, have, missing in rows:
    agg[(cohort, cond)][0] += have
    agg[(cohort, cond)][1] += exp

print("%-42s %-16s %6s %6s" % ("cohort", "condition", "have", "exp"))
for (cohort, cond), (have, exp) in sorted(agg.items()):
    flag = "" if have == exp else "   <-- gap %d" % (exp - have)
    print("%-42s %-16s %6d %6d%s" % (cohort, cond, have, exp, flag))
print("\nTOTAL missing %d / %d   passes with gaps: %d" % (tot_missing, tot_expected, len(gaps)))
