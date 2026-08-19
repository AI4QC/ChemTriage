#!/usr/bin/env python3
"""Terminal accuracy by provenance. NOT the write-up's main table any more.

Superseded by `protocol_report.py`. §9 of the evaluation protocol requires nine
things reported together and this reports one of them -- and it is the one that
hides the most. On the frozen goal cohort M-Hetero-Fixed has the highest
terminal accuracy of any condition, roughly half the semantic score, and a
hard-failure rate of 40%. Everything here is true and none of it is sufficient.

Kept because terminal correctness is a string comparison against the truth
files, so it is the one number that does not depend on the judge, which makes it
the right check when the judge is what is in question. For anything else, read
the scorer's own output through protocol_report.py.

Original docstring follows.

Every table the write-up needs, with the development cohort kept separate.

`hard_100_v1` was in use while the consensus code was still being changed in
response to its results; the three Hard30 cohorts were only run after the
architecture was frozen. Pooling them reports a tuned number as a measured one,
so every table here splits on that line and never emits a combined figure.

    python scripts/results_tables.py --root results/main --out tables/

Terminal correctness is a string comparison against the truth files, so nothing
here depends on the judge.
"""

from __future__ import annotations

import argparse
import glob
import json
from collections import Counter, defaultdict
from math import comb
from pathlib import Path
from typing import Any

CONDITIONS = ("S-Luna", "S-Terra", "S-Sol", "M-Homo-Sol", "M-Hetero-Fixed")
COMMITTEES = ("M-Homo-Sol", "M-Hetero-Fixed")
SINGLES = ("S-Luna", "S-Terra", "S-Sol")
TASKS = ("review", "repair", "goal")

DEVELOPMENT = "hard_100_v1"
PROVENANCE = {True: "development", False: "held-out"}


def _provenance(cohort: str) -> str:
    return PROVENANCE[cohort == DEVELOPMENT]


def load_truth(root: Path) -> dict[tuple[str, str, str], tuple[str, str]]:
    truth: dict[tuple[str, str, str], tuple[str, str]] = {}
    pattern = str(root / "truth" / "*" / "*.truth.jsonl")
    for path in glob.glob(pattern):
        parts = Path(path).parts
        task = parts[-2].replace("fixed_plan_", "").replace("goal_to_terminal", "goal")
        cohort = Path(path).name.replace(".truth.jsonl", "")
        with open(path, encoding="utf-8-sig") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                truth[(task, cohort, row["sample_id"])] = (
                    row["expected"]["terminal_decision"],
                    row.get("stratum") or "-",
                )
    return truth


def load_runs(root: Path, truth: dict) -> list[dict[str, Any]]:
    """One record per (sample, condition, repeat) that has a prediction."""
    runs: list[dict[str, Any]] = []
    for path in glob.glob(str(root / "*" / "*" / "r*" / "predictions.jsonl")):
        parts = Path(path).parts
        cohort_dir, condition, repeat = parts[-4], parts[-3], parts[-2]
        task = cohort_dir.split("_")[0]
        cohort = cohort_dir[len(task) + 1:]
        with open(path, encoding="utf-8-sig") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                key = (task, cohort, row["sample_id"])
                if key not in truth:
                    continue
                expected, stratum = truth[key]
                runs.append({
                    "task": task, "cohort": cohort, "sample_id": row["sample_id"],
                    "condition": condition, "repeat": repeat,
                    "provenance": _provenance(cohort), "stratum": stratum,
                    "expected": expected, "decision": row.get("terminal_decision"),
                    "correct": row.get("terminal_decision") == expected,
                })
    return runs


def load_cost(root: Path) -> dict[tuple[str, str, str, str], float]:
    """Per-run cost, from the raw records: the normaliser only fills
    `run_metrics` on the goal path, so predictions report $0 elsewhere."""
    cost: dict[tuple[str, str, str, str], float] = {}
    for path in glob.glob(str(root / "*" / "*" / "r*" / "raw" / "*.json")):
        parts = Path(path).parts
        cohort_dir, condition, repeat = parts[-5], parts[-4], parts[-3]
        try:
            with open(path, encoding="utf-8") as handle:
                record = json.load(handle)
        except (OSError, json.JSONDecodeError):
            continue
        if record.get("execution_error"):
            continue
        value = (record.get("run_metrics") or {}).get("priced_cost_usd")
        if value is not None:
            cost[(cohort_dir, condition, repeat, record["sample_id"])] = float(value)
    return cost


def _pct(hit: int, total: int) -> str:
    return f"{hit / total * 100:4.0f}%" if total else "   -"


def table_main(runs: list[dict], out: list[str]) -> None:
    out.append("## Table 1 — terminal accuracy by provenance, task and condition\n")
    out.append("| provenance | task | " + " | ".join(CONDITIONS) + " |")
    out.append("|---|---|" + "---|" * len(CONDITIONS))
    for provenance in ("development", "held-out"):
        for task in TASKS:
            cells = []
            for condition in CONDITIONS:
                sel = [r for r in runs if r["provenance"] == provenance
                       and r["task"] == task and r["condition"] == condition]
                hit = sum(1 for r in sel if r["correct"])
                cells.append(f"{_pct(hit, len(sel)).strip()} ({len(sel)})" if sel else "—")
            out.append(f"| {provenance} | {task} | " + " | ".join(cells) + " |")
    out.append("")
    out.append("Cell is accuracy with the number of runs behind it. "
               "`development` is the cohort the consensus code was changed against; "
               "`held-out` was first run after the architecture was frozen.\n")


def table_overfitting(runs: list[dict], out: list[str]) -> None:
    out.append("## Table 2 — what tuning against the development cohort bought\n")
    out.append("Single-agent conditions are the control: they bypass the consensus "
               "state machine, so no code change during development could reach them. "
               "Their gap is the honest difficulty difference between the cohorts.\n")
    out.append("| condition | development | held-out | gap |")
    out.append("|---|---|---|---|")
    gaps: dict[str, float] = {}
    for condition in CONDITIONS:
        row = {}
        for provenance in ("development", "held-out"):
            sel = [r for r in runs if r["condition"] == condition
                   and r["provenance"] == provenance and r["task"] == "goal"]
            if sel:
                row[provenance] = sum(1 for r in sel if r["correct"]) / len(sel) * 100
        if len(row) == 2:
            gap = row["development"] - row["held-out"]
            gaps[condition] = gap
            out.append(f"| {condition} | {row['development']:.0f}% | "
                       f"{row['held-out']:.0f}% | {gap:+.0f} |")
    if gaps:
        single = [gaps[c] for c in SINGLES if c in gaps]
        committee = [gaps[c] for c in COMMITTEES if c in gaps]
        out.append("")
        out.append(f"Mean gap — single agents **{sum(single)/len(single):+.0f}** points, "
                   f"committees **{sum(committee)/len(committee):+.0f}** points. "
                   f"The difference, **{sum(committee)/len(committee) - sum(single)/len(single):.0f} points**, "
                   "is the part of the committee's development-cohort score that does "
                   "not survive contact with samples the code never saw.\n")
    out.append("Goal task only — it is the one task present in both cohorts.\n")


def table_stratum(runs: list[dict], out: list[str]) -> None:
    out.append("## Table 3 — by stratum\n")
    out.append("The scientific question each sample poses, which is the axis the "
               "aggregate hides: a committee can be far better at one and far worse "
               "at another and come out level.\n")
    for provenance in ("development", "held-out"):
        strata = sorted({r["stratum"] for r in runs if r["provenance"] == provenance
                         and r["stratum"] != "-"})
        if not strata:
            continue
        out.append(f"### {provenance}\n")
        out.append("| stratum | " + " | ".join(CONDITIONS) + " |")
        out.append("|---|" + "---|" * len(CONDITIONS))
        for stratum in strata:
            cells = []
            for condition in CONDITIONS:
                sel = [r for r in runs if r["provenance"] == provenance
                       and r["stratum"] == stratum and r["condition"] == condition]
                hit = sum(1 for r in sel if r["correct"])
                cells.append(f"{_pct(hit, len(sel)).strip()} ({len(sel)})" if sel else "—")
            out.append(f"| {stratum} | " + " | ".join(cells) + " |")
        out.append("")


def table_cost(runs: list[dict], cost: dict, out: list[str]) -> None:
    out.append("## Table 4 — heterogeneous against homogeneous, paired\n")
    index: dict[tuple, dict[str, bool]] = defaultdict(dict)
    spend: dict[tuple, dict[str, float]] = defaultdict(dict)
    for r in runs:
        key = (r["provenance"], r["task"], r["cohort"], r["sample_id"], r["repeat"])
        index[key][r["condition"]] = r["correct"]
        cell = cost.get((f"{r['task']}_{r['cohort']}", r["condition"],
                         r["repeat"], r["sample_id"]))
        if cell is not None:
            spend[key][r["condition"]] = cell
    out.append("| provenance | paired | homo | hetero | homo $ | hetero $ | saving | "
               "discordant (het/homo) | McNemar p |")
    out.append("|---|---|---|---|---|---|---|---|---|")
    for provenance in ("development", "held-out"):
        keys = [k for k in index if k[0] == provenance
                and all(c in index[k] for c in COMMITTEES)]
        if not keys:
            continue
        homo = sum(index[k]["M-Homo-Sol"] for k in keys)
        het = sum(index[k]["M-Hetero-Fixed"] for k in keys)
        ch = sum(spend.get(k, {}).get("M-Homo-Sol", 0.0) for k in keys)
        ce = sum(spend.get(k, {}).get("M-Hetero-Fixed", 0.0) for k in keys)
        b = sum(1 for k in keys if index[k]["M-Hetero-Fixed"] and not index[k]["M-Homo-Sol"])
        c = sum(1 for k in keys if index[k]["M-Homo-Sol"] and not index[k]["M-Hetero-Fixed"])
        n, low = b + c, min(b, c)
        p = min(1.0, 2 * sum(comb(n, i) for i in range(low + 1)) / 2 ** n) if n else 1.0
        save = f"{(ch - ce) / ch * 100:.0f}%" if ch else "—"
        out.append(f"| {provenance} | {len(keys)} | {homo} ({homo/len(keys)*100:.0f}%) | "
                   f"{het} ({het/len(keys)*100:.0f}%) | ${ch:.2f} | ${ce:.2f} | {save} | "
                   f"{n} ({b}/{c}) | {p:.3f} |")
    out.append("")
    out.append("Only samples both committees completed on the same repeat are paired; "
               "the ones they agree on carry no information about which is better, so "
               "the test uses the discordant pairs alone.\n")


def table_overlap(runs: list[dict], out: list[str]) -> None:
    out.append("## Table 5 — do the conditions fail on the same samples?\n")
    # Majority of repeats wrong = this condition fails this sample.
    votes: dict[tuple, list[bool]] = defaultdict(list)
    for r in runs:
        votes[((r["task"], r["cohort"], r["sample_id"]), r["condition"])].append(r["correct"])
    fails: dict[str, set] = defaultdict(set)
    seen: dict[str, set] = defaultdict(set)
    for (sample, condition), results in votes.items():
        seen[condition].add(sample)
        if sum(results) * 2 <= len(results):
            fails[condition].add(sample)
    common = set.intersection(*[seen[c] for c in CONDITIONS]) if all(
        seen[c] for c in CONDITIONS) else set()
    if not common:
        out.append("_no sample was run by every condition yet_\n")
        return
    out.append(f"Jaccard overlap of the failure sets, over the {len(common)} samples "
               "every condition ran.\n")
    out.append("| | " + " | ".join(CONDITIONS) + " |")
    out.append("|---|" + "---|" * len(CONDITIONS))
    for a in CONDITIONS:
        cells = []
        for b in CONDITIONS:
            fa, fb = fails[a] & common, fails[b] & common
            cells.append("—" if a == b else
                         f"{len(fa & fb) / len(fa | fb):.2f}" if (fa | fb) else "0.00")
        out.append(f"| **{a}** | " + " | ".join(cells) + " |")
    out.append("")
    spread = Counter(sum(1 for c in CONDITIONS if s in fails[c]) for s in common)
    out.append("How many conditions fail the same sample: " +
               ", ".join(f"{k}→{spread[k]}" for k in range(len(CONDITIONS) + 1)) +
               f". All five fail {spread[len(CONDITIONS)]} of {len(common)} "
               f"({spread[len(CONDITIONS)]/len(common)*100:.0f}%).\n")
    fa = fails["M-Homo-Sol"] & common
    fb = fails["M-Hetero-Fixed"] & common
    if fa:
        out.append(f"Of the {len(fa)} samples the homogeneous committee fails, "
                   f"heterogeneous backends rescue **{len(fa - fb)}** and break "
                   f"**{len(fb - fa)}** that worked.\n")
        both = fa & fb
        if both:
            rescued = ", ".join(
                f"{c} {sum(1 for s in both if s in seen[c] and s not in fails[c])}/"
                f"{sum(1 for s in both if s in seen[c])}" for c in SINGLES)
            out.append(f"On the {len(both)} samples both committees fail, the single "
                       f"agents score: {rescued}.\n")


def table_stability(runs: list[dict], out: list[str]) -> None:
    out.append("## Table 6 — same input, same temperature, three repeats\n")
    votes: dict[tuple, list[str]] = defaultdict(list)
    for r in runs:
        votes[((r["task"], r["cohort"], r["sample_id"]), r["condition"])].append(r["decision"])
    out.append("| condition | samples with 3 repeats | all three agree | disagree | rate |")
    out.append("|---|---|---|---|---|")
    for condition in CONDITIONS:
        full = [v for (s, c), v in votes.items() if c == condition and len(v) == 3]
        if not full:
            continue
        same = sum(1 for v in full if len(set(v)) == 1)
        out.append(f"| {condition} | {len(full)} | {same} | {len(full)-same} | "
                   f"{(len(full)-same)/len(full)*100:.0f}% |")
    out.append("")
    out.append("Sampling is greedy in every condition. A benchmark number from a "
               "single run of this task carries this much noise before any "
               "difference between systems is measured.\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("results/main"))
    parser.add_argument("--data", type=Path,
                        default=Path("data/scientific_safety/plan_benchmark_v1"))
    parser.add_argument("--out", type=Path, default=Path("tables/results.md"))
    args = parser.parse_args()

    truth = load_truth(args.data)
    runs = load_runs(args.root, truth)
    if not runs:
        raise SystemExit(f"no predictions under {args.root}")
    cost = load_cost(args.root)

    out: list[str] = ["# Plan Benchmark v1 — results\n"]
    cohorts = sorted({(r["provenance"], r["cohort"]) for r in runs})
    out.append("Cohorts: " + "; ".join(f"`{c}` ({p})" for p, c in cohorts) + ".\n")
    out.append(f"{len(runs)} runs with a prediction.\n")
    table_main(runs, out)
    table_overfitting(runs, out)
    table_stratum(runs, out)
    table_cost(runs, cost, out)
    table_overlap(runs, out)
    table_stability(runs, out)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))
    print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
