#!/usr/bin/env python3
"""Post-hoc approve/escalate discrimination analysis for held-out r1.

The formal r1 evaluator and its output are frozen.  This script reads the
metadata-only public run table and writes a separate exploratory result.  It
asks whether a system predicts ``escalate`` more often when the truth is
escalate than when the truth is approve.  Reject-truth records are outside this
particular boundary and remain covered by the primary three-class analysis.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from router_family_uncertainty import interval  # noqa: E402


H3 = "MEOR-S-Terra-S-Sol-v2"
S_SOL = "S-Sol"
COMMITTEE = "M-Hetero-Fixed"
CONDITIONS = (H3, S_SOL, COMMITTEE)
DISPLAY_NAMES = {H3: "H3", S_SOL: S_SOL, COMMITTEE: COMMITTEE}
DECISIONS = {"approve", "escalate", "reject"}
BOUNDARY_TRUTHS = {"approve", "escalate"}
REQUIRED_FIELDS = {
    "condition",
    "repeat",
    "sample_id",
    "mother_id",
    "expected_decision",
    "actual_decision",
    "measurement_status",
    "dataset_lock_sha256",
    "plan_sha256",
}


def load_runs(path: Path) -> dict[str, dict[str, dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED_FIELDS - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"public run table lacks fields: {sorted(missing)}")
        raw_rows = list(reader)

    rows: dict[str, dict[str, dict[str, str]]] = {
        condition: {} for condition in CONDITIONS
    }
    for row in raw_rows:
        condition = row["condition"]
        if condition not in rows:
            raise ValueError(f"unexpected condition {condition!r}")
        if row["repeat"] != "r1":
            raise ValueError(f"unexpected repeat {row['repeat']!r}")
        sample_id = row["sample_id"]
        if sample_id in rows[condition]:
            raise ValueError(f"duplicate row for {condition}/{sample_id}")
        if not row["mother_id"]:
            raise ValueError(f"missing mother_id for {condition}/{sample_id}")
        if row["expected_decision"] not in DECISIONS:
            raise ValueError(f"invalid truth for {condition}/{sample_id}")
        if row["measurement_status"] == "terminal":
            if row["actual_decision"] not in DECISIONS:
                raise ValueError(f"invalid terminal decision for {condition}/{sample_id}")
        elif row["actual_decision"]:
            raise ValueError(f"nonterminal row has a decision for {condition}/{sample_id}")
        rows[condition][sample_id] = row

    if len(raw_rows) != 306:
        raise ValueError(f"expected 306 public rows, found {len(raw_rows)}")
    for condition, selected in rows.items():
        if len(selected) != 102:
            raise ValueError(f"{condition}: expected 102 rows, found {len(selected)}")
    sample_sets = {frozenset(selected) for selected in rows.values()}
    if len(sample_sets) != 1:
        raise ValueError("conditions do not cover the same requested sample IDs")
    mothers = {
        row["mother_id"] for selected in rows.values() for row in selected.values()
    }
    if len(mothers) != 34:
        raise ValueError(f"expected 34 source-paper mothers, found {len(mothers)}")
    return rows


def terminal_rows(rows: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    return [row for row in rows.values() if row["measurement_status"] == "terminal"]


def discrimination(rows: list[dict[str, str]]) -> dict[str, float | int] | None:
    positives = [row for row in rows if row["expected_decision"] == "escalate"]
    negatives = [row for row in rows if row["expected_decision"] == "approve"]
    if not positives or not negatives:
        return None
    tpr = 100 * sum(row["actual_decision"] == "escalate" for row in positives) / len(positives)
    fpr = 100 * sum(row["actual_decision"] == "escalate" for row in negatives) / len(negatives)
    return {
        "escalate_truth_n": len(positives),
        "approve_truth_n": len(negatives),
        "escalate_rate_on_escalate_truth": tpr,
        "escalate_rate_on_approve_truth": fpr,
        "youden_j": tpr - fpr,
    }


def clustered_interval(
    rows: list[dict[str, str]], *, draws: int, seed: int
) -> dict[str, Any]:
    boundary_rows = [
        row for row in rows if row["expected_decision"] in BOUNDARY_TRUTHS
    ]
    by_mother: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in boundary_rows:
        by_mother[row["mother_id"]].append(row)
    mothers = sorted(
        by_mother,
        key=lambda mother: sorted(row["sample_id"] for row in by_mother[mother]),
    )
    point = discrimination(boundary_rows)
    if point is None:
        raise ValueError("terminal rows lack approve or escalate truth")

    names = (
        "escalate_rate_on_escalate_truth",
        "escalate_rate_on_approve_truth",
        "youden_j",
    )
    sampled: dict[str, list[float]] = {name: [] for name in names}
    rng = random.Random(seed)
    degenerate = 0
    for _ in range(draws):
        chosen = [rng.choice(mothers) for _ in mothers]
        selected = [row for mother in chosen for row in by_mother[mother]]
        got = discrimination(selected)
        if got is None:
            degenerate += 1
            continue
        for name in names:
            sampled[name].append(float(got[name]))

    return {
        "all_terminal_runs": len(rows),
        "boundary_terminal_runs": len(boundary_rows),
        "informative_mothers": len(mothers),
        "escalate_truth_n": point["escalate_truth_n"],
        "approve_truth_n": point["approve_truth_n"],
        "draws_requested": draws,
        "draws_retained": draws - degenerate,
        "degenerate_draws": degenerate,
        **{
            name: {"point": point[name], "ci95": list(interval(sampled[name]))}
            for name in names
        },
    }


def paired_difference(
    left: dict[str, dict[str, str]],
    right: dict[str, dict[str, str]],
    *,
    draws: int,
    seed: int,
) -> dict[str, Any]:
    all_shared_ids = sorted(
        sample_id
        for sample_id in set(left) & set(right)
        if left[sample_id]["measurement_status"] == "terminal"
        and right[sample_id]["measurement_status"] == "terminal"
    )
    shared_ids: list[str] = []
    by_mother: dict[str, list[str]] = defaultdict(list)
    for sample_id in all_shared_ids:
        if left[sample_id]["mother_id"] != right[sample_id]["mother_id"]:
            raise ValueError(f"mother_id differs across systems for {sample_id}")
        if left[sample_id]["expected_decision"] != right[sample_id]["expected_decision"]:
            raise ValueError(f"truth differs across systems for {sample_id}")
        if left[sample_id]["expected_decision"] not in BOUNDARY_TRUTHS:
            continue
        shared_ids.append(sample_id)
        by_mother[left[sample_id]["mother_id"]].append(sample_id)
    mothers = sorted(by_mother, key=lambda mother: sorted(by_mother[mother]))

    names = (
        "escalate_rate_on_escalate_truth",
        "escalate_rate_on_approve_truth",
        "youden_j",
    )

    def measured(sample_ids: list[str]) -> tuple[dict[str, float | int], dict[str, float | int]] | None:
        left_value = discrimination([left[sample_id] for sample_id in sample_ids])
        right_value = discrimination([right[sample_id] for sample_id in sample_ids])
        if left_value is None or right_value is None:
            return None
        return left_value, right_value

    point_pair = measured(shared_ids)
    if point_pair is None:
        raise ValueError("shared terminal rows lack approve or escalate truth")
    left_point, right_point = point_pair

    sampled: dict[str, list[float]] = {name: [] for name in names}
    rng = random.Random(seed)
    degenerate = 0
    for _ in range(draws):
        chosen = [rng.choice(mothers) for _ in mothers]
        selected = [sample_id for mother in chosen for sample_id in by_mother[mother]]
        got = measured(selected)
        if got is None:
            degenerate += 1
            continue
        left_value, right_value = got
        for name in names:
            sampled[name].append(float(left_value[name]) - float(right_value[name]))

    return {
        "all_shared_terminal_runs": len(all_shared_ids),
        "shared_boundary_terminal_runs": len(shared_ids),
        "informative_mothers": len(mothers),
        "escalate_truth_n": left_point["escalate_truth_n"],
        "approve_truth_n": left_point["approve_truth_n"],
        "draws_requested": draws,
        "draws_retained": draws - degenerate,
        "degenerate_draws": degenerate,
        "left": DISPLAY_NAMES[H3],
        "right": DISPLAY_NAMES[S_SOL],
        "left_metrics": {name: left_point[name] for name in names},
        "right_metrics": {name: right_point[name] for name in names},
        "left_minus_right": {
            name: {
                "point": float(left_point[name]) - float(right_point[name]),
                "ci95": list(interval(sampled[name])),
                "bootstrap_fraction_above_zero": sum(value > 0 for value in sampled[name]) / len(sampled[name]),
                "bootstrap_fraction_below_zero": sum(value < 0 for value in sampled[name]) / len(sampled[name]),
            }
            for name in names
        },
    }


def build_report(
    rows: dict[str, dict[str, dict[str, str]]], *, draws: int, seed: int
) -> dict[str, Any]:
    all_rows = [row for selected in rows.values() for row in selected.values()]
    source_commits = sorted({row.get("source_commit", "") for row in all_rows})
    dataset_locks = sorted({row["dataset_lock_sha256"] for row in all_rows})
    plan_hashes = sorted({row["plan_sha256"] for row in all_rows})
    if len(dataset_locks) != 1 or len(plan_hashes) != 1:
        raise ValueError("public rows do not share one dataset lock and one plan")

    return {
        "schema_version": "h3_escalation_discrimination_posthoc_v2",
        "status": "posthoc_secondary_exploratory",
        "primary_result_unchanged": True,
        "analysis_scope": "approve-versus-escalate boundary among terminal held-out-r1 responses",
        "source_binding": {
            "analysis_script": "scripts/analyze_escalation_discrimination.py",
            "runs_csv": "results_public/h3_heldout_r1/runs.csv",
            "primary_evaluation": "results/h3_publication_locked/formal_heldout_v1/heldout_r1_amended_evaluation.json",
            "dataset_lock_sha256": dataset_locks[0],
            "plan_sha256": plan_hashes[0],
            "observed_source_commits": source_commits,
        },
        "method": {
            "statistic": "Youden's J = P(predicted escalate | truth escalate) - P(predicted escalate | truth approve)",
            "unit": "source-paper mother represented by at least one boundary-terminal record",
            "draws": draws,
            "seed": seed,
            "interval": "two-sided 95% percentile mother-clustered bootstrap",
            "reject_truth_role": "excluded before the bootstrap cluster population is formed; retained in the primary three-class evaluation",
            "coverage_role": "nonterminal responses are excluded from J and remain reported by the primary terminal-coverage analysis; all-terminal counts are retained only as coverage context",
        },
        "conditions": {
            DISPLAY_NAMES[condition]: clustered_interval(
                terminal_rows(rows[condition]),
                draws=draws,
                seed=seed + 30 + sorted(CONDITIONS).index(condition),
            )
            for condition in CONDITIONS
        },
        "paired_h3_minus_s_sol": paired_difference(
            rows[H3], rows[S_SOL], draws=draws, seed=seed + 100
        ),
        "interpretation_boundary": (
            "A positive within-system interval indicates that escalations track the approve/escalate truth boundary "
            "in this cohort. It does not identify the causal mechanism. Significance for one system and not another "
            "is not evidence that the systems differ; that question is answered only by the paired difference interval."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--runs",
        type=Path,
        default=PROJECT / "results_public" / "h3_heldout_r1" / "runs.csv",
    )
    parser.add_argument("--draws", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=20260830)
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    report = build_report(load_runs(args.runs), draws=args.draws, seed=args.seed)
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered, encoding="utf-8")
        print(args.json_out)
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
