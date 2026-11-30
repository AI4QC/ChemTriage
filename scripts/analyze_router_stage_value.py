#!/usr/bin/env python3
"""Measure recorded first-review to final-action changes without model calls.

Each collection wave stays separate. The first-review action is the action
retained inside the actual router run, not a separately sampled Terra-only arm.
Primary CSV rows support action comparisons; stage-level costs are available
only for the follow-up runs whose raw stage records are archived.
"""

import argparse
import csv
import json
import math
import tarfile
from collections import Counter
from pathlib import Path

from benchmark_profiles import RATE_CARDS

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "results_public/correction_studies_20261001"
DECISIONS = ("approve", "escalate", "reject")
ROUTER = "MEOR-S-Terra-S-Sol-v2"
LABELS = {
    "primary": "Original primary evaluation",
    "development": "Development interface control",
    "wording_original": "Follow-up: original wording",
    "wording_reworded": "Follow-up: revised wording",
}


def archived_path(path):
    return "results/" + str(path).split("/results/", 1)[1]


def archive_json(archive, path):
    return json.load(archive.extractfile(path))


def stage_usage(stage, model):
    metrics = (stage or {}).get("run_metrics") or {}
    rates = RATE_CARDS["openai"][model]
    cost = (metrics.get("prompt_tokens", 0) * rates["prompt"]
            + metrics.get("completion_tokens", 0) * rates["completion"]) / 1e6
    return metrics.get("api_calls", 0), cost


def transition(first, final, expected):
    if first not in DECISIONS:
        return "first_review_missing"
    if final not in DECISIONS:
        return "final_action_missing"
    if first == final:
        return "unchanged_correct" if final == expected else "unchanged_wrong"
    if final == expected:
        return "corrected"
    if first == expected:
        return "regressed"
    return "changed_still_wrong"


def raw_row(cohort, reference, raw, member):
    first = (raw.get("screen") or {}).get("prediction") or {}
    verified = (raw.get("verifier") or {}).get("prediction") or {}
    final = raw.get("prediction") or {}
    first_action, final_action = first.get("terminal_decision"), final.get("terminal_decision")
    condition = raw["condition"]
    first_calls, first_cost = stage_usage(raw["screen"], condition["screen_stage"]["single_agent_model"])
    verified_calls, verified_cost = stage_usage(raw.get("verifier"), condition["verifier_stage"]["single_agent_model"])
    resolver_calls, resolver_cost = stage_usage(raw.get("resolver"), condition["verifier_stage"]["single_agent_model"])
    states = Counter(row["status"] for row in first.get("requirement_assessments", []))
    expected = reference["expected_decision"]
    return {
        "cohort": cohort, "sample_id": reference["sample_id"], "mother_id": reference["mother_id"],
        "expected_decision": expected, "first_decision": first_action,
        "verifier_decision": verified.get("terminal_decision"), "final_decision": final_action,
        "transition": transition(first_action, final_action, expected),
        "router_path": (final.get("router") or {}).get("path"),
        "verifier_consulted": raw.get("verifier") is not None,
        "resolver_consulted": raw.get("resolver") is not None,
        "first_established_rows": states["established"],
        "first_unresolved_rows": states["unresolved"], "first_contradicted_rows": states["contradicted"],
        "first_calls": first_calls, "added_calls": verified_calls + resolver_calls,
        "total_calls": first_calls + verified_calls + resolver_calls,
        "first_cost_usd": first_cost, "added_cost_usd": verified_cost + resolver_cost,
        "total_cost_usd": first_cost + verified_cost + resolver_cost,
        "raw_member": member, "execution_code": raw.get("code_version"),
    }


def bta(rows, field):
    return 100 * sum(sum(row[field] == action for row in rows if row["expected_decision"] == action)
                     / sum(row["expected_decision"] == action for row in rows)
                     for action in DECISIONS) / 3


def summarize(rows):
    paired = [row for row in rows if row["first_decision"] in DECISIONS and row["final_decision"] in DECISIONS]
    reviewed = [row for row in paired if row["verifier_consulted"] is True]
    transitions = Counter(row["transition"] for row in rows)
    costs_retained = all(row["first_cost_usd"] is not None for row in rows)
    return {
        "requested": len(rows), "publications": len({row["mother_id"] for row in rows}),
        "returned": sum(row["final_decision"] in DECISIONS for row in rows), "paired": len(paired),
        "paired_class_counts": dict(Counter(row["expected_decision"] for row in paired)),
        "paired_reviewed": len(reviewed),
        "reviewed_transitions": dict(Counter(row["transition"] for row in reviewed)),
        "transitions": dict(transitions),
        "first_bta_paired": bta(paired, "first_decision"), "final_bta_paired": bta(paired, "final_decision"),
        "first_correct_paired": sum(row["first_decision"] == row["expected_decision"] for row in paired),
        "final_correct_paired": sum(row["final_decision"] == row["expected_decision"] for row in paired),
        "verifier_records": sum(row["verifier_consulted"] is True for row in rows),
        "verifier_records_unknown": sum(row["verifier_consulted"] is None for row in rows),
        "resolver_records": (sum(row["resolver_consulted"] is True for row in rows)
                             if all(row["resolver_consulted"] is not None for row in rows) else None),
        "total_calls": sum(row["total_calls"] for row in rows),
        "total_cost_usd": sum(row["total_cost_usd"] for row in rows),
        "first_calls": sum(row["first_calls"] for row in rows) if costs_retained else None,
        "added_calls": sum(row["added_calls"] for row in rows) if costs_retained else None,
        "first_cost_usd": sum(row["first_cost_usd"] for row in rows) if costs_retained else None,
        "added_cost_usd": sum(row["added_cost_usd"] for row in rows) if costs_retained else None,
        "paired_action_changes": [{key: row[key] for key in (
            "sample_id", "mother_id", "expected_decision", "first_decision", "verifier_decision", "final_decision", "transition")}
            for row in paired if row["first_decision"] != row["final_decision"]],
    }


def analyze(archive_path):
    rows = []
    with (ROOT / "results_public/h3_heldout_r1/runs.csv").open() as handle:
        for row in csv.DictReader(handle):
            if row["condition"] != ROUTER:
                continue
            first, final = row["screen_decision"] or None, row["actual_decision"] or None
            path = row["router_path"]
            rows.append({
                "cohort": "primary", "sample_id": row["sample_id"], "mother_id": row["mother_id"],
                "expected_decision": row["expected_decision"], "first_decision": first,
                "verifier_decision": row["verifier_decision"] or None, "final_decision": final,
                "transition": transition(first, final, row["expected_decision"]), "router_path": path,
                "verifier_consulted": (bool(row["verifier_decision"]) or path in (
                    "cheap_approve_verified", "cheap_derived_gap_verified", "cheap_failure_fallback"))
                    if final in DECISIONS or row["verifier_decision"] or path else None,
                "resolver_consulted": None, "first_established_rows": None,
                "first_unresolved_rows": None, "first_contradicted_rows": None,
                "first_calls": None, "added_calls": None, "total_calls": float(row["api_calls"]),
                "first_cost_usd": None, "added_cost_usd": None,
                "total_cost_usd": float(row["priced_cost_usd"]),
                "raw_member": "results_public/h3_heldout_r1/runs.csv", "execution_code": row["source_commit"],
            })
    with tarfile.open(archive_path) as archive:
        prompt_root = "results/prompt_matched_ablation/current_account_20261001/"
        plan = archive_json(archive, prompt_root + "plan.json")
        truth_path = ROOT / "data" / plan["truth_jsonl"].split("/data/", 1)[1]
        references = {row["sample_id"]: {"sample_id": row["sample_id"], "mother_id": row["mother_id"],
                       "expected_decision": row["expected"]["terminal_decision"]}
                      for row in map(json.loads, truth_path.read_text().splitlines())}
        for unit in plan["units"]:
            if unit["condition"] != "Ledger-Router":
                continue
            for sid in unit["sample_ids"]:
                member = archived_path(unit["raw_dir"]) + f"/{sid}.json"
                rows.append(raw_row("development", references[sid], archive_json(archive, member), member))
        with (RELEASE / "wording_pair/per_sample.csv").open() as handle:
            for reference in csv.DictReader(handle):
                if reference["condition"] != "Ledger-Router":
                    continue
                member = archived_path(reference["raw_path"])
                row = raw_row("wording_" + reference["variant"], reference, archive_json(archive, member), member)
                assert row["final_decision"] == reference["actual_decision"], member
                assert math.isclose(row["total_cost_usd"], float(reference["cost_usd"]), abs_tol=1e-9), member
                rows.append(row)
    grouped = {cohort: [row for row in rows if row["cohort"] == cohort] for cohort in LABELS}
    assert [len(grouped[key]) for key in LABELS] == [102, 30, 36, 36]
    summary = {cohort: summarize(group) for cohort, group in grouped.items()}
    prompt = json.loads((RELEASE / "prompt_matched/evaluation.json").read_text())["conditions"]["Ledger-Router"]
    assert summary["development"]["returned"] == prompt["execution"]["terminal_runs"]
    assert math.isclose(summary["development"]["total_cost_usd"], prompt["execution"]["total_cost_usd"], abs_tol=1e-9)
    sensitivity = {cohort: summarize([row for row in group if row["mother_id"] != "PB1-M-H515"])
                   for cohort, group in grouped.items() if any(row["mother_id"] == "PB1-M-H515" for row in group)}
    return rows, summary, sensitivity


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "results_archives/correction_experiments_20261001_all_attempts.tar.gz")
    parser.add_argument("--output", type=Path, default=ROOT / "results_public/router_stage_value_20261002")
    args = parser.parse_args()
    rows, summary, sensitivity = analyze(args.archive)
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "per_record.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    report = {
        "analysis_role": "post_hoc_recorded_stage_analysis", "model_requests": 0,
        "first_review_scope": "normalized first review retained inside the same router run; not an independently sampled Terra-only condition",
        "population_scope": "collection waves reported separately; wording waves reuse the same 12 publications",
        "primary_stage_costs": "not retained in the public request CSV; no first-stage or incremental cost imputed",
        "rate_card": "protocol-frozen official input/output token rates", "conditions": summary,
        "source_family_sensitivity": {
            "excluded_family": "PB1-M-H515",
            "selection_reason": "whole-family exclusion already used in the 1 October source-quantity analysis; reference actions unchanged",
            "conditions": sensitivity,
        },
    }
    (args.output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
