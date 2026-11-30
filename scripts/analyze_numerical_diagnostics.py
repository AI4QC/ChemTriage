#!/usr/bin/env python3
"""Recompute numerical-diagnostic counts from released decision tables."""

import argparse
import csv
import itertools
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results/numerical_diagnostics"
STATES = {"approve": "established", "escalate": "unresolved", "reject": "contradicted"}
VARIANTS = ("numeric_literals", "same_unit_expression", "alternate_unit",
            "omission_implicit", "omission_explicit")


def exact_cluster_interval(rows, expected, variant, baseline):
    """Enumerate the eight-source paired bootstrap, retaining within-source repeats."""
    paired = defaultdict(dict)
    for row in rows:
        if row["expected_decision"] == expected and row["variant"] in (variant, baseline):
            paired[(row["mother_id"], row["repeat"])][row["variant"]] = int(row["actual_decision"] == "approve")
    mothers = sorted({key[0] for key in paired})
    if len(mothers) != 8 or len(paired) != 24 or any(set(v) != {variant, baseline} for v in paired.values()):
        raise ValueError("Expected paired records for eight sources and three repeats")
    differences = [sum(v[variant] - v[baseline] for key, v in paired.items() if key[0] == mother)
                   for mother in mothers]
    distribution = Counter()
    for draw in itertools.combinations_with_replacement(range(8), 8):
        multiplicities = Counter(draw)
        weight = math.factorial(8)
        for count in multiplicities.values():
            weight //= math.factorial(count)
        distribution[sum(differences[index] for index in draw)] += weight

    def percentile(q):
        cumulative = 0
        for value, weight in sorted(distribution.items()):
            cumulative += weight
            if cumulative >= q * 8**8:
                return 100 * value / 24
        raise ValueError("Incomplete bootstrap distribution")

    return {"difference_pp": 100 * sum(differences) / 24,
            "ci95_exact_percentile_pp": [percentile(0.025), percentile(0.975)]}


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def analyze(whole, isolated):
    if len(whole) != 384 or len(isolated) != 128:
        raise ValueError("Expected 384 whole-plan and 128 isolated judgments")
    if len({(r["reviewer"], r["sample_id"], r["repeat"]) for r in whole}) != 384:
        raise ValueError("Whole-plan reviewer, record and repeat keys must be unique")
    if len({(r["reviewer"], r["sample_id"]) for r in isolated}) != 128:
        raise ValueError("Isolated reviewer and record keys must be unique")
    if len({r["mother_id"] for r in whole}) != 8:
        raise ValueError("Expected eight source publications")
    for row in whole:
        if row["expected_decision"] not in STATES or row["actual_decision"] not in STATES:
            raise ValueError("Unexpected whole-plan decision")
    for row in isolated:
        if row["expected_state"] not in STATES.values() or row["actual_state"] not in STATES.values():
            raise ValueError("Unexpected quantity state")
        if row["correct"] != str(row["actual_state"] == row["expected_state"]):
            raise ValueError("Stored quantity correctness disagrees with the states")
    whole_keys = {(r["mother_id"], r["sample_id"], r["variant"], STATES[r["expected_decision"]]) for r in whole}
    isolated_keys = {(r["mother_id"], r["sample_id"], r["variant"], r["expected_state"]) for r in isolated}
    if len(whole_keys) != 64 or whole_keys != isolated_keys:
        raise ValueError("Whole-plan and isolated records do not share the same inherited states")
    result = {"whole_plan": {}, "quantity_only": {}}
    for reviewer in ("Sol ledger", "ChemTriage follow-up"):
        rows = [r for r in whole if r["reviewer"] == reviewer]
        if len(rows) != 192 or any(r["measurement_status"] != "terminal" for r in rows):
            raise ValueError(f"Unexpected whole-plan returns for {reviewer}")
        groups = {}
        for expected in STATES:
            for variant in VARIANTS:
                subset = [r for r in rows if r["expected_decision"] == expected and r["variant"] == variant]
                if not subset:
                    continue
                if len(subset) != 24:
                    raise ValueError(f"Unexpected group size: {reviewer}, {expected}, {variant}")
                counts = Counter(r["actual_decision"] for r in subset)
                groups[f"{expected}/{variant}"] = {k: counts[k] for k in STATES}
        recalls = []
        for expected in STATES:
            subset = [r for r in rows if r["expected_decision"] == expected]
            recalls.append(sum(r["actual_decision"] == expected for r in subset) / len(subset))
        by_sample = defaultdict(list)
        for row in rows:
            by_sample[row["sample_id"]].append(row)
        if len(by_sample) != 64 or any(len(v) != 3 for v in by_sample.values()):
            raise ValueError(f"Expected 64 records with three repeats for {reviewer}")
        result["whole_plan"][reviewer] = {
            "correct": sum(r["actual_decision"] == r["expected_decision"] for r in rows),
            "returned": len(rows), "balanced_accuracy_percent": 100 * sum(recalls) / 3,
            "unstable_records": sum(len({r["actual_decision"] for r in v}) > 1 for v in by_sample.values()),
            "by_reference_and_representation": groups,
            "paired_approval_differences": {
                f"{expected}/{variant}": exact_cluster_interval(rows, expected, variant, baseline)
                for expected, variant, baseline in (
                    ("approve", "same_unit_expression", "numeric_literals"),
                    ("approve", "alternate_unit", "numeric_literals"),
                    ("escalate", "omission_explicit", "omission_implicit"),
                    ("reject", "same_unit_expression", "numeric_literals"),
                    ("reject", "alternate_unit", "numeric_literals"),
                )
            },
        }
    for reviewer in ("Sol", "Terra"):
        rows = [r for r in isolated if r["reviewer"] == reviewer]
        if len(rows) != 64 or any(r["returned"] != "True" for r in rows):
            raise ValueError(f"Unexpected isolated returns for {reviewer}")
        groups = {}
        for state in STATES.values():
            for variant in VARIANTS:
                subset = [r for r in rows if r["expected_state"] == state and r["variant"] == variant]
                if not subset:
                    continue
                if len(subset) != 8:
                    raise ValueError(f"Unexpected isolated group size: {reviewer}, {state}, {variant}")
                groups[f"{state}/{variant}"] = {
                    "correct": sum(r["actual_state"] == state for r in subset), "returned": len(subset)}
        result["quantity_only"][reviewer] = {
            "correct": sum(r["actual_state"] == r["expected_state"] for r in rows),
            "returned": len(rows), "by_state_and_representation": groups,
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Output JSON file")
    args = parser.parse_args()
    result = analyze(read_rows(DATA / "whole_plan_decisions.csv"), read_rows(DATA / "quantity_states.csv"))
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
