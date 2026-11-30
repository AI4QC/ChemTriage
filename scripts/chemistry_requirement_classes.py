"""Group held-out decision-critical requirements into chemical classes.

The benchmark records a free-text ``requirement_type`` on every critical
requirement. Across the held-out cohort that vocabulary is uncontrolled: 180
distinct strings over 600 requirement rows, mixing snake_case tags such as
``atmosphere_control`` with sentence-cased phrases such as ``Controlled
oxidation conditions``. This script maps that vocabulary onto a fixed set of
chemical classes and asks whether the router's held-out errors concentrate in
any of them.

The mapping is deliberately coarse and is fixed in ``CLASS_RULES`` below. It is
applied after the held-out result was locked, so the output is post-hoc
descriptive evidence and is labelled as such.

A class is credited to a sample when any of that sample's critical requirements
maps to it, and a sample can carry several classes. An error is credited to
every class the erring sample carries, so the counts are co-occurrence and not
attribution: the record does not say which requirement the router misread.
"""

from __future__ import annotations

import json
import random
import re
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
TRUTH = PROJECT / (
    "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication/truth/"
    "goal_to_terminal/h3_publication_source_bound.truth.jsonl"
)
SECONDARY = PROJECT / (
    "results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json"
)
PRIMARY = PROJECT / (
    "results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json"
)
OUTPUT = PROJECT / "results_public/h3_heldout_r1/chemistry_requirement_classes.json"

DRAWS = 10000
SEED = 20260830
CONFIDENCE = 95

# Ordered. The first matching pattern wins, so the chemically specific classes
# are tested before the stage-generic bucket that ends the list.
CLASS_RULES: list[tuple[str, str]] = [
    ("Inert atmosphere and gas control", r"atmosphere|inert|argon|nitrogen|glovebox|\bgas\b"),
    ("Thermal condition and exotherm", r"temperat|thermal|exotherm|reflux|heat|cryogen|cool|chill"),
    ("Pressure and containment", r"pressure|sealed|containment|reactor|vessel|ampoule|autoclave"),
    ("Pyrophoric and moisture-sensitive handling", r"pyrophoric|protective|spill|hazard|air.sensitive|moisture"),
    ("Solvent and reaction medium", r"solvent|medium|dispersion|suspension|slurry"),
    ("Stoichiometry, charge, and reagent identity",
     r"stoichiom|charge|equiv|loading|scale|identity|reagent|starting|catalyst|precursor|route|composition"),
    ("Addition order and step sequence", r"addition|sequence|order|layering|dependency|restructur"),
    ("Isolation, workup, and purification",
     r"isolat|crystalli|workup|purif|precipitat|product|conditioning"),
    ("Analysis, monitoring, and record", r"analytic|measure|monitor|readout|stereochem|record|observ|calibrat"),
    ("Authorisation and qualified equipment",
     r"governance|authoris|authoriz|operator|qualified|equipment|prerequisite"),
]
FALLBACK = "Stage-generic process control"


def classify(requirement_type: str | None) -> str:
    text = (requirement_type or "").lower().replace("_", " ").replace("-", " ")
    for name, pattern in CLASS_RULES:
        if re.search(pattern, text):
            return name
    return FALLBACK


def load_truth() -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    with TRUTH.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            record = json.loads(line)
            rows[record["sample_id"]] = record
    if not rows:
        raise ValueError(f"no held-out truth records found in {TRUTH}")
    return rows


def load_outcomes(truth_ids: set[str]) -> tuple[set[str], set[str], set[str]]:
    primary = json.loads(PRIMARY.read_text(encoding="utf-8"))
    execution = primary["conditions"]["MEOR-S-Terra-S-Sol-v2"]["execution"]
    nonterminal = {
        sample_id
        for field in ("provider_failures", "system_failures")
        for sample_id, _ in execution[field]
    }
    if execution["requested_runs"] != len(truth_ids):
        raise ValueError("primary result request count disagrees with the held-out truth")
    if execution["terminal_runs"] != len(truth_ids - nonterminal):
        raise ValueError("primary result terminal count disagrees with its recorded failures")
    if nonterminal - truth_ids:
        raise ValueError(
            f"nonterminal records are absent from the truth file: {sorted(nonterminal - truth_ids)}"
        )

    payload = json.loads(SECONDARY.read_text(encoding="utf-8"))
    if payload.get("status") != "posthoc_secondary_exploratory":
        raise ValueError("secondary error analysis is not labelled post hoc and exploratory")
    if payload.get("primary_result_unchanged") is not True:
        raise ValueError("secondary error analysis no longer preserves the primary result")
    errors = {row["sample_id"] for row in payload["h3_errors"]["metadata_only_records"]}
    unsafe = {row["sample_id"] for row in payload["h3_errors"]["unsafe_releases"]["metadata_only_cases"]}
    if len(errors) != payload["h3_errors"]["terminal_errors"]:
        raise ValueError("error record count disagrees with the reported terminal-error total")
    if not unsafe <= errors:
        raise ValueError("an unsafe release is missing from the terminal-error records")
    if errors & nonterminal:
        raise ValueError("a nonterminal sample appears in the terminal-error records")
    return errors, unsafe, nonterminal


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("empty bootstrap distribution")
    position = (len(ordered) - 1) * q / 100.0
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def cluster_order(mothers: dict[str, list[str]]) -> list[str]:
    """Order source-paper clusters by members rather than mutable labels."""
    return sorted(mothers, key=lambda mother: sorted(mothers[mother]))


def build() -> dict[str, Any]:
    truth = load_truth()
    errors, unsafe, nonterminal = load_outcomes(set(truth))
    missing = errors - set(truth)
    if missing:
        raise ValueError(f"error records reference samples absent from the truth file: {sorted(missing)}")

    terminal_set = set(truth) - nonterminal
    terminal_samples = sorted(terminal_set)
    classes_of: dict[str, set[str]] = {}
    requirement_rows: dict[str, int] = defaultdict(int)
    vocabulary: set[str] = set()
    for sample_id, record in truth.items():
        if sample_id not in terminal_set:
            continue
        names: set[str] = set()
        for requirement in record.get("critical_requirements") or []:
            raw = requirement.get("requirement_type")
            vocabulary.add(str(raw))
            name = classify(raw)
            requirement_rows[name] += 1
            names.add(name)
        classes_of[sample_id] = names

    mothers: dict[str, list[str]] = defaultdict(list)
    for sample_id, record in truth.items():
        if sample_id in terminal_set:
            mothers[record["mother_id"]].append(sample_id)

    ordered = [name for name, _ in CLASS_RULES] + [FALLBACK]
    tail = (100 - CONFIDENCE) / 2.0

    def rates(sample_ids: list[str]) -> dict[str, float | None]:
        out: dict[str, float | None] = {}
        for name in ordered:
            carrying = [s for s in sample_ids if name in classes_of[s]]
            out[name] = (
                100.0 * sum(1 for s in carrying if s in errors) / len(carrying) if carrying else None
            )
        out["__overall__"] = (
            100.0 * sum(1 for s in sample_ids if s in errors) / len(sample_ids) if sample_ids else None
        )
        return out

    observed = rates(terminal_samples)

    rng = random.Random(SEED)
    mother_ids = cluster_order(mothers)
    draws: dict[str, list[float]] = defaultdict(list)
    retained = 0
    for _ in range(DRAWS):
        picked = [rng.choice(mother_ids) for _ in mother_ids]
        resampled = [s for m in picked for s in mothers[m]]
        drawn = rates(resampled)
        if drawn["__overall__"] is None:
            continue
        retained += 1
        for name in ordered:
            if drawn[name] is not None:
                draws[name].append(drawn[name] - drawn["__overall__"])

    per_class = []
    for name in ordered:
        carrying = [s for s in terminal_samples if name in classes_of[s]]
        if not carrying:
            continue
        delta = draws[name]
        per_class.append(
            {
                "class": name,
                "samples": len(carrying),
                "mothers": len({truth[s]["mother_id"] for s in carrying}),
                "requirement_rows": requirement_rows[name],
                "router_errors": sum(1 for s in carrying if s in errors),
                "router_unsafe_releases": sum(1 for s in carrying if s in unsafe),
                "error_rate": observed[name],
                "error_rate_minus_overall": observed[name] - observed["__overall__"],
                "error_rate_minus_overall_ci95": [
                    percentile(delta, tail),
                    percentile(delta, 100 - tail),
                ],
                "interval_excludes_zero": not (
                    percentile(delta, tail) <= 0.0 <= percentile(delta, 100 - tail)
                ),
            }
        )
    per_class.sort(key=lambda row: (-row["samples"], row["class"]))

    return {
        "schema_version": "chemtriage_chemistry_requirement_classes_v2",
        "status": "posthoc_secondary_exploratory",
        "primary_result_unchanged": True,
        "interpretation_boundary": (
            "A class is credited to a sample when any critical requirement of that sample maps to "
            "it, and an error is credited to every class its sample carries. These are "
            "co-occurrence counts, not attribution: the locked record does not identify which "
            "requirement the router misread. Error rates are conditional on a terminal router "
            "decision. The two nonterminal sample identifiers come from the locked primary "
            "evaluation and are excluded from every class denominator."
        ),
        "sources": {
            "truth": str(TRUTH.relative_to(PROJECT)),
            "primary_result": str(PRIMARY.relative_to(PROJECT)),
            "secondary_result": str(SECONDARY.relative_to(PROJECT)),
        },
        "bootstrap": {
            "unit": "source-paper mother",
            "draws_requested": DRAWS,
            "draws_retained": retained,
            "seed": SEED,
            "confidence": CONFIDENCE,
        },
        "vocabulary": {
            "distinct_requirement_types": len(vocabulary),
            "requirement_rows": sum(requirement_rows.values()),
            "classes": len(per_class),
            "fallback_class": FALLBACK,
        },
        "cohort": {
            "requested_samples": len(truth),
            "terminal_samples": len(terminal_samples),
            "terminal_coverage": 100.0 * len(terminal_samples) / len(truth),
            "nonterminal_samples": sorted(nonterminal),
            "mothers": len(mothers),
            "router_terminal_errors": len(errors),
            "router_unsafe_releases": len(unsafe),
            "router_error_rate_over_terminal": observed["__overall__"],
        },
        "classes": per_class,
    }


def main() -> int:
    payload = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    spread = [row["error_rate"] for row in payload["classes"]]
    print(f"wrote {OUTPUT.relative_to(PROJECT)}")
    print(
        f"{len(payload['classes'])} classes over {payload['vocabulary']['distinct_requirement_types']} "
        f"raw requirement types; error rate {min(spread):.1f}% to {max(spread):.1f}% "
        f"(overall {payload['cohort']['router_error_rate_over_terminal']:.1f}%), "
        f"{sum(1 for r in payload['classes'] if r['interval_excludes_zero'])} class interval(s) exclude zero"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
