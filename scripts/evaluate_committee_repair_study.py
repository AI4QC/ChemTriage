#!/usr/bin/env python3
"""Summarize actual committee JSON, failures, spend and mother-paired changes."""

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

from evaluate_amended_meor_r1 import _add_checker_usage, _checker_token_pair  # noqa: E402
from evaluate_locked_meor_matrix import BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, _failure_class, _raw_usage  # noqa: E402
from export_locked_meor_public import _aggregate_stage_metrics, _measurement, _prediction_rows  # noqa: E402
from prepare_committee_repair_study import CONDITIONS, PROFILE, SCHEMA  # noqa: E402
from router_family_uncertainty import paired_bootstrap, paired_scalar_bootstrap  # noqa: E402
from router_htr_eval import DECISIONS, metrics, read_jsonl  # noqa: E402


def initial_opinions(raw: dict, prediction: dict) -> dict:
    payload = raw.get("raw_output") or {}
    metadata = payload.get("metadata") or {}
    partial = payload.get("partial_state") or {}
    planning = metadata.get("goal_planning_trace") or partial.get("goal_planning_trace") or [
        entry for entry in prediction.get("trajectory", []) if entry.get("stage") == "initial_planning"
    ]
    rounds = metadata.get("revision_trace") or partial.get("revision_trace") or [
        entry for entry in prediction.get("trajectory", []) if entry.get("stage") == "arbitration_revision"
    ]
    first = planning[0] if planning else {}
    plan = first.get("plan_record") or {}
    first_round = rounds[0] if rounds else {}
    # A planning trace's normalized "decision" can be the FINAL decision. Use
    # its actual plan.error as the stopping opinion; never infer a label from it.
    return {
        "initial_planning_recorded": bool(planning),
        "initial_stop_reason": plan.get("error"),
        "initial_plan_step_count": len(plan.get("steps") or []) if planning else None,
        "initial_plan_accepted": first.get("accepted"),
        "initial_committee_decision": first_round.get("round_decision", first_round.get("decision")),
        "initial_committee_opinion": first_round or None,
    }


def measured_usage(raw: dict, log_path: Path, sid: str) -> dict:
    usage = _raw_usage(raw, PROFILE)
    tokens = _aggregate_stage_metrics(raw)
    problems = []
    if not raw.get("run_metrics"):
        problems.append("missing_run_metrics")
    if not log_path.is_file():
        problems.append("missing_checker_log")
    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines() if log_path.is_file() else []
    logged = Counter()
    for index, line in enumerate(lines):
        if "Inconsistency Checker" in line and "Response via LiteLLM" in line:
            try:
                logged[_checker_token_pair(lines, index, log_path)] += 1
            except ValueError as exc:
                problems.append(str(exc))
    recorded = Counter(
        (int(call.get("prompt_tokens") or 0), int(call.get("completion_tokens") or 0))
        for call in tokens.get("calls", []) if call.get("agent_key") == "inconsistency_checker"
    )
    tracked = (tokens.get("by_agent") or {}).get("inconsistency_checker") or {}
    tracked_calls = int(tracked.get("api_calls") or 0)
    if tracked_calls > sum(recorded.values()):
        # Older telemetry without per-call entries is sufficient only when
        # all logged checker calls are already represented by the aggregate.
        if (tracked_calls == sum(logged.values())
                and int(tracked.get("prompt_tokens") or 0) == sum(pair[0] * n for pair, n in logged.items())
                and int(tracked.get("completion_tokens") or 0) == sum(pair[1] * n for pair, n in logged.items())):
            recorded = logged.copy()
        else:
            problems.append("checker_aggregate_cannot_be_matched_to_logged_calls")
            recorded = logged.copy()
    corrections: dict = {}
    for (prompt, completion), count in (logged - recorded).items():
        for _ in range(count):
            _add_checker_usage(corrections, sid, prompt, completion)
    correction = corrections.get(sid) or {}
    return {
        "api_calls": usage["api_calls"] + correction.get("api_calls", 0),
        "cost_usd": usage["cost_usd"] + correction.get("cost_usd", 0),
        "elapsed_seconds": usage["elapsed_seconds"],
        "prompt_tokens": int(tokens.get("prompt_tokens") or 0) + int(correction.get("prompt_tokens", 0)),
        "completion_tokens": int(tokens.get("completion_tokens") or 0) + int(correction.get("completion_tokens", 0)),
        "checker_api_calls_added": int(correction.get("api_calls", 0)),
        "checker_cost_usd_added": correction.get("cost_usd", 0),
        "accounting_complete": not problems, "accounting_problems": problems,
    }


def collect_rows(plan: dict, truth_rows: list[dict], execution: dict | None = None) -> list[dict]:
    if plan.get("schema_version") != SCHEMA:
        raise ValueError("unexpected committee repair plan schema")
    truth = {row["sample_id"]: row for row in truth_rows}
    if len(truth) != len(truth_rows):
        raise ValueError("truth contains duplicate sample IDs")
    outcomes = {(row["condition"], row["sample_id"]): row for row in (execution or {}).get("outcomes", [])}
    rows = []
    seen = set()
    for unit in plan["units"]:
        condition, sid = unit["condition"], unit["sample_id"]
        if (condition, sid) in seen:
            raise ValueError(f"duplicate unit: {condition}/{sid}")
        seen.add((condition, sid))
        reference = truth[sid]
        if reference.get("mother_id") != unit["mother_id"]:
            raise ValueError(f"truth/plan mother differs: {sid}")
        expected = reference["expected"]["terminal_decision"]
        if expected not in DECISIONS:
            raise ValueError(f"invalid truth decision: {sid}")
        prediction = _prediction_rows(Path(unit["predictions"]), {sid}).get(sid)
        raw_path = Path(unit["raw_dir"]) / f"{sid}.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.is_file() else None
        outcome = outcomes.get((condition, sid), {})
        status, failure = _measurement(prediction, raw)
        # Failed raw outputs can carry synthetic ESCALATE/REJECT. They are
        # execution evidence, never chemistry predictions, even if a JSONL row
        # was also written. Preserve the conflicting row for inspection below.
        raw_failure = _failure_class(raw or {})
        if raw_failure:
            status, failure = _measurement(None, raw)
        elif raw is None:
            status = "missing_raw"
            if outcome.get("launcher_error"):
                status, failure = "launcher_error", outcome["launcher_error"]
            elif execution is not None and (condition, sid) not in outcomes:
                status = "not_submitted"
        elif prediction is not None and prediction.get("terminal_decision") not in DECISIONS:
            status, failure = "system_failure", "invalid_terminal_decision"
        problems = []
        if raw is not None:
            source = str(raw.get("code_version") or "")
            if not source or source.endswith("-dirty") or not unit["execution_code_head"].startswith(source):
                problems.append("execution_code_version_differs_or_missing")
            if raw.get("sample_id") != sid:
                problems.append("raw_sample_id_differs")
            payload = raw.get("condition") or (raw.get("run_metrics") or {}).get("condition") or {}
            profile = plan["execution_versions"][condition]["profile"]
            if any(payload.get(key) != value for key, value in profile.items()):
                problems.append("recorded_profile_differs")
            if payload.get("max_output_tokens") != plan["generation"]["max_output_tokens"]:
                problems.append("recorded_output_token_limit_differs")
            recorded_metrics = raw.get("run_metrics") or {}
            if recorded_metrics.get("rate_card") != "openai":
                problems.append("recorded_rate_card_differs")
            if recorded_metrics.get("max_retries_per_call") != 0:
                problems.append("recorded_per_call_retries_differ")
            if recorded_metrics.get("model_binding_violations"):
                problems.append("actual_role_model_binding_differs")
            if recorded_metrics.get("unpriced_models"):
                problems.append("unpriced_actual_models")
            if prediction and (prediction.get("run_metadata") or {}).get("resumed_from_raw"):
                problems.append("result_was_resumed")
        if status == "terminal" and problems:
            status, failure = "invalid_execution", ";".join(problems)
        usage = measured_usage(raw, Path(unit["run_dir"]) / "run.log", sid) if raw is not None else {}
        rows.append({
            "condition": condition, "repeat": "r1", "sample_id": sid, "mother_id": unit["mother_id"],
            "expected_decision": expected,
            "actual_decision": prediction["terminal_decision"] if status == "terminal" else None,
            "recorded_prediction_decision": (prediction or {}).get("terminal_decision"),
            "raw_final_decision": ((raw or {}).get("raw_output") or {}).get("decision"),
            "measurement_status": status, "failure_class": failure or None,
            "failure_message": (raw or {}).get("execution_error") or outcome.get("launcher_error"),
            "correct": prediction["terminal_decision"] == expected if status == "terminal" else None,
            "exit_code": outcome.get("exit_code"), "raw_record_present": raw is not None,
            "source_commit": (raw or {}).get("code_version"), "expected_code_head": unit["execution_code_head"],
            "original_round_limit": unit["original_round_limit"],
            "rounds_taken": ((raw or {}).get("raw_output") or {}).get("rounds_taken"),
            "identity_problems": problems, "raw_path": str(raw_path), "predictions_path": unit["predictions"],
            **initial_opinions(raw or {}, prediction or {}),
            "usage": usage or None,
        })
    ids = {sid for _, sid in seen}
    if seen != {(condition, sid) for condition in CONDITIONS for sid in ids}:
        raise ValueError("each selected sample must appear once under both conditions")
    if len(ids) != plan["requested_records_per_condition"]:
        raise ValueError("plan record count differs from its units")
    return rows


def condition_summary(rows: list[dict]) -> dict:
    expected = {row["sample_id"]: row["expected_decision"] for row in rows}
    predictions = {(row["sample_id"], "r1"): {"terminal_decision": row["actual_decision"],
                   "run_metrics": {"api_calls": (row["usage"] or {}).get("api_calls")}}
                   for row in rows if row["measurement_status"] == "terminal"}
    report = metrics(expected, predictions, repeats=1)
    if any(value is None for value in report["recall"].values()):
        report["bta"] = None
    usage = [row["usage"] for row in rows if row["usage"] is not None]
    report.update({
        "measurement_status_counts": dict(Counter(row["measurement_status"] for row in rows)),
        "failed_or_missing_sample_ids": [row["sample_id"] for row in rows if row["measurement_status"] != "terminal"],
        "attempts_with_usage": len(usage),
        "accounting_complete": len(usage) == len(rows) and all(row["accounting_complete"] for row in usage),
        "observed_total_cost_usd": sum(row["cost_usd"] for row in usage),
        "observed_total_api_calls": sum(row["api_calls"] for row in usage),
        "mean_cost_usd_per_observed_api_call": (sum(row["cost_usd"] for row in usage)
                                              / sum(row["api_calls"] for row in usage)
                                              if sum(row["api_calls"] for row in usage) else None),
        "mean_cost_usd_observed_attempts": sum(row["cost_usd"] for row in usage) / len(usage) if usage else None,
        "mean_api_calls_observed_attempts": sum(row["api_calls"] for row in usage) / len(usage) if usage else None,
    })
    return report


def evaluate_study(plan: dict, truth_rows: list[dict], *, execution: dict | None = None,
                   draws: int = BOOTSTRAP_DRAWS, seed: int = BOOTSTRAP_SEED) -> dict[str, Any]:
    if draws < 1:
        raise ValueError("bootstrap draws must be positive")
    rows = collect_rows(plan, truth_rows, execution)
    expected = {row["sample_id"]: row["expected_decision"] for row in rows}
    mothers = {row["sample_id"]: row["mother_id"] for row in rows}
    by_condition = {name: [row for row in rows if row["condition"] == name] for name in CONDITIONS}
    predictions = {name: {(row["sample_id"], "r1"): {"terminal_decision": row["actual_decision"]}
                         for row in group if row["measurement_status"] == "terminal"}
                   for name, group in by_condition.items()}
    shared = set(predictions["original"]) & set(predictions["repaired"])
    chemistry = None
    chemistry_reason = None
    if {expected[sid] for sid, _ in shared} == set(DECISIONS):
        chemistry = paired_bootstrap(expected, predictions["repaired"], predictions["original"], mothers, draws, seed)
    else:
        chemistry_reason = "shared terminal records do not contain all three truth classes"
    usage = {name: {(row["sample_id"], "r1"): row["usage"] for row in group
                    if row["usage"] is not None and row["usage"]["accounting_complete"]}
             for name, group in by_condition.items()}
    resource_keys = set(usage["original"]) & set(usage["repaired"])
    resources = {}
    for offset, metric in enumerate(("cost_usd", "api_calls", "elapsed_seconds")):
        if resource_keys and sum(usage["original"][key][metric] for key in resource_keys) > 0:
            resources[metric] = paired_scalar_bootstrap(
                {key: usage["repaired"][key][metric] for key in resource_keys},
                {key: usage["original"][key][metric] for key in resource_keys},
                mothers, draws, seed + offset + 1,
            )
        else:
            resources[metric] = {"not_estimated_reason": "no shared fully accounted attempts or nonpositive total baseline"}
    index = {(row["condition"], row["sample_id"]): row for row in rows}
    paired_mothers = []
    for mother_id in sorted(set(mothers.values())):
        ids = sorted(sid for sid, mother in mothers.items() if mother == mother_id)
        pairs = [{"sample_id": sid, "expected_decision": expected[sid],
                  **{name: index[(name, sid)] for name in CONDITIONS}} for sid in ids]
        paired_mothers.append({
            "mother_id": mother_id, "requested_records": len(ids),
            "paired_terminal_records": sum((sid, "r1") in shared for sid in ids),
            "conditions": {name: condition_summary([index[(name, sid)] for sid in ids]) for name in CONDITIONS},
            "pairs": pairs,
        })
    return {
        "schema_version": "chemtriage_committee_repair_study_evaluation_v1",
        "analysis_role": plan["analysis_role"], "dataset_split": plan["dataset_split"],
        "claim_eligible": False, "interpretation": "Development subsets are engineering validation. Missing or failed attempts are excluded from chemistry predictions and retained in coverage and observed spend. Paired uncertainty reuses the existing mother-level bootstrap on shared records only.",
        "code_head": plan["code_head"], "execution_versions": plan["execution_versions"],
        "rate_card": plan["rate_card"], "subset": plan["subset"],
        "independent_mothers": len(set(mothers.values())), "requested_records_per_condition": len(expected),
        "conditions": {name: condition_summary(group) for name, group in by_condition.items()},
        "paired_comparison": {
            "candidate": "repaired", "baseline": "original", "shared_terminal_records": len(shared),
            "unpaired_sample_ids": sorted(sid for sid in expected if (sid, "r1") not in shared),
            "mother_level_bootstrap": chemistry, "chemistry_not_estimated_reason": chemistry_reason,
            "shared_accounted_attempts": len(resource_keys), "resource_bootstrap": resources,
            "bootstrap_draws": draws, "bootstrap_seed": seed,
        },
        "by_mother": paired_mothers, "rows": rows,
        "failures": [row for row in rows if row["measurement_status"] != "terminal"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--truth", type=Path, help="defaults to the truth path in the plan")
    parser.add_argument("--execution-summary", type=Path, help="defaults to execution_summary.json beside the plan")
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--draws", type=int, default=BOOTSTRAP_DRAWS)
    parser.add_argument("--seed", type=int, default=BOOTSTRAP_SEED)
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        execution_path = args.execution_summary or args.plan.parent / "execution_summary.json"
        execution = json.loads(execution_path.read_text(encoding="utf-8")) if execution_path.is_file() else None
        report = evaluate_study(plan, read_jsonl(args.truth or Path(plan["truth"])), execution=execution,
                                draws=args.draws, seed=args.seed)
        args.output_root.mkdir(parents=True, exist_ok=True)
        (args.output_root / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        fields = ("condition", "sample_id", "mother_id", "expected_decision", "actual_decision",
                  "measurement_status", "failure_class", "initial_planning_recorded", "initial_stop_reason",
                  "initial_plan_step_count", "initial_plan_accepted", "initial_committee_decision",
                  "raw_final_decision", "correct", "source_commit", "exit_code")
        usage_fields = ("api_calls", "cost_usd", "elapsed_seconds", "prompt_tokens", "completion_tokens",
                        "checker_api_calls_added", "checker_cost_usd_added", "accounting_complete")
        for name, rows in (("per_sample.csv", report["rows"]), ("failures.csv", report["failures"])):
            with (args.output_root / name).open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=(*fields, *usage_fields))
                writer.writeheader()
                writer.writerows({**{key: row.get(key) for key in fields},
                                  **{key: (row["usage"] or {}).get(key) for key in usage_fields}} for row in rows)
    except (OSError, ValueError, KeyError) as exc:
        print(f"committee_repair_evaluation=blocked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"summary": str(args.output_root / "summary.json"), "conditions": report["conditions"],
                      "paired_terminal_records": report["paired_comparison"]["shared_terminal_records"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
