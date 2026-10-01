#!/usr/bin/env python3
"""Export the corrected six-packet run and its post-hoc 102-packet analysis."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from evaluate_amended_meor_r1 import _add_checker_usage, _checker_token_pair
from evaluate_locked_meor_matrix import _condition_name, _raw_usage
from export_amended_meor_r1_public import PUBLIC_FIELDS
from export_locked_meor_public import _aggregate_stage_metrics, _measurement, _prediction_rows
from export_public_results import public_router_metadata
from prepare_targeted_review_rerun import AMENDMENT
from router_family_uncertainty import paired_bootstrap
from router_htr_eval import metrics, read_jsonl
from run_locked_meor_matrix import EXPECTED_CONDITIONS
from targeted_human_review_sensitivity import read_runs

ROUTER = "MEOR-S-Terra-S-Sol-v2"
FIELDS = (*PUBLIC_FIELDS, "observation_set")


def corrected_rows(root: Path) -> tuple[list[dict], dict]:
    plan = json.loads((root / "plan.json").read_text())
    execution = json.loads((root / "execution_summary.json").read_text())
    if execution["submitted_units"] != 18 or len(execution["outcomes"]) != 18:
        raise ValueError("all 18 planned attempts must finish before final analysis")
    manifest = json.loads(AMENDMENT.read_text())
    expected = {row["sample_id"]: row["expected"]["terminal_decision"]
                for row in read_jsonl(PROJECT / manifest["outputs"]["truth"])}
    runtime = {row["sample_id"]: row for row in read_jsonl(PROJECT / manifest["outputs"]["runtime"])}
    keys = [(unit["condition"], unit["sample_id"]) for unit in plan["units"]]
    if len(keys) != 18 or set(keys) != {
        (condition, sid) for condition in EXPECTED_CONDITIONS for sid in expected
    } or set(expected) != set(runtime):
        raise ValueError("plan must contain each of the six corrected packets once per system")
    rows = []
    for unit in plan["units"]:
        condition, sid = unit["condition"], unit["sample_id"]
        directory = root / "units" / sid / condition
        raw = json.loads((directory / "raw" / f"{sid}.json").read_text())
        recorded_condition = _condition_name(raw) or (
            (raw.get("run_metrics") or {}).get("condition") or {}
        ).get("profile")
        if raw.get("sample_id") != sid or recorded_condition != condition:
            raise ValueError(f"raw identity differs for {condition}/{sid}")
        source_commit = raw.get("code_version") or ""
        if not source_commit or not plan["execution_code_head"].startswith(source_commit):
            raise ValueError(f"execution code differs for {condition}/{sid}")
        prediction = _prediction_rows(directory / "predictions.jsonl", {sid}).get(sid)
        status, failure = _measurement(prediction, raw)
        if status in {"missing_raw", "missing_prediction"}:
            raise ValueError(f"unexplained missing result: {condition}/{sid}")
        actual = (prediction or {}).get("terminal_decision", "")
        if status == "terminal" and actual not in {"approve", "escalate", "reject"}:
            raise ValueError(f"invalid terminal decision: {condition}/{sid}")
        usage = _raw_usage(raw, condition)
        tokens = _aggregate_stage_metrics(raw)
        checker = {}
        if condition == "M-Hetero-Fixed":
            log_path = directory / "run.log"
            lines = log_path.read_text().splitlines()
            for index, line in enumerate(lines):
                if "Inconsistency Checker" in line and "Response via LiteLLM" in line:
                    prompt, completion = _checker_token_pair(lines, index, log_path)
                    _add_checker_usage(checker, sid, prompt, completion)
        correction = checker.get(sid, {})
        checker_calls = int(correction.get("api_calls", 0))
        checker_prompt = int(correction.get("prompt_tokens", 0))
        checker_completion = int(correction.get("completion_tokens", 0))
        checker_cost = float(correction.get("cost_usd", 0))
        row = {field: "" for field in FIELDS}
        row.update({
            "condition": condition, "repeat": "amendment1", "sample_id": sid,
            "mother_id": runtime[sid]["mother_id"],
            "family_id": runtime[sid].get("family_id", ""),
            "expected_decision": expected[sid], "actual_decision": actual,
            "measurement_status": status, "failure_class": failure,
            "correct": int(actual == expected[sid]) if status == "terminal" else "",
            "api_calls": int(tokens.get("api_calls", 0)) + checker_calls,
            "prompt_tokens": int(tokens.get("prompt_tokens", 0)) + checker_prompt,
            "completion_tokens": int(tokens.get("completion_tokens", 0)) + checker_completion,
            "total_tokens": int(tokens.get("total_tokens", 0)) + checker_prompt + checker_completion,
            "elapsed_seconds": usage["elapsed_seconds"],
            "priced_cost_usd": round(usage["cost_usd"] + checker_cost, 9),
            "checker_api_calls": checker_calls, "checker_prompt_tokens": checker_prompt,
            "checker_completion_tokens": checker_completion, "checker_cost_usd": checker_cost,
            **{key: value for key, value in public_router_metadata(prediction or {}).items()
               if key in FIELDS},
            "runtime_fingerprint": raw.get("runtime_fingerprint", ""),
            "source_commit": source_commit,
            "observation_set": "corrected_packets_20260930",
        })
        rows.append(row)
    return rows, plan


def summarize(rows: list[dict], *, draws: int, seed: int, paired: bool) -> dict:
    expected = {}
    mothers = {}
    predictions = {condition: {} for condition in EXPECTED_CONDITIONS}
    seen = set()
    for row in rows:
        sid, condition = row["sample_id"], row["condition"]
        key = (condition, sid)
        if key in seen:
            raise ValueError(f"duplicate observation: {key}")
        seen.add(key)
        if sid in expected and expected[sid] != row["expected_decision"]:
            raise ValueError(f"reference actions differ across systems: {sid}")
        expected[sid] = row["expected_decision"]
        mothers[sid] = row["mother_id"]
        if row["measurement_status"] == "terminal":
            # One observation per system-packet; the collection wave remains in
            # the CSV. A common key aligns old and replacement records for pairing.
            predictions[condition][(sid, "analysis")] = {
                "terminal_decision": row["actual_decision"],
                "run_metrics": {"api_calls": row["api_calls"]},
            }
    if seen != {(condition, sid) for condition in EXPECTED_CONDITIONS for sid in expected}:
        raise ValueError("each system must have the same requested packet set")
    system_reports = {}
    for condition in EXPECTED_CONDITIONS:
        system_rows = [row for row in rows if row["condition"] == condition]
        report = metrics(expected, predictions[condition], repeats=1)
        if any(recall is None for recall in report["recall"].values()):
            report["bta"] = None
        report.update({
            "measurement_status_counts": dict(Counter(row["measurement_status"] for row in system_rows)),
            "total_api_calls": sum(int(row["api_calls"]) for row in system_rows),
            "total_priced_cost_usd": round(sum(float(row["priced_cost_usd"]) for row in system_rows), 9),
            "sum_run_elapsed_seconds": sum(float(row["elapsed_seconds"]) for row in system_rows),
            "unsupported_approval_ids": [row["sample_id"] for row in system_rows
                if row["measurement_status"] == "terminal" and row["actual_decision"] == "approve"
                and row["expected_decision"] != "approve"],
        })
        report["unsupported_approval_rate"] = report.pop("unsafe_release")
        report["unsupported_approval_count"] = report.pop("unsafe_approval_count")
        system_reports[condition] = report
    result = {
        "requested_packets_per_system": len(expected),
        "mothers": len(set(mothers.values())),
        "reference_counts": dict(Counter(expected.values())),
        "conditions": system_reports,
    }
    if paired:
        comparisons = {}
        for baseline in ("S-Sol", "M-Hetero-Fixed"):
            block = paired_bootstrap(expected, predictions[ROUTER], predictions[baseline], mothers, draws, seed)
            for name in ("candidate", "baseline", "candidate_minus_baseline"):
                block[name]["unsupported_approval_rate"] = block[name].pop("unsafe_release")
            comparisons[baseline] = block
        result["paired_router_comparisons"] = comparisons
    return result


def write_csv(path: Path, rows: list[dict], fields) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def evaluate(run_root: Path, original: Path, output: Path, *, draws: int, seed: int) -> dict:
    new, plan = corrected_rows(run_root)
    old = read_runs(original)
    if len(old) != 306:
        raise ValueError("the original primary export must contain 102 packets per system")
    old_index = {(row["condition"], row["sample_id"]): row for row in old}
    if len(old_index) != len(old):
        raise ValueError("original public export contains duplicate observations")
    changes = []
    replacements = {}
    for row in new:
        key = (row["condition"], row["sample_id"])
        previous = old_index[key]
        if any(row[field] != previous[field] for field in ("expected_decision", "mother_id")):
            raise ValueError(f"corrected packet changed its reference action or mother: {key}")
        replacements[key] = row
        changes.append({field: row[field] for field in ("condition", "sample_id", "mother_id", "expected_decision")}
                       | {"original_decision": previous["actual_decision"],
                          "original_status": previous["measurement_status"],
                          "corrected_decision": row["actual_decision"], "corrected_status": row["measurement_status"]})
    combined = [replacements.get((row["condition"], row["sample_id"]),
                 dict(row, observation_set="original_primary")) for row in old]
    report = {
        "schema_version": "chemtriage_corrected_packet_evaluation_v1",
        "analysis_role": "posthoc_corrected_packet_evaluation",
        "primary_results_changed": False,
        "execution_code_head": plan["execution_code_head"],
        "rate_card": plan["rate_card"],
        "corrected_packets": summarize(new, draws=draws, seed=seed, paired=False),
        "original_primary": summarize(old, draws=draws, seed=seed, paired=True),
        "updated_102_posthoc": summarize(combined, draws=draws, seed=seed, paired=True),
        "comparison_scope": "Six corrected packets from two human-reviewed papers, once per system. The updated 102-packet analysis retains 96 original observations and replaces six per system. Corrected observations were collected later using the current Codex subscription account; the original primary remains unchanged. Packet edits and collection wave both differ, so before-after changes do not isolate a causal effect of the edit.",
        "metric_scope": "Decision metrics use returned terminal decisions. Provider failures remain separate, with coverage shown. BTA is the unweighted mean of three action recalls. Unsupported approvals use returned reference-escalate/reject packets as denominator. Cost is the experiment-start official-dollar token estimate, not a subscription invoice; completed checker calls are added from log telemetry. Run elapsed times are summed and are not concurrent batch wall time.",
        "uncertainty_scope": "Paired comparisons use shared terminal returns and resample whole source papers. The two-paper corrected subset is reported descriptively without an inferential interval.",
    }
    output.mkdir(parents=True, exist_ok=True)
    write_csv(output / "corrected_runs.csv", new, FIELDS)
    write_csv(output / "updated_102_posthoc.csv", combined, FIELDS)
    write_csv(output / "decision_changes.csv", changes, changes[0].keys())
    (output / "evaluation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--original", type=Path, default=PROJECT / "results_public/h3_heldout_r1/runs.csv")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--draws", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=20260930)
    args = parser.parse_args()
    report = evaluate(args.run_root, args.original, args.output, draws=args.draws, seed=args.seed)
    print(json.dumps({condition: {key: value for key, value in block.items()
         if key in {"n", "correct", "bta", "unsupported_approval_count", "total_priced_cost_usd"}}
         for condition, block in report["corrected_packets"]["conditions"].items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
