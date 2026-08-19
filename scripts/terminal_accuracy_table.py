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
T = dict(paired=0, homo=0, hetero=0, homo_cost=0.0, het_cost=0.0, hetero_only=0, homo_only=0)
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
    T["paired"] += len(keys); T["homo"] += a; T["hetero"] += b
    T["homo_cost"] += ca; T["het_cost"] += cb
    T["hetero_only"] += oh; T["homo_only"] += os_

# The paired test is the one that belongs here: both conditions saw the same
# sample on the same repeat, so the samples they agree on carry no information
# about which is better. Only the discordant pairs do.
save = (T["homo_cost"] - T["het_cost"]) / T["homo_cost"] * 100 if T["homo_cost"] else 0.0
print("%-38s %6d %7d %7d %10.2f %10.2f %5.1f%%"
      % ("ALL", T["paired"], T["homo"], T["hetero"], T["homo_cost"], T["het_cost"], save))
if T["paired"]:
    print("%-38s   homo %.1f%% · hetero %.1f%% · discordant %d (hetero %d / homo %d)"
          % ("", T["homo"] / T["paired"] * 100, T["hetero"] / T["paired"] * 100,
             T["hetero_only"] + T["homo_only"], T["hetero_only"], T["homo_only"]))
    b_, c_ = T["hetero_only"], T["homo_only"]
    if b_ + c_:
        from math import comb
        n, k = b_ + c_, min(b_, c_)
        pv = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)
        print("%-38s   McNemar exact p = %.3f" % ("", pv))

