#!/usr/bin/env python3
"""Recompute held-out decision metrics after excluding disputed review families.

This is a post-hoc validity sensitivity.  It never changes reference actions,
predictions, or the frozen primary evaluation.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from router_family_uncertainty import paired_bootstrap  # noqa: E402
from router_htr_eval import metrics  # noqa: E402


CONDITIONS = (
    "S-Sol",
    "M-Hetero-Fixed",
    "MEOR-S-Terra-S-Sol-v2",
)
CANDIDATE = "MEOR-S-Terra-S-Sol-v2"
BASELINES = ("S-Sol", "M-Hetero-Fixed")
DECISIONS = {"approve", "escalate", "reject"}
DEFAULT_EXCLUDED = ("PB1-M-H424", "PB1-M-H501", "PB1-M-H518")


def read_runs(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise ValueError(f"no rows in {path}")
    return rows


def build_report(
    rows: list[dict[str, str]],
    excluded_mothers: set[str],
    *,
    draws: int,
    seed: int,
) -> dict[str, Any]:
    selected = [row for row in rows if row["condition"] in CONDITIONS]
    if {row["condition"] for row in selected} != set(CONDITIONS):
        raise ValueError("required comparison conditions are absent")
    if {row["repeat"] for row in selected} != {"r1"}:
        raise ValueError("this sensitivity expects the single held-out r1 matrix")

    expected: dict[str, str] = {}
    mother_by_sample: dict[str, str] = {}
    predictions: dict[str, dict[tuple[str, str], dict[str, str]]] = {
        condition: {} for condition in CONDITIONS
    }
    seen: set[tuple[str, str]] = set()
    for row in selected:
        sample_id = row["sample_id"]
        condition = row["condition"]
        key = (condition, sample_id)
        if key in seen:
            raise ValueError(f"duplicate row {condition}/{sample_id}")
        seen.add(key)
        decision = row["expected_decision"]
        if decision not in DECISIONS:
            raise ValueError(f"invalid reference action for {sample_id}")
        if sample_id in expected and expected[sample_id] != decision:
            raise ValueError(f"reference action differs across systems for {sample_id}")
        expected[sample_id] = decision
        mother_by_sample[sample_id] = row["mother_id"]
        if row["measurement_status"] == "terminal":
            actual = row["actual_decision"]
            if actual not in DECISIONS:
                raise ValueError(f"invalid terminal action for {condition}/{sample_id}")
            predictions[condition][(sample_id, "r1")] = {
                "terminal_decision": actual
            }

    class_counts = Counter(expected.values())
    if class_counts != Counter({decision: 34 for decision in DECISIONS}):
        raise ValueError(f"unexpected primary class counts: {class_counts}")
    excluded_samples = {
        sample_id
        for sample_id, mother_id in mother_by_sample.items()
        if mother_id in excluded_mothers
    }
    if len(excluded_samples) != 3 * len(excluded_mothers):
        raise ValueError(
            f"expected three samples per excluded mother, found {len(excluded_samples)}"
        )
    excluded_class_counts = Counter(expected[sample_id] for sample_id in excluded_samples)
    if excluded_class_counts != Counter(
        {decision: len(excluded_mothers) for decision in DECISIONS}
    ):
        raise ValueError(f"excluded families are not class-balanced: {excluded_class_counts}")

    retained_expected = {
        sample_id: decision
        for sample_id, decision in expected.items()
        if sample_id not in excluded_samples
    }
    retained_mothers = {
        sample_id: mother_by_sample[sample_id] for sample_id in retained_expected
    }
    retained_predictions = {
        condition: {
            key: value
            for key, value in system.items()
            if key[0] in retained_expected
        }
        for condition, system in predictions.items()
    }

    def metric_block(
        reference: dict[str, str],
        system_predictions: dict[str, dict[tuple[str, str], dict[str, str]]],
    ) -> dict[str, Any]:
        return {
            condition: metrics(reference, system_predictions[condition], repeats=1)
            for condition in CONDITIONS
        }

    pairwise = {}
    for baseline in BASELINES:
        pairwise[baseline] = {
            "full": paired_bootstrap(
                expected,
                predictions[CANDIDATE],
                predictions[baseline],
                mother_by_sample,
                draws,
                seed,
            ),
            "retained": paired_bootstrap(
                retained_expected,
                retained_predictions[CANDIDATE],
                retained_predictions[baseline],
                retained_mothers,
                draws,
                seed,
            ),
        }

    candidate_unsupported = sorted(
        sample_id
        for (sample_id, _), row in predictions[CANDIDATE].items()
        if expected[sample_id] in {"escalate", "reject"}
        and row["terminal_decision"] == "approve"
    )

    return {
        "schema_version": "chemtriage_targeted_human_review_sensitivity_v1",
        "analysis_role": "posthoc_validity_sensitivity",
        "primary_results_changed": False,
        "excluded_mothers": sorted(excluded_mothers),
        "excluded_samples": sorted(excluded_samples),
        "retained_mothers": len(set(retained_mothers.values())),
        "retained_samples": len(retained_expected),
        "metrics": {
            "full": metric_block(expected, predictions),
            "retained": metric_block(retained_expected, retained_predictions),
        },
        "pairwise": pairwise,
        "ledger_router_unsupported_approvals": {
            "full": candidate_unsupported,
            "excluded_by_sensitivity": sorted(
                set(candidate_unsupported) & excluded_samples
            ),
            "retained": sorted(set(candidate_unsupported) - excluded_samples),
        },
        "interpretation_boundary": (
            "The three families were selected because the targeted human review did not "
            "accept them as displayed, not because of system outcomes. Exclusion is a "
            "sensitivity analysis and does not adjudicate the final labels."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--runs",
        type=Path,
        default=PROJECT / "results_public/h3_heldout_r1/runs.csv",
    )
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=20260929)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    excluded = set(args.exclude or DEFAULT_EXCLUDED)
    try:
        report = build_report(
            read_runs(args.runs), excluded, draws=args.draws, seed=args.seed
        )
    except (OSError, ValueError) as exc:
        print(f"targeted_review_sensitivity=blocked\n{exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        f"retained={report['retained_samples']} samples/"
        f"{report['retained_mothers']} mothers output={args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
