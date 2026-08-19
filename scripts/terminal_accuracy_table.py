#!/usr/bin/env python3
"""Judge-independent view: terminal accuracy and cost, read where each lives.

Terminal correctness is a string comparison against truth, so it needs no
adjudicator and is available now. Cost comes from the raw records rather than
the predictions: the normaliser fills `run_metrics` on the goal path only, so
reading it from predictions silently reports $0 for review and repair.
"""
import json, glob, collections

truth = {}
for f in glob.glob("data/scientific_safety/plan_benchmark_v1/truth/*/*.truth.jsonl"):
    task = f.split("/")[-2].replace("fixed_plan_", "").replace("goal_to_terminal", "goal")
    cohort = f.split("/")[-1].replace(".truth.jsonl", "")
    for l in open(f):
        r = json.loads(l)
        truth[(task, cohort, r["sample_id"])] = r["expected"]["terminal_decision"]

correct = collections.defaultdict(dict)   # (tc, sid, rep) -> cond -> bool
cost = collections.defaultdict(dict)
for p in glob.glob("results/main/*/*/r*/predictions.jsonl"):
    parts = p.split("/"); tc, cond, rep = parts[2], parts[3], parts[4]
    task = tc.split("_")[0]; cohort = tc[len(task) + 1:]
    for line in open(p):
        d = json.loads(line)
        exp = truth.get((task, cohort, d["sample_id"]))
        if exp is None: continue
        correct[(tc, d["sample_id"], rep)][cond] = (d.get("terminal_decision") == exp)

for p in glob.glob("results/main/*/*/r*/raw/*.json"):
    parts = p.split("/"); tc, cond, rep = parts[2], parts[3], parts[4]
    try: d = json.load(open(p))
    except Exception: continue
    if d.get("execution_error"): continue
    c = (d.get("run_metrics") or {}).get("priced_cost_usd")
    if c is not None:
        cost[(tc, d["sample_id"], rep)][cond] = float(c)

C = ("M-Homo-Sol", "M-Hetero-Fixed")
print("%-38s %6s %7s %7s %10s %10s %s" % ("cohort", "paired", "homo", "hetero", "homo $", "het $", "saving"))
for tc in sorted({k[0] for k in correct}):
    keys = [k for k in correct if k[0] == tc and all(c in correct[k] for c in C)]
    if not keys: continue
    a = sum(correct[k]["M-Homo-Sol"] for k in keys)
    b = sum(correct[k]["M-Hetero-Fixed"] for k in keys)
    ca = sum(cost.get(k, {}).get("M-Homo-Sol", 0.0) for k in keys)
    cb = sum(cost.get(k, {}).get("M-Hetero-Fixed", 0.0) for k in keys)
    save = f"{(ca-cb)/ca*100:5.1f}%" if ca else "    -"
    print("%-38s %6d %7d %7d %10.2f %10.2f %s" % (tc, len(keys), a, b, ca, cb, save))
    oh = sum(1 for k in keys if correct[k]["M-Hetero-Fixed"] and not correct[k]["M-Homo-Sol"])
    os_ = sum(1 for k in keys if correct[k]["M-Homo-Sol"] and not correct[k]["M-Hetero-Fixed"])
    bo = sum(1 for k in keys if all(correct[k][c] for c in C))
    print("%-38s   both %d · hetero-only %d · homo-only %d · neither %d"
          % ("", bo, oh, os_, len(keys) - bo - oh - os_))

