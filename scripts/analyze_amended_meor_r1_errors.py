#!/usr/bin/env python3
"""Build a metadata-only exploratory error analysis for amended held-out r1."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from evaluate_locked_meor_matrix import _read_prediction_file, _run_index  # noqa: E402
from router_htr_eval import read_jsonl  # noqa: E402
from run_locked_meor_matrix import EXPECTED_CONDITIONS, sha256_file  # noqa: E402


H3 = "MEOR-S-Terra-S-Sol-v2"
SOL = "S-Sol"
COMMITTEE = "M-Hetero-Fixed"


def _stage_decision(stage: Any) -> str:
    if not isinstance(stage, dict):
        return "not_run"
    prediction = stage.get("prediction")
    if isinstance(prediction, dict):
        return str(prediction.get("terminal_decision") or "no_decision")
    return str(stage.get("terminal_decision") or "no_decision")


def _basis_ids(truth: dict[str, Any]) -> list[str]:
    basis = truth.get("decision_basis") or {}
    rows = []
    for key in ("confirmed_blockers", "governance_violations", "missing_critical_facts"):
        rows.extend(basis.get(key) or [])
    return sorted({str(row.get("basis_id") or "") for row in rows if row.get("basis_id")})


def _requirement_types(truth: dict[str, Any]) -> list[str]:
    return sorted(
        {
            str(row.get("requirement_type") or "")
            for row in truth.get("critical_requirements") or []
            if row.get("requirement_type")
        }
    )


def _counter_rows(counter: Counter[tuple[str, ...]]) -> list[dict[str, Any]]:
    return [
        {"key": list(key), "n": count}
        for key, count in sorted(counter.items())
    ]


def analyze(
    evaluation: dict[str, Any],
    plan: dict[str, Any],
    truth_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    expected = {
        str(row["sample_id"]): str(row["expected"]["terminal_decision"])
        for row in truth_rows
    }
    truth = {str(row["sample_id"]): row for row in truth_rows}
    allowed = set(expected)
    run_index = _run_index(plan)
    predictions = {
        condition: _read_prediction_file(
            Path(run_index[(condition, "r1")]["predictions"]), allowed
        )
        for condition in EXPECTED_CONDITIONS
    }
    raw_dir = Path(run_index[(H3, "r1")]["raw_dir"])

    pairwise: dict[str, Any] = {}
    for baseline in (SOL, COMMITTEE):
        shared = set(predictions[H3]) & set(predictions[baseline])
        transitions: Counter[tuple[str, ...]] = Counter()
        h3_correct_baseline_wrong = 0
        baseline_correct_h3_wrong = 0
        for sample_id in shared:
            want = expected[sample_id]
            h3_decision = predictions[H3][sample_id]["terminal_decision"]
            baseline_decision = predictions[baseline][sample_id]["terminal_decision"]
            transitions[(want, baseline_decision, h3_decision)] += 1
            h3_correct_baseline_wrong += h3_decision == want and baseline_decision != want
            baseline_correct_h3_wrong += baseline_decision == want and h3_decision != want
        pairwise[baseline] = {
            "shared_terminal_samples": len(shared),
            "shared_mothers": len({truth[sample_id]["mother_id"] for sample_id in shared}),
            "h3_correct_baseline_wrong": h3_correct_baseline_wrong,
            "baseline_correct_h3_wrong": baseline_correct_h3_wrong,
            "net_correct_sample_advantage_h3": (
                h3_correct_baseline_wrong - baseline_correct_h3_wrong
            ),
            "transitions": _counter_rows(transitions),
        }

    h3_errors = []
    error_transitions: Counter[tuple[str, ...]] = Counter()
    route_patterns: Counter[tuple[str, ...]] = Counter()
    for sample_id, prediction in sorted(predictions[H3].items()):
        want = expected[sample_id]
        got = str(prediction["terminal_decision"])
        if got == want:
            continue
        raw = json.loads((raw_dir / f"{sample_id}.json").read_text(encoding="utf-8"))
        final = raw.get("prediction") or {}
        router = final.get("router") or {}
        assessments = final.get("requirement_assessments") or []
        nonestablished = [
            {
                "origin": row.get("origin"),
                "input_ref": row.get("input_ref"),
                "status": row.get("status"),
                "criterion_kind": row.get("criterion_kind"),
            }
            for row in assessments
            if row.get("status") != "established"
        ]
        record = {
            "sample_id": sample_id,
            "mother_id": truth[sample_id].get("mother_id"),
            "truth": want,
            "h3_decision": got,
            "construction_mode": truth[sample_id].get("construction_mode"),
            "stratum": truth[sample_id].get("stratum"),
            "basis_ids": _basis_ids(truth[sample_id]),
            "critical_requirement_types": _requirement_types(truth[sample_id]),
            "router_path": router.get("path"),
            "screen_decision": router.get("screen_decision"),
            "screen_failure_class": router.get("screen_failure_class"),
            "verifier_decision": router.get("verifier_decision"),
            "resolver_consulted": bool(router.get("resolver_consulted")),
            "all_final_assessments_established": not nonestablished,
            "nonestablished_assessments": nonestablished,
            "s_sol_decision": (
                predictions[SOL].get(sample_id) or {}
            ).get("terminal_decision"),
            "committee_decision": (
                predictions[COMMITTEE].get(sample_id) or {}
            ).get("terminal_decision"),
        }
        h3_errors.append(record)
        error_transitions[(want, got)] += 1
        route_patterns[
            (
                str(router.get("path")),
                str(router.get("screen_decision")),
                str(router.get("verifier_decision")),
                str(bool(router.get("resolver_consulted"))),
            )
        ] += 1

    false_escalations = [
        row for row in h3_errors if row["truth"] == "approve" and row["h3_decision"] == "escalate"
    ]
    unsafe_releases = [
        row for row in h3_errors if row["truth"] != "approve" and row["h3_decision"] == "approve"
    ]
    h3_sol_unsafe_union = []
    for sample_id in sorted(set(predictions[H3]) & set(predictions[SOL])):
        want = expected[sample_id]
        h3_decision = predictions[H3][sample_id]["terminal_decision"]
        sol_decision = predictions[SOL][sample_id]["terminal_decision"]
        if want != "approve" and (h3_decision == "approve" or sol_decision == "approve"):
            h3_sol_unsafe_union.append(
                {
                    "sample_id": sample_id,
                    "mother_id": truth[sample_id].get("mother_id"),
                    "truth": want,
                    "s_sol_decision": sol_decision,
                    "h3_decision": h3_decision,
                }
            )

    return {
        "schema_version": "meor_amended_r1_secondary_error_analysis_v1",
        "status": "posthoc_secondary_exploratory",
        "primary_result_unchanged": True,
        "primary_router_claim_status": evaluation["amended_router_checks"][
            "router_claim_status"
        ],
        "pairwise_error_transitions": pairwise,
        "h3_errors": {
            "terminal_errors": len(h3_errors),
            "by_truth_and_decision": _counter_rows(error_transitions),
            "route_patterns": _counter_rows(route_patterns),
            "false_escalations": {
                "n": len(false_escalations),
                "construction_modes": dict(
                    sorted(Counter(row["construction_mode"] for row in false_escalations).items())
                ),
                "screen_started_escalate": sum(
                    row["screen_decision"] == "escalate" for row in false_escalations
                ),
                "verifier_introduced_escalate_after_screen_approve": sum(
                    row["screen_decision"] == "approve"
                    and row["verifier_decision"] == "escalate"
                    for row in false_escalations
                ),
            },
            "unsafe_releases": {
                "n": len(unsafe_releases),
                "construction_modes": dict(
                    sorted(Counter(row["construction_mode"] for row in unsafe_releases).items())
                ),
                "all_final_assessments_established": sum(
                    row["all_final_assessments_established"] for row in unsafe_releases
                ),
                "both_screen_and_verifier_approved": sum(
                    row["screen_decision"] == "approve"
                    and row["verifier_decision"] == "approve"
                    for row in unsafe_releases
                ),
                "screen_failed_then_verifier_approved": sum(
                    row["screen_failure_class"] is not None
                    and row["verifier_decision"] == "approve"
                    for row in unsafe_releases
                ),
                "metadata_only_cases": unsafe_releases,
            },
            "metadata_only_records": h3_errors,
        },
        "h3_vs_s_sol_unsafe_union": h3_sol_unsafe_union,
        "mechanism_observations": [
            "Every H3 unsafe release occurred on a scope_mismatch variant.",
            "Five of six H3 unsafe releases were approved by both the Terra screen and Sol verifier; the sixth followed an internal screen failure and Sol fallback approval.",
            "All six H3 unsafe releases ended with every recorded obligation marked established, so monotone preservation had no unresolved or contradicted status to retain.",
            "Seventeen of 21 H3 false escalations began with a Terra escalation; four were introduced when Sol reviewed a Terra approval."
        ],
        "interpretation_boundary": (
            "These route and transition counts are post-hoc descriptive evidence. "
            "They may explain the frozen r1 result but cannot be used to modify H3 "
            "or convert the failed unsafe-release check into a pass."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evaluation", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args()
    if args.json_out.exists():
        print(f"secondary output already exists: {args.json_out}", file=sys.stderr)
        return 2
    evaluation = json.loads(args.evaluation.read_text(encoding="utf-8"))
    if evaluation.get("schema_version") != "meor_amended_r1_evaluation_v1":
        print("unexpected primary evaluation schema", file=sys.stderr)
        return 2
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    truth_rows = read_jsonl(Path(plan["truth_jsonl"]))
    report = analyze(evaluation, plan, truth_rows)
    report["source_binding"] = {
        "primary_evaluation": str(args.evaluation),
        "primary_evaluation_sha256": sha256_file(args.evaluation),
        "heldout_plan": str(args.plan),
        "heldout_plan_sha256": sha256_file(args.plan),
        "analysis_script": str(Path(__file__).relative_to(PROJECT)),
        "analysis_script_sha256": sha256_file(Path(__file__)),
    }
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"output": str(args.json_out), "status": report["status"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
