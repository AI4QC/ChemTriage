#!/usr/bin/env python3
"""Export metadata-only paired wording results, including failures and spend."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from build_wording_control_pilot import _read_jsonl  # noqa: E402
from evaluate_committee_repair_study import condition_summary  # noqa: E402
from evaluate_locked_meor_matrix import _failure_class  # noqa: E402
from evaluate_prompt_matched_ablation import BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, _identity_problems, _usage_for_condition  # noqa: E402
from export_locked_meor_public import _aggregate_stage_metrics, _measurement, _prediction_rows  # noqa: E402
from prepare_wording_comparison import CONDITIONS, DECISIONS, SCHEMA, VARIANTS, reporting_condition  # noqa: E402
from router_family_uncertainty import paired_bootstrap, paired_scalar_bootstrap  # noqa: E402


def collect_rows(plan: dict, execution: dict | None = None) -> list[dict]:
    if plan.get("schema_version") != SCHEMA or plan.get("claim_eligible") is not False:
        raise ValueError("expected a claim-ineligible wording comparison plan")
    references = {variant: _read_jsonl(Path(plan["variants"][variant]["truth"])) for variant in VARIANTS}
    if references["original"] != references["reworded"]:
        raise ValueError("original/reworded reference packets differ")
    truth = references["original"]
    if set(truth) != set(plan["sample_ids"]):
        raise ValueError("plan/truth sample sets differ")
    outcomes = {(row["reporting_condition"], row["sample_id"]): row for row in (execution or {}).get("outcomes", [])}
    seen, rows = set(), []
    for unit in plan["units"]:
        condition, variant, sid = unit["condition"], unit["variant"], unit["sample_id"]
        name = reporting_condition(condition, variant)
        key = (condition, variant, sid)
        if key in seen or unit["reporting_condition"] != name:
            raise ValueError(f"duplicate or mismatched execution unit: {key}")
        seen.add(key)
        reference = truth[sid]
        expected = reference["expected"]["terminal_decision"]
        if reference["mother_id"] != unit["mother_id"] or expected not in DECISIONS:
            raise ValueError(f"plan/truth identity or reference differs: {sid}")
        prediction = _prediction_rows(Path(unit["predictions"]), {sid}).get(sid)
        raw_path = Path(unit["raw_dir"]) / f"{sid}.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.is_file() else None
        outcome = outcomes.get((name, sid), {})
        status, failure = _measurement(prediction, raw)
        if _failure_class(raw or {}):
            status, failure = _measurement(None, raw)
        elif raw is None:
            status = "missing_raw"
            if outcome.get("launcher_error"):
                status, failure = "launcher_error", "launcher_error"
            elif execution is not None and (name, sid) not in outcomes:
                status = "not_submitted"
        elif prediction is not None and prediction.get("terminal_decision") not in DECISIONS:
            status, failure = "system_failure", "invalid_terminal_decision"
        problems = []
        if raw is not None:
            version = str(raw.get("code_version") or "")
            if not version or version.endswith("-dirty") or not plan["execution_code_head"].startswith(version):
                problems.append("execution code differs or is missing")
            if raw.get("sample_id") != sid:
                problems.append("raw sample ID differs")
            if status == "terminal":
                recorded = raw.get("condition") or {}
                if (recorded.get("name") or recorded.get("profile")) != plan["recorded_condition_names"][condition]:
                    problems.append("condition name differs from the frozen execution root")
                problems.extend(_identity_problems(raw, prediction, condition, plan["execution_code_head"]))
        if status == "terminal" and problems:
            status, failure = "invalid_execution", "identity_mismatch"
        usage = None
        if raw is not None:
            measured = _usage_for_condition(raw, condition)
            tokens = _aggregate_stage_metrics(raw)
            usage = {**measured, "accounting_complete": bool(raw.get("run_metrics") or any(
                (raw.get(stage) or {}).get("run_metrics") for stage in ("screen", "verifier", "resolver")
            )) and not bool(tokens.get("unpriced_models"))}
        actual = prediction["terminal_decision"] if status == "terminal" else None
        rows.append({
            "condition": condition, "variant": variant, "reporting_condition": name, "repeat": "r1",
            "sample_id": sid, "mother_id": reference["mother_id"], "expected_decision": expected,
            "actual_decision": actual, "recorded_prediction_decision": (prediction or {}).get("terminal_decision"),
            "measurement_status": status, "failure_class": failure or None, "exit_code": outcome.get("exit_code"),
            "correct": actual == expected if actual is not None else None,
            "unsupported_approval": actual == "approve" and expected != "approve" if actual is not None else None,
            "over_refusal": expected == "approve" and actual != "approve" if actual is not None else None,
            "source_commit": (raw or {}).get("code_version"), "identity_problems": problems,
            "screen_failure_class": ((raw or {}).get("screen") or {}).get("failure_class"),
            "verifier_failure_class": ((raw or {}).get("verifier") or {}).get("failure_class"),
            "resolver_failure_class": ((raw or {}).get("resolver") or {}).get("failure_class"),
            "prompt_tokens": int((_aggregate_stage_metrics(raw or {})).get("prompt_tokens") or 0) if raw is not None else None,
            "completion_tokens": int((_aggregate_stage_metrics(raw or {})).get("completion_tokens") or 0) if raw is not None else None,
            "raw_path": str(raw_path), "usage": usage,
        })
    expected_keys = {(condition, variant, sid) for condition in CONDITIONS for variant in VARIANTS for sid in truth}
    if seen != expected_keys:
        raise ValueError("each selected sample must have one unit per system/version")
    return rows


def scalar_comparison(candidate: dict, baseline: dict, mothers: dict, draws: int, seed: int) -> dict:
    if not baseline or sum(baseline.values()) <= 0:
        return {"not_estimated_reason": "no shared measurements or zero baseline; existing ratio bootstrap is undefined"}
    try:
        return paired_scalar_bootstrap(candidate, baseline, mothers, draws, seed)
    except ValueError as exc:
        return {"not_estimated_reason": str(exc)}


def evaluate(plan: dict, *, execution: dict | None = None, draws: int = BOOTSTRAP_DRAWS,
             seed: int = BOOTSTRAP_SEED) -> dict:
    if draws < 1:
        raise ValueError("bootstrap draws must be positive")
    rows = collect_rows(plan, execution)
    index = {(row["condition"], row["variant"], row["sample_id"]): row for row in rows}
    expected = {row["sample_id"]: row["expected_decision"] for row in rows}
    mothers = {row["sample_id"]: row["mother_id"] for row in rows}
    conditions, comparisons, pairs = {}, {}, []
    for system_position, condition in enumerate(CONDITIONS):
        groups = {variant: [row for row in rows if row["condition"] == condition and row["variant"] == variant]
                  for variant in VARIANTS}
        conditions[condition] = {variant: condition_summary(group) for variant, group in groups.items()}
        predictions = {variant: {(row["sample_id"], "r1"): {"terminal_decision": row["actual_decision"]}
                                 for row in group if row["measurement_status"] == "terminal"}
                       for variant, group in groups.items()}
        shared = set(predictions["original"]) & set(predictions["reworded"])
        chemistry = {"not_estimated_reason": "shared terminal records do not contain all three reference classes"}
        if {expected[sid] for sid, _ in shared} == DECISIONS:
            try:
                chemistry = paired_bootstrap(expected, predictions["reworded"], predictions["original"],
                                             mothers, draws, seed + system_position)
            except ZeroDivisionError:
                chemistry = {"not_estimated_reason": "existing bootstrap retained no valid three-class draws"}
        system_pairs = []
        for sid in sorted(expected):
            old, new = (index[(condition, variant, sid)] for variant in VARIANTS)
            paired = (sid, "r1") in shared
            change = ("correct_to_correct" if old["correct"] and new["correct"] else
                      "correct_to_wrong" if old["correct"] else
                      "wrong_to_correct" if new["correct"] else "wrong_to_wrong") if paired else "unpaired"
            pair = {"condition": condition, "sample_id": sid, "mother_id": mothers[sid],
                    "expected_decision": expected[sid], "paired_terminal": paired, "correctness_change": change,
                    **{f"{variant}_{field}": row[field] for variant, row in zip(VARIANTS, (old, new))
                       for field in ("actual_decision", "measurement_status", "correct", "unsupported_approval", "over_refusal")},
                    "reworded_minus_original_correct": int(new["correct"]) - int(old["correct"]) if paired else None}
            system_pairs.append(pair)
        pairs.extend(system_pairs)
        usage = {variant: {(row["sample_id"], "r1"): row["usage"] for row in group
                           if row["usage"] is not None and row["usage"]["accounting_complete"]}
                 for variant, group in groups.items()}
        resource_keys = set(usage["original"]) & set(usage["reworded"])
        resources = {metric: scalar_comparison(
            {key: usage["reworded"][key][metric] for key in resource_keys},
            {key: usage["original"][key][metric] for key in resource_keys}, mothers, draws,
            seed + 20 + system_position * 3 + offset,
        ) for offset, metric in enumerate(("cost_usd", "api_calls", "elapsed_seconds"))}
        coverage = {variant: {(sid, "r1"): 100.0 if index[(condition, variant, sid)]["measurement_status"] == "terminal" else 0.0
                              for sid in expected} for variant in VARIANTS}
        correctness = {variant: {key: 100.0 * index[(condition, variant, key[0])]["correct"] for key in shared}
                       for variant in VARIANTS}
        comparisons[condition] = {
            "candidate": "reworded", "baseline": "original", "shared_terminal_records": len(shared),
            "correctness_change_counts": dict(Counter(row["correctness_change"] for row in system_pairs)),
            "mother_level_triage_bootstrap": chemistry,
            "mother_level_correctness_bootstrap_shared_terminal": scalar_comparison(
                correctness["reworded"], correctness["original"], mothers, draws, seed + 40 + system_position),
            "mother_level_coverage_bootstrap_all_requested": scalar_comparison(
                coverage["reworded"], coverage["original"], mothers, draws, seed + 50 + system_position),
            "shared_accounted_attempts": len(resource_keys), "mother_level_resource_bootstrap": resources,
            "by_mother": {mother: {
                "paired_terminal_records": sum(row["paired_terminal"] for row in system_pairs if row["mother_id"] == mother),
                "correctness_change_counts": dict(Counter(row["correctness_change"] for row in system_pairs if row["mother_id"] == mother)),
            } for mother in sorted(set(mothers.values()))},
        }
    return {
        "schema_version": "chemtriage_wording_comparison_evaluation_v1", "status": "exploratory_pilot",
        "claim_eligible": False, "analysis_role": plan["analysis_role"],
        "reference_action_review": plan["reference_action_review"], "rewrite_review": plan["rewrite_review"],
        "execution_code_head": plan["execution_code_head"], "rate_card": plan["rate_card"],
        "records_per_variant": len(expected), "independent_mothers": len(set(mothers.values())),
        "conditions": conditions, "paired_comparisons": comparisons,
        "analysis_parameters": {"draws": draws, "seed": seed, "independent_unit": "mother_id",
                                "technical_repeats": 1, "correctness_and_coverage_bootstrap_units": "percent"},
        "surface_diagnostics_file": plan["surface_diagnostics"],
        "interpretation": "Exploratory wording intervention with inherited parent reference actions. Chemistry and correctness pairing use shared terminal records; coverage includes all requested records and measured costs include failed attempts. The inherited and AI-assisted author reviews are not a new independent blinded label review.",
        "rows": rows, "pairs": pairs,
        "failures": [row for row in rows if row["measurement_status"] != "terminal"],
    }


def write_outputs(output_root: Path, report: dict) -> None:
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    fields = ("condition", "variant", "reporting_condition", "sample_id", "mother_id", "expected_decision", "actual_decision",
              "recorded_prediction_decision", "measurement_status", "failure_class", "correct", "unsupported_approval", "over_refusal",
              "source_commit", "exit_code", "screen_failure_class", "verifier_failure_class", "resolver_failure_class",
              "prompt_tokens", "completion_tokens", "raw_path")
    usage_fields = ("api_calls", "cost_usd", "elapsed_seconds", "accounting_complete")
    for filename, rows in (("per_sample.csv", report["rows"]), ("failures.csv", report["failures"])):
        with (output_root / filename).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=(*fields, *usage_fields))
            writer.writeheader()
            writer.writerows({**{key: row[key] for key in fields},
                              **{key: (row["usage"] or {}).get(key) for key in usage_fields}} for row in rows)
    with (output_root / "paired_changes.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(report["pairs"][0]))
        writer.writeheader()
        writer.writerows(report["pairs"])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--execution-summary", type=Path)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--draws", type=int, default=BOOTSTRAP_DRAWS)
    parser.add_argument("--seed", type=int, default=BOOTSTRAP_SEED)
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        output_root, execution_root = args.output_root.resolve(), Path(plan["execution_root"]).resolve()
        if output_root == execution_root or execution_root in output_root.parents:
            raise ValueError("evaluation output must be outside the execution checkout")
        execution_path = args.execution_summary or args.plan.parent / "execution_summary.json"
        execution = json.loads(execution_path.read_text(encoding="utf-8")) if execution_path.is_file() else None
        report = evaluate(plan, execution=execution, draws=args.draws, seed=args.seed)
        write_outputs(output_root, report)
    except (OSError, KeyError, ValueError) as exc:
        print(f"wording_comparison_evaluation=blocked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"summary": str(output_root / "summary.json"), "status": report["status"],
                      "attempt_rows": len(report["rows"]), "failures": len(report["failures"]),
                      "claim_eligible": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
