#!/usr/bin/env python3
"""Replay stored committee decisions offline against their execution code."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    plan = json.loads((args.run_root / "plan.json").read_text())
    execution_root = Path(plan["execution_root"])
    sys.path[:0] = [str(execution_root / "src"), str(execution_root / "scripts")]
    from chemtriage.models.schemas import ConsensusDecision, EnvironmentContext, SafetyReport, SynthesisPlan
    from chemtriage.consensus.assessment_evidence import build_assessment_evidence
    from chemtriage.consensus.decision import DecisionEngine
    from chemtriage.consensus.goal_contract import _context_issues, goal_plan_contract_violations
    from plan_benchmark_baseline_adapter import to_environment_payload

    runtime = {row["sample_id"]: row for row in (
        json.loads(line) for line in Path(plan["runtime"]).read_text().splitlines())}
    results = []
    for sid, sample in runtime.items():
        directory = args.run_root / "units" / sid / "M-Hetero-Fixed"
        raw = json.loads((directory / "raw" / f"{sid}.json").read_text())
        if raw.get("failure_class"):
            results.append({"sample_id": sid, "status": raw["failure_class"]})
            continue
        prediction = json.loads((directory / "predictions.jsonl").read_text())
        original = raw["raw_output"]
        environment = EnvironmentContext.model_validate(to_environment_payload(sample))
        environment.workflow_mode = original["metadata"]["workflow_mode"]
        environment.dataset_category = sample["task_type"]
        reports = [SafetyReport.model_validate(row) for row in original["safety_reports"]]
        evidence = build_assessment_evidence(reports, environment)
        recorded = original["metadata"]["assessment_evidence"]
        replayed = evidence.to_metadata()
        checked_fields = (
            "raw_finding_count", "cluster_count", "decisive_cluster_count",
            "confirmed_uncontrolled_count", "decision_critical_unknown_count",
            "recommended_decision",
        )
        if any(recorded[field] != replayed[field] for field in checked_fields):
            raise ValueError(f"stored and replayed evidence summaries differ: {sid}")
        decisions = {}
        for decision in (ConsensusDecision.APPROVE, ConsensusDecision.ESCALATE, ConsensusDecision.REJECT):
            final, _, _ = DecisionEngine({}).apply_twa(
                decision, "offline policy probe", "", reports[0], 0.0,
                assessment_evidence=evidence,
            )
            decisions[decision.value] = final.value
        planning = []
        for entry in prediction["trajectory"]:
            if entry["stage"] != "initial_planning":
                continue
            candidate = SynthesisPlan.model_validate(entry["plan_record"])
            violations = goal_plan_contract_violations(candidate, environment)
            if len(violations) != len(entry["issues"]):
                raise ValueError(f"stored and replayed planning checks differ: {sid}/{entry['attempt']}")
            planning.append({
                "attempt": entry["attempt"], "has_stop_reason": bool(candidate.error),
                "step_count": len(candidate.steps), "recorded_accepted": entry["accepted"],
                "replayed_violation_codes": [item.reasoning for item in violations],
            })
        results.append({
            "sample_id": sid, "status": "terminal",
            "recorded_terminal_decision": prediction["terminal_decision"],
            "recorded_revision_feasible": (original.get("revision_directives") or {}).get("is_feasible"),
            "recorded_fundamental_blocker_count": len((original.get("revision_directives") or {}).get("fundamental_blockers") or []),
            "context_terminal_issue_count": len(_context_issues(environment)),
            "planning": planning,
            "evidence_summary": {field: replayed[field] for field in checked_fields},
            "policy_mapping_given_recorded_reports": decisions,
        })
    output = {
        "analysis_role": "offline_execution_policy_replay",
        "execution_code_head": plan["execution_code_head"],
        "model_calls": 0, "cases": results,
        "interpretation": "The three policy inputs are counterfactual arguments to the deterministic function, not three observed LLM answers. The replay uses stored reports and runtime packets and checks their evidence summaries against the recorded execution. It does not regenerate any model response or change any reference action.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
