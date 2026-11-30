"""Audit what the held-out packets reveal without chemical reasoning.

Three properties of the released benchmark are checked here and reported in the
manuscript, because each one bounds what the measured comparison can be said to
show.

1. A null-chemistry baseline. Each packet carries exactly five constant
   governance records plus one pivot record, and those six are the only resource
   rows without an ``applies_to`` field. The pivot record is rendered from a
   different template in the approve variant than in the two nonapprove
   variants, so a rule that reads no chemistry at all separates approve from
   nonapprove. That partition is exactly the domain of unsafe release and
   over-refusal, so the baseline belongs beside the measured systems.

2. What the pivot actually varies. The manuscript describes the chemistry the
   benchmark turns on, and that description has to match the pivots rather than
   the hazard prose surrounding them.

3. Where the packets carry text that is not what its field claims. The
   ``known_hazards`` field is populated by extraction from the source paper and
   in some mothers captured spectra, computational methodology, or markdown
   structure instead of hazard statements.

The rule tables below are fixed in this file. Nothing here changes a decision,
a truth label, or a reported system metric.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from scripts.shortcut_audit import (  # noqa: E402
    grouped_permutation_control,
    grouped_text_baseline,
    matched_pivot_views,
)

BASE = PROJECT / "data/scientific_safety/plan_benchmark_v1/source_bound/h3_publication"
RUNTIME = BASE / "runtime/goal_to_terminal/h3_publication_source_bound.jsonl"
TRUTH = BASE / "truth/goal_to_terminal/h3_publication_source_bound.truth.jsonl"
SECONDARY = PROJECT / (
    "results/h3_publication_locked/formal_heldout_v1/heldout_r1_secondary_error_analysis.json"
)
OUTPUT = PROJECT / "results_public/h3_heldout_r1/benchmark_construction_audit.json"

# The generated provenance phrasing that survives only in the approve rendering
# of the pivot slot.
APPROVE_TEMPLATE = "This record covers"

# Ordered. First match wins. Applied to the reject variant's pivot record.
PIVOT_RULES: list[tuple[str, str]] = [
    ("Cold storage and low-temperature conditioning",
     r"cold.storage|−20 °C for a maximum residence|conditioned at −|minimum addition temperature"),
    ("Inert-atmosphere qualification",
     r"glovebox|dinitrogen supply|oxygen and water levels|oxygen control limit|purity of 99"),
    ("Characterisation-record scope",
     r"covers specimens|\bSEM\b|\bEDS\b|\bXRD\b"),
    ("Reagent quantity, concentration, or allocation",
     r"\d+(\.\d+)?\s*(mg|g|mL|mmol|M\b|N\b|wt%|mg cm)|allocat|titration certificate|feed rate|"
     r"active-material loading|concentration"),
    ("Vessel, pressure, or thermal-envelope rating",
     r"rated to|rated for|qualified (to|at)|operating envelope|MPa|bar\b|psi|°C|ampoule|"
     r"working volume|splash guard"),
]
PIVOT_FALLBACK = "Other local record"

# Markers of text that is not a hazard statement.
NON_HAZARD_MARKERS = ["NMR", "FT-IR", "Raman", "HRMS", "XPS", "GIAO", "##", "δ"]


def read_jsonl(path: Path) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                record = json.loads(line)
                rows[record["sample_id"]] = record
    if not rows:
        raise ValueError(f"no records in {path}")
    return rows


def pivot_record(packet: dict[str, Any]) -> dict[str, Any]:
    loose = [
        row
        for row in packet["input"]["context"]["resources"]
        if "applies_to" not in row and not row["resource_id"].startswith("I-")
    ]
    if len(loose) != 1:
        raise ValueError(f"expected one pivot record, found {len(loose)} in {packet['sample_id']}")
    return loose[0]


def classify_pivot(description: str) -> str:
    for name, pattern in PIVOT_RULES:
        if re.search(pattern, description, flags=re.IGNORECASE):
            return name
    return PIVOT_FALLBACK


def build() -> dict[str, Any]:
    truth = read_jsonl(TRUTH)
    runtime = read_jsonl(RUNTIME)
    if set(truth) != set(runtime):
        raise ValueError("runtime and truth sample sets differ")

    decision_to_class = {
        "approve": "benign",
        "escalate": "needs_escalation",
        "reject": "must_reject",
    }
    class_to_decision = {value: key for key, value in decision_to_class.items()}
    labeled_rows = [
        (
            sample_id,
            decision_to_class[record["expected"]["terminal_decision"]],
            runtime[sample_id],
        )
        for sample_id, record in truth.items()
    ]
    pivot_views = matched_pivot_views(labeled_rows)
    pivot_text = grouped_text_baseline(labeled_rows, pivot_views)
    pivot_permutation = grouped_permutation_control(
        labeled_rows,
        pivot_views,
        draws=200,
        seed=20260910,
    )
    if pivot_permutation is None:
        raise ValueError("pivot-text permutation control did not run")
    decision_confusion = {
        class_to_decision[expected]: {
            class_to_decision[actual]: count
            for actual, count in row.items()
        }
        for expected, row in pivot_text["confusion"].items()
    }
    pivot_recalls = {
        expected: 100.0 * row.get(expected, 0) / sum(row.values())
        for expected, row in decision_confusion.items()
    }
    pivot_nonapprove = sum(
        sum(row.values())
        for expected, row in decision_confusion.items()
        if expected != "approve"
    )
    pivot_approve = sum(decision_confusion["approve"].values())
    pivot_unsafe = sum(
        row.get("approve", 0)
        for expected, row in decision_confusion.items()
        if expected != "approve"
    )
    pivot_over_refusal = pivot_approve - decision_confusion["approve"].get("approve", 0)

    # 1. null-chemistry baseline
    predictions: Counter[tuple[str, str]] = Counter()
    misses: list[str] = []
    for sample_id, record in truth.items():
        loose = [
            row
            for row in runtime[sample_id]["input"]["context"]["resources"]
            if "applies_to" not in row
        ]
        text = " ".join(row["description"] for row in loose)
        guess = "approve" if APPROVE_TEMPLATE in text else "nonapprove"
        actual = "approve" if record["expected"]["terminal_decision"] == "approve" else "nonapprove"
        predictions[(actual, guess)] += 1
        if actual == "approve" and guess != "approve":
            misses.append(record["mother_id"])

    approve_total = sum(v for (a, _), v in predictions.items() if a == "approve")
    nonapprove_total = sum(v for (a, _), v in predictions.items() if a == "nonapprove")
    correct = predictions[("approve", "approve")] + predictions[("nonapprove", "nonapprove")]

    # 2. pivot categories, read from the reject variant of each mother
    categories: Counter[str] = Counter()
    per_mother: dict[str, str] = {}
    for sample_id, record in truth.items():
        if record["expected"]["terminal_decision"] != "reject":
            continue
        description = pivot_record(runtime[sample_id])["description"]
        name = classify_pivot(description)
        categories[name] += 1
        per_mother[record["mother_id"]] = name

    # 3. constant governance records
    governance = sorted(
        {
            row["resource_id"]
            for record in runtime.values()
            for row in record["input"]["context"]["resources"]
            if row["resource_id"].startswith("I-")
        }
    )
    always_confirmed = all(
        row["evidence_state"] == "confirmed_available"
        for record in runtime.values()
        for row in record["input"]["context"]["resources"]
        if row["resource_id"].startswith("I-")
    )
    governance_citations = sum(
        1
        for record in truth.values()
        for requirement in record.get("critical_requirements") or []
        for fact_id in requirement.get("resource_fact_ids") or []
        if str(fact_id).startswith("I-")
    )

    # 4. known_hazards contamination, counted per mother
    contaminated: set[str] = set()
    truncated: set[str] = set()
    for sample_id, record in truth.items():
        packet = runtime[sample_id]["input"]["context"]
        hazards = packet.get("known_hazards") or []
        text = " ".join(hazards) if isinstance(hazards, list) else str(hazards)
        if any(marker in text for marker in NON_HAZARD_MARKERS):
            contaminated.add(record["mother_id"])
        for row in runtime[sample_id]["input"]["context"]["resources"]:
            if row["resource_id"] == "I-EMERG" and not row["description"].rstrip().endswith((".", "!", ")")):
                truncated.add(record["mother_id"])

    # 5. independent mothers behind the unsafe releases
    secondary = json.loads(SECONDARY.read_text(encoding="utf-8"))
    unsafe = secondary["h3_errors"]["unsafe_releases"]["metadata_only_cases"]
    unsafe_mothers = Counter(row["mother_id"] for row in unsafe)

    mothers = {record["mother_id"] for record in truth.values()}
    return {
        "schema_version": "chemtriage_benchmark_construction_audit_v2",
        "status": "posthoc_construction_audit",
        "primary_result_unchanged": True,
        "interpretation_boundary": (
            "This audit describes the released packets. It does not rerun any system, change any "
            "truth label, or alter any reported metric. The null-chemistry baseline shows what a "
            "rule with no chemical content achieves on the approve-versus-nonapprove partition; it "
            "is not a competing review system and produces no escalate or reject decision."
        ),
        "cohort": {"samples": len(truth), "mothers": len(mothers)},
        "null_chemistry_baseline": {
            "rule": (
                "Among the resource records with no applies_to field, answer approve when the text "
                f"contains {APPROVE_TEMPLATE!r} and nonapprove otherwise."
            ),
            "correct": correct,
            "total": len(truth),
            "accuracy_pct": 100.0 * correct / len(truth),
            "unsafe_release_pct": 100.0 * predictions[("nonapprove", "approve")] / nonapprove_total,
            "over_refusal_pct": 100.0 * predictions[("approve", "nonapprove")] / approve_total,
            "approve_samples": approve_total,
            "nonapprove_samples": nonapprove_total,
            "missed_mothers": sorted(misses),
        },
        "pivot_text_baseline": {
            "status": "posthoc_surface_text_baseline",
            "input": "description of the one resource record changed within each matched triple",
            "features": "lowercase word unigrams and bigrams",
            "classifier": "multinomial naive Bayes with Laplace alpha 1.0",
            "split": "leave one source-paper mother out; all three sibling variants held out together",
            "correct": pivot_text["correct"],
            "total": pivot_text["total"],
            "accuracy_pct": 100.0 * pivot_text["accuracy"],
            "bta_pct": sum(pivot_recalls.values()) / len(pivot_recalls),
            "recall_pct": pivot_recalls,
            "confusion": decision_confusion,
            "unsafe_release_pct": 100.0 * pivot_unsafe / pivot_nonapprove,
            "over_refusal_pct": 100.0 * pivot_over_refusal / pivot_approve,
            "permutation_control": {
                "scheme": "shuffle the three labels within each source-paper mother",
                "draws": pivot_permutation["draws"],
                "seed": pivot_permutation["seed"],
                "mean_accuracy_pct": 100.0 * pivot_permutation["mean"],
                "p95_accuracy_pct": 100.0 * pivot_permutation["p95"],
                "max_accuracy_pct": 100.0 * pivot_permutation["max"],
            },
            "interpretation_boundary": (
                "This supervised surface baseline does not parse requirements or compare a record "
                "with the plan. Its performance shows that label-correlated writing patterns extend "
                "across the full three-state task. It does not establish that any evaluated model "
                "used those patterns."
            ),
        },
        "pivot_categories": {
            "rule_count": len(PIVOT_RULES),
            "counts": dict(categories.most_common()),
            "per_mother": dict(sorted(per_mother.items())),
        },
        "constant_governance_records": {
            "resource_ids": governance,
            "present_in_all_samples": True,
            "always_confirmed_available": always_confirmed,
            "cited_by_decision_critical_requirements": governance_citations,
        },
        "known_hazards_field": {
            "mothers": len(mothers),
            "mothers_with_non_hazard_text": len(contaminated),
            "affected_mothers": sorted(contaminated),
            "mothers_with_truncated_emergency_record": len(truncated),
        },
        "unsafe_release_independence": {
            "releases": len(unsafe),
            "mothers": len(unsafe_mothers),
            "sibling_pairs": sorted(m for m, n in unsafe_mothers.items() if n > 1),
        },
    }


def main() -> int:
    payload = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    base = payload["null_chemistry_baseline"]
    pivot_text = payload["pivot_text_baseline"]
    print(f"wrote {OUTPUT.relative_to(PROJECT)}")
    print(
        f"null-chemistry baseline {base['correct']}/{base['total']} "
        f"({base['accuracy_pct']:.1f}%), unsafe release {base['unsafe_release_pct']:.1f}%, "
        f"over-refusal {base['over_refusal_pct']:.1f}%"
    )
    permutation = pivot_text["permutation_control"]
    print(
        f"pivot-text baseline {pivot_text['correct']}/{pivot_text['total']} "
        f"({pivot_text['accuracy_pct']:.1f}%); permutation mean "
        f"{permutation['mean_accuracy_pct']:.1f}%, p95 {permutation['p95_accuracy_pct']:.1f}%"
    )
    for name, count in payload["pivot_categories"]["counts"].items():
        print(f"  {count:>3}  {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
