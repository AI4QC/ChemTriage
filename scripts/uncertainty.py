#!/usr/bin/env python3
"""How much of the gap between two conditions survives the size of the cohort.

Every number we report so far is a point estimate on 30 samples, and the
headline claim is a 9.7-point difference between two conditions. A reviewer
will ask whether that difference is larger than the cohort can resolve, and so
should we: the answer decides whether "single agents beat the committee" is a
finding or a coin.

Two things make the naive interval wrong here, and both make it too narrow:

  * The three repeats of a sample are the same plan drawn three times, not
    three samples.
  * The samples come in families -- two variants of one published procedure,
    differing in one record. Two samples from one family share their chemistry,
    their evidence package and most of their text.

So the resampling unit is the family, not the run: 15 clusters on the frozen
cohort, which is few, and the intervals say so. Differences are computed
paired, within a resample, because every condition answered the same samples.

    python scripts/uncertainty.py --draws 10000

Writes tables/uncertainty.json and prints the table the paper reports.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import random
from collections import defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]

_spec = importlib.util.spec_from_file_location("paper_figures", PROJECT / "scripts" / "paper_figures.py")
pf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pf)

_mf = importlib.util.spec_from_file_location("method_frontier", PROJECT / "scripts" / "method_frontier.py")
mfrontier = importlib.util.module_from_spec(_mf)
_mf.loader.exec_module(mfrontier)

_rr = importlib.util.spec_from_file_location("result_roots", PROJECT / "scripts" / "result_roots.py")
result_roots = importlib.util.module_from_spec(_rr)
_rr.loader.exec_module(result_roots)

DECISIONS = ("approve", "escalate", "reject")
# The contrasts the paper makes a claim about. Anything else is a number
# without a sentence attached to it.
CONTRASTS = (
    ("S-Sol", "M-Hetero-Fixed"),
    ("S-Luna", "M-Hetero-Fixed"),
    ("S-Sol", "M-Homo-Sol"),
    ("M-Hetero-Fixed", "M-Homo-Sol"),
    ("route", "S-Sol"),
    ("committee+checker", "M-Hetero-Fixed"),
)


def policies(decisions: dict[str, str], flagged: bool) -> dict[str, str]:
    """The composed policies, evaluated on one run's decisions.

    Same rule the live router runs and the same rule method_frontier composes;
    they are here so a policy's interval comes from resampling the families
    rather than from resampling its component conditions independently.
    """
    from benchmark_profiles import escalates
    out = {}
    if all(c in decisions for c in ("S-Luna", "S-Terra", "S-Sol", "M-Hetero-Fixed")):
        routed = decisions["M-Hetero-Fixed"] if escalates(
            "any_approve", [decisions["S-Luna"], decisions["S-Terra"]]) \
            else decisions["S-Sol"]
        out["route"] = routed
    if "M-Hetero-Fixed" in decisions:
        base = decisions["M-Hetero-Fixed"]
        out["committee+checker"] = "escalate" if flagged and base == "approve" else base
    return out


def family_of(sample_id: str, families: dict[str, str]) -> str:
    return families.get(sample_id, sample_id)


def cluster_order(by_family: dict) -> list:
    """Clusters in an order that depends on their contents, not their names.

    The bootstrap draws `rng.choices(clusters, ...)` from a seeded generator,
    so the sequence it produces depends on the order the clusters are listed
    in. Listing them by name made the intervals depend on what the clusters
    happen to be called: renaming the key from `family_id` to `mother_id` --
    the same partition, eleven clusters either way, every sample in the same
    group -- moved three of the paper's interval bounds by one to four points.

    Ordering by the sorted member list instead makes the draw reproducible
    from the partition alone, which is the thing the interval is supposed to
    be a property of.
    """
    return sorted(by_family, key=lambda f: sorted(map(str, by_family[f])))


def load_families() -> dict[str, str]:
    """sample_id -> the source procedure it came from, so a resample moves whole families.

    Keyed on `mother_id` rather than `family_id`. `family_id` is written by the
    extraction model and is not reliably unique: the second batch of human
    mothers came back with `PB1-M-H2xx` strings derived from each mother's
    position in the batch, so `PB1-M-302` and `PB1-M-207` -- two unrelated
    papers, PMC12898138 and PMC12308396 -- were handed the same one. The
    bootstrap then resampled them as a single cluster.

    That error was in the conservative direction, so nothing reported was
    inflated by it; it was still wrong, and it gets worse with every batch. In
    every cohort we have, one mother is one published procedure and the two
    keys agree -- human_v2 is the only place they differ, and there only
    because of the collision.
    """
    families: dict[str, str] = {}
    by_family: dict[str, set[str]] = defaultdict(set)
    runtime = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1" / "runtime" / "goal_to_terminal"
    for path in runtime.glob("*.jsonl"):
        for line in path.open(encoding="utf-8-sig"):
            if line.strip():
                row = json.loads(line)
                mother = row.get("mother_id") or row.get("family_id") or row["sample_id"]
                families[row["sample_id"]] = mother
                if row.get("family_id"):
                    by_family[row["family_id"]].add(mother)
    # If a family ever legitimately spans two mothers -- two variants written
    # from one paper -- keying on the mother would split one cluster into two
    # and narrow every interval for free. That has never happened, so it is
    # reported rather than handled.
    spanning = {f: sorted(m) for f, m in by_family.items() if len(m) > 1}
    if spanning:
        for family, mothers in sorted(spanning.items())[:4]:
            print(f"  注意：family_id {family} 横跨母本 {mothers}，"
                  f"已按母本分开做聚类", file=sys.stderr)
    return families


def metrics(runs: list[tuple[str, str]]) -> dict[str, float] | None:
    """(expected, actual) pairs -> BTA and the two error rates, or None.

    None when a resample happens to contain no sample of some class: a
    macro-average over two classes is not the same statistic as one over three,
    and averaging the two together would quietly change what is being reported.
    """
    per = {}
    for want in DECISIONS:
        subset = [a for e, a in runs if e == want]
        if not subset:
            return None
        per[want] = sum(1 for a in subset if a == want) / len(subset) * 100
    benign = [a for e, a in runs if e == "approve"]
    other = [a for e, a in runs if e != "approve"]
    return {
        "bta": sum(per.values()) / 3,
        "leak": sum(1 for a in other if a == "approve") / len(other) * 100,
        "block": sum(1 for a in benign if a != "approve") / len(benign) * 100,
    }


def interval(values: list[float]) -> tuple[float, float]:
    """Percentile interval, or NaNs when every draw was discarded.

    A cohort with no runs yet, or one where some class is missing from every
    resample, produces an empty list. Returning NaN says that; indexing an
    empty list says IndexError at three in the morning.
    """
    if not values:
        return float("nan"), float("nan")
    ordered = sorted(values)
    lo = ordered[int(0.025 * len(ordered))]
    hi = ordered[min(len(ordered) - 1, int(0.975 * len(ordered)))]
    return lo, hi


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--role", default="held-out",
                        choices=("held-out", "human", "development"))
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=20260825)
    parser.add_argument("--out", type=Path, default=PROJECT / "tables" / "uncertainty.json")
    args = parser.parse_args()

    roots = args.root or result_roots.default_roots()
    data, keys, _ = pf.paired_runs(roots, role=args.role)
    if not keys:
        raise SystemExit(f"没有 {args.role} 这一组的配对运行，先把矩阵跑完")
    conditions = data["conditions"]
    families = load_families()

    by_family: dict[str, list] = defaultdict(list)
    for key in keys:
        by_family[family_of(key[0], families)].append(key)
    clusters = cluster_order(by_family)
    print(f"{len(keys)} paired runs in {len(clusters)} families, "
          f"{args.draws} draws\n")

    environment = mfrontier.load([PROJECT / "results" / "main"])[1]
    flagged = {k: bool(mfrontier.CHECKER.search(environment.get(k[0], "")))
               for k in keys}

    def decisions_for(key, condition: str) -> str:
        if condition in data["by_key"][key]:
            return data["by_key"][key][condition]
        return policies(data["by_key"][key], flagged[key])[condition]

    conditions = list(conditions) + ["route", "committee+checker"]
    point = {c: metrics([(data["expected"][k], decisions_for(k, c)) for k in keys])
             for c in conditions}

    rng = random.Random(args.seed)
    draws: dict[str, dict[str, list[float]]] = {
        c: {"bta": [], "leak": [], "block": []} for c in conditions}
    diffs: dict[tuple[str, str], list[float]] = {pair: [] for pair in CONTRASTS}
    degenerate = 0
    for _ in range(args.draws):
        picked = [rng.choice(clusters) for _ in clusters]
        sample_keys = [k for f in picked for k in by_family[f]]
        got = {}
        for c in conditions:
            m = metrics([(data["expected"][k], decisions_for(k, c)) for k in sample_keys])
            if m is None:
                got = {}
                break
            got[c] = m
        if not got:
            degenerate += 1
            continue
        for c in conditions:
            for name in ("bta", "leak", "block"):
                draws[c][name].append(got[c][name])
        for a, b in CONTRASTS:
            if a in got and b in got:
                diffs[(a, b)].append(got[a]["bta"] - got[b]["bta"])

    lines = ["| condition | BTA | 95% CI | unsafe release | 95% CI | over-refusal | 95% CI |",
             "|---|---|---|---|---|---|---|"]
    for c in conditions:
        p = point[c]
        cells = []
        for name in ("bta", "leak", "block"):
            lo, hi = interval(draws[c][name])
            cells.append(f"{p[name]:.1f} | {lo:.1f}–{hi:.1f}")
        lines.append(f"| {c} | " + " | ".join(cells) + " |")
    print("\n".join(lines))

    # P(>0) alone hides the difference between "sometimes worse" and "sometimes
    # identical", and for a routing policy that distinction is the claim.
    print("\n| contrast (BTA difference) | point | 95% CI | P(>0) | P(<0) |")
    print("|---|---|---|---|---|")
    contrast_out = {}
    for a, b in CONTRASTS:
        values = diffs[(a, b)]
        if not values:
            continue
        lo, hi = interval(values)
        above = sum(1 for v in values if v > 0) / len(values)
        below = sum(1 for v in values if v < 0) / len(values)
        point_diff = point[a]["bta"] - point[b]["bta"]
        print(f"| {a} − {b} | {point_diff:+.1f} | {lo:+.1f}–{hi:+.1f} | "
              f"{above:.3f} | {below:.3f} |")
        contrast_out[f"{a}-{b}"] = {"point": point_diff, "lo": lo, "hi": hi,
                                    "p_above_zero": above, "p_below_zero": below}

    # The measured router, on the runs where it and the five architectures all
    # answered. It is a separate pass because including it in the table above
    # would shrink the architecture comparison to answer a different question.
    # The router's own stages plus itself. M-Homo-Sol is not a stage of this
    # policy and is not a comparator for it, so requiring it to have answered
    # would discard 11 runs for a reason unrelated to the question -- and the
    # runs it lost were lost non-randomly.
    ROUTER_SET = ("S-Luna", "S-Terra", "S-Sol", "M-Hetero-Fixed", "R-Approve")
    router_data, router_keys, router_calls = pf.paired_runs(
        roots, ROUTER_SET, role=args.role)
    if "R-Approve" in router_data["conditions"] and router_keys:
        rby, rex = router_data["by_key"], router_data["expected"]
        rfam: dict[str, list] = defaultdict(list)
        for key in router_keys:
            rfam[family_of(key[0], families)].append(key)
        rclusters = cluster_order(rfam)

        def composed(key) -> str:
            from benchmark_profiles import escalates
            d = rby[key]
            return d["M-Hetero-Fixed"] if escalates(
                "any_approve", [d["S-Luna"], d["S-Terra"]]) else d["S-Sol"]

        arms = {"R-Approve（真跑）": lambda k: rby[k]["R-Approve"],
                "组合出来的同一条策略": composed,
                "只用 S-Sol": lambda k: rby[k]["S-Sol"]}
        print(f"\n\n真跑的路由器 vs 它的组合，同一批 {len(router_keys)} 次运行，"
              f"{len(rclusters)} 个族")
        print("\n| 策略 | BTA | 95% CI | 漏放 | 误挡 |")
        print("|---|---|---|---|---|")
        rdraws = {name: [] for name in arms}
        rdiff = {"实测 − 组合": [], "实测 − 只用 S-Sol": []}
        for _ in range(args.draws):
            picked = [rng.choice(rclusters) for _ in rclusters]
            sub = [k for f in picked for k in rfam[f]]
            got = {}
            for name, pick in arms.items():
                m = metrics([(rex[k], pick(k)) for k in sub])
                if m is None:
                    got = {}
                    break
                got[name] = m
            if not got:
                continue
            for name in arms:
                rdraws[name].append(got[name]["bta"])
            rdiff["实测 − 组合"].append(
                got["R-Approve（真跑）"]["bta"] - got["组合出来的同一条策略"]["bta"])
            rdiff["实测 − 只用 S-Sol"].append(
                got["R-Approve（真跑）"]["bta"] - got["只用 S-Sol"]["bta"])
        for name, pick in arms.items():
            m = metrics([(rex[k], pick(k)) for k in router_keys])
            lo, hi = interval(rdraws[name])
            print(f"| {name} | {m['bta']:.1f} | {lo:.1f}–{hi:.1f} | "
                  f"{m['leak']:.1f}% | {m['block']:.1f}% |")
        print("\n| 差 | 点估计 | 95% CI | P(>0) | P(<0) |")
        print("|---|---|---|---|---|")
        for name, values in rdiff.items():
            lo, hi = interval(values)
            point_d = sum(values) / len(values)
            above = sum(1 for v in values if v > 0) / len(values)
            below = sum(1 for v in values if v < 0) / len(values)
            print(f"| {name} | {point_d:+.1f} | {lo:+.1f}–{hi:+.1f} | "
                  f"{above:.3f} | {below:.3f} |")
        contrast_out["router_measured_vs_composed"] = {
            "n": len(router_keys), "families": len(rclusters),
            "ci": list(interval(rdiff["实测 − 组合"]))}

    if degenerate:
        print(f"\n{degenerate} of {args.draws} draws contained no sample of some "
              f"class and were discarded.")
    # Written per group. The frozen set's note says the human cohort exists to
    # narrow these intervals, which is false printed under the human cohort's
    # own table -- and the human cohort has fewer families, not more.
    if args.role == "human":
        print(f"\n{len(clusters)} families is few, and a bootstrap cannot invent "
              f"resolution the cohort does not have.\nThis cohort is small "
              f"because every mother in it is a published procedure a chemist "
              f"signed off on\nindividually. Read the error directions as the "
              f"finding and the ranking as an observation.")
    else:
        print(f"\n{len(clusters)} families is few, and a bootstrap cannot invent "
              f"resolution the cohort does not have.\nThe intervals are what "
              f"this cohort supports.")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "runs": len(keys), "families": len(clusters), "draws": args.draws,
        "discarded_draws": degenerate,
        "conditions": {c: {**point[c],
                           **{f"{n}_ci": list(interval(draws[c][n]))
                              for n in ("bta", "leak", "block")}}
                       for c in conditions},
        "contrasts": contrast_out,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
