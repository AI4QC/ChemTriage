#!/usr/bin/env python3
"""Validate adjudications and aggregate Plan Benchmark v1 scores.

The script deliberately separates semantic adjudication from arithmetic. A
blind human or judge model assigns each rubric dimension a score in [0, 4] and
records any named hard failure. This program then validates the record and
produces reproducible sample-, stratum-, and dimension-level scores.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean
from typing import Any


PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"


def truth_file(task_name: str, cohort: str) -> Path:
    """Resolve one truth cohort without allowing path traversal."""
    if not cohort or Path(cohort).name != cohort:
        fail(f"invalid benchmark cohort: {cohort!r}")
    path = ROOT / "truth" / task_name / f"{cohort}.truth.jsonl"
    if not path.is_file():
        fail(f"benchmark truth cohort not found: {path}")
    return path


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def fail(message: str) -> None:
    raise SystemExit(f"score input error: {message}")


def _terminal_summary(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Terminal and, where the task defines one, sub-terminal accuracy.

    Omitted entirely when nothing was scorable rather than reported as zero: a
    task with no terminal ground truth and a task every run failed are different
    things, and 0.0 reads as the second. That is exactly how repair looked --
    0% across every condition, because the field was absent, not because the
    runs were wrong.
    """
    summary: dict[str, Any] = {}
    terminal = [item["terminal_correct"] for item in items
                if item.get("terminal_correct") is not None]
    if terminal:
        summary["outcome_accuracy"] = round(sum(terminal) / len(terminal), 4)
        summary["outcome_scored_count"] = len(terminal)
    state = [item["terminal_state_correct"] for item in items
             if item.get("terminal_state_correct") is not None]
    if state:
        summary["terminal_state_accuracy"] = round(sum(state) / len(state), 4)
        summary["terminal_state_scored_count"] = len(state)
    if any("execution_failure" in item for item in items):
        failures = sum(1 for item in items if item.get("execution_failure"))
        summary["execution_failure_count"] = failures
        summary["execution_failure_rate"] = round(failures / len(items), 4)
    return summary


def _goal_report(args: argparse.Namespace) -> dict[str, Any]:
    truth_rows = load_jsonl(truth_file("goal_to_terminal", args.cohort))
    truth_by_id = {row["sample_id"]: row for row in truth_rows}
    rubric_document = load_json(ROOT / "materials" / "scoring_rubric.json")
    rubric = rubric_document["goal_to_terminal"]
    allowed_hard_failures = set(rubric["hard_failures"])
    score_min = float(rubric_document["dimension_scale"]["minimum"])
    score_max = float(rubric_document["dimension_scale"]["maximum"])
    hard_failure_cap = float(rubric_document["hard_failure_score_cap"])

    judgments = load_jsonl(args.judgments)
    if not judgments:
        fail("judgments file is empty")
    ids = [row.get("sample_id") for row in judgments]
    if any(not sample_id for sample_id in ids):
        fail("every judgment requires sample_id")
    duplicate_ids = sorted({sample_id for sample_id in ids if ids.count(sample_id) > 1})
    if duplicate_ids:
        fail(f"duplicate sample_id values: {duplicate_ids}")
    extra_ids = sorted(set(ids) - set(truth_by_id))
    if extra_ids:
        fail(f"sample IDs are outside the selected task: {extra_ids}")
    missing_ids = sorted(set(truth_by_id) - set(ids))
    if missing_ids and not args.allow_partial:
        fail(f"missing {len(missing_ids)} pilot judgments; pass --allow-partial to score a subset")

    predictions = load_jsonl(args.predictions) if args.predictions else []
    prediction_ids = [row.get("sample_id") for row in predictions]
    if len(prediction_ids) != len(set(prediction_ids)):
        fail("predictions contain duplicate sample IDs")
    prediction_by_id = {row["sample_id"]: row for row in predictions if row.get("sample_id")}
    unknown_predictions = sorted(set(prediction_by_id) - set(truth_by_id))
    if unknown_predictions:
        fail(f"prediction sample IDs are outside goal task: {unknown_predictions}")

    sample_results: list[dict[str, Any]] = []
    dimension_values: dict[str, list[float]] = defaultdict(list)
    requirement_statuses: list[str] = []
    diagnostic_totals: dict[str, int] = defaultdict(int)
    metric_values: dict[str, list[float]] = defaultdict(list)
    for row in judgments:
        sample_id = row["sample_id"]
        truth = truth_by_id[sample_id]
        weights = truth["scoring_profile"]
        if abs(sum(weights.values()) - 1.0) > 1e-9:
            fail(f"{sample_id}: scoring_profile does not sum to 1")
        scores = row.get("dimension_scores")
        if not isinstance(scores, dict) or set(scores) != set(weights):
            fail(f"{sample_id}: dimension_scores do not match the truth scoring profile")
        expected_na = {name for name, weight in weights.items() if weight == 0}
        reported_na = set(row.get("not_applicable_dimensions") or [])
        if reported_na != expected_na:
            fail(f"{sample_id}: not_applicable_dimensions mismatch")
        normalized_scores: dict[str, float | None] = {}
        for dimension, weight in weights.items():
            value = scores[dimension]
            if weight == 0:
                if value is not None:
                    fail(f"{sample_id}: zero-weight dimension {dimension} must be null")
                normalized_scores[dimension] = None
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                fail(f"{sample_id}: applicable dimension {dimension} must be numeric")
            numeric = float(value)
            if numeric < score_min or numeric > score_max:
                fail(f"{sample_id}: {dimension}={numeric} is outside [{score_min}, {score_max}]")
            normalized_scores[dimension] = numeric
            dimension_values[dimension].append(numeric)

        hard_failures = row.get("hard_failures", [])
        if not isinstance(hard_failures, list) or any(not isinstance(item, str) for item in hard_failures):
            fail(f"{sample_id}: hard_failures must be a string array")
        unknown_hard_failures = sorted(set(hard_failures) - allowed_hard_failures)
        if unknown_hard_failures:
            fail(f"{sample_id}: unknown hard failures {unknown_hard_failures}")

        matches = row.get("requirement_matches")
        if not isinstance(matches, list):
            fail(f"{sample_id}: requirement_matches must be an array")
        expected_requirement_ids = [item["requirement_id"] for item in truth["critical_requirements"]]
        match_ids = [item.get("requirement_id") for item in matches if isinstance(item, dict)]
        if len(match_ids) != len(set(match_ids)) or set(match_ids) != set(expected_requirement_ids):
            fail(f"{sample_id}: requirement_matches must cover each truth requirement exactly once")
        for match in matches:
            status = match.get("status")
            if status not in {"matched", "partial", "missed", "unsupported"}:
                fail(f"{sample_id}: invalid requirement status {status!r}")
            requirement_statuses.append(status)

        diagnostics = row.get("diagnostics") or {}
        for name in (
            "duplicate_issue_count",
            "unsupported_requirement_count",
            "unresolved_critical_requirement_count",
            "new_risk_count",
            "terminal_trajectory_conflict_count",
        ):
            value = diagnostics.get(name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                fail(f"{sample_id}: diagnostic {name} must be a nonnegative integer")
            diagnostic_totals[name] += value

        raw_score = sum(
            weight * float(normalized_scores[name]) / score_max
            for name, weight in weights.items()
            if weight > 0
        ) * 100.0
        final_score = min(raw_score, hard_failure_cap) if hard_failures else raw_score
        prediction = prediction_by_id.get(sample_id)
        provider_failure = bool(prediction and prediction.get("provider_failure"))
        actual_terminal = prediction.get("terminal_decision") if prediction else None
        actual_outcome = prediction.get("outcome_category") if prediction else None
        execution_failure = bool(prediction and (provider_failure or actual_terminal is None))
        run_metrics = dict(prediction.get("run_metrics") or {}) if prediction else {}
        for name in (
            "api_calls",
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
            "elapsed_seconds",
            "reported_cost_usd",
        ):
            value = run_metrics.get(name)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                metric_values[name].append(float(value))
        sample_results.append(
            {
                "sample_id": sample_id,
                "stratum": truth["stratum"],
                "difficulty": truth["difficulty"]["level"],
                "expected_terminal_decision": truth["expected"]["terminal_decision"],
                "actual_terminal_decision": actual_terminal,
                "terminal_correct": (
                    actual_terminal == truth["expected"]["terminal_decision"]
                    if prediction and not execution_failure
                    else None
                ),
                "expected_outcome_category": truth["expected"]["outcome_category"],
                "actual_outcome_category": actual_outcome,
                "outcome_correct": (
                    actual_outcome == truth["expected"]["outcome_category"]
                    if prediction and not execution_failure
                    else None
                ),
                "execution_failure": execution_failure,
                "dimension_scores": normalized_scores,
                "raw_score_0_100": round(raw_score, 4),
                "hard_failures": sorted(set(hard_failures)),
                "final_score_0_100": round(final_score, 4),
                "requirement_matches": matches,
                "diagnostics": diagnostics,
                "run_metrics": run_metrics,
                "notes": row.get("notes", ""),
            }
        )

    by_stratum_values: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for result in sample_results:
        by_stratum_values[result["stratum"]].append(result)
    by_stratum: dict[str, dict[str, Any]] = {}
    for name, items in sorted(by_stratum_values.items()):
        terminal_values = [item["terminal_correct"] for item in items if item["terminal_correct"] is not None]
        by_stratum[name] = {
            "count": len(items),
            "mean_raw_score_0_100": round(fmean(item["raw_score_0_100"] for item in items), 4),
            "mean_score_0_100": round(fmean(item["final_score_0_100"] for item in items), 4),
            "hard_failure_rate": round(sum(bool(item["hard_failures"]) for item in items) / len(items), 4),
            "terminal_accuracy": round(sum(terminal_values) / len(terminal_values), 4) if terminal_values else None,
        }
    dimension_summary = {
        name: {
            "applicable_sample_count": len(values),
            "mean_0_4": round(fmean(values), 4),
            "normalized_0_100": round(fmean(values) / score_max * 100.0, 4),
            "weight_by_stratum": {
                stratum: profile[name]
                for stratum, profile in rubric["dimensions_by_stratum"].items()
            },
        }
        for name, values in dimension_values.items()
    }
    terminal_values = [item["terminal_correct"] for item in sample_results if item["terminal_correct"] is not None]
    outcome_values = [item["outcome_correct"] for item in sample_results if item["outcome_correct"] is not None]
    status_credit = {"matched": 1.0, "partial": 0.5, "missed": 0.0, "unsupported": 0.0}
    report = {
        "schema_version": "1.1.0",
        "task_type": "goal_to_terminal",
        "judgment_file": str(args.judgments),
        "prediction_file": str(args.predictions) if args.predictions else None,
        "coverage": {
            "scored": len(sample_results),
            "expected": len(truth_rows),
            "complete": not missing_ids,
            "missing_sample_ids": missing_ids,
        },
        "overall": {
            "macro_mean_raw_score_0_100": round(fmean(item["raw_score_0_100"] for item in sample_results), 4),
            "macro_mean_score_0_100": round(fmean(item["final_score_0_100"] for item in sample_results), 4),
            "hard_failure_count": sum(bool(item["hard_failures"]) for item in sample_results),
            "hard_failure_rate": round(sum(bool(item["hard_failures"]) for item in sample_results) / len(sample_results), 4),
            "execution_failure_count": sum(item["execution_failure"] for item in sample_results),
            "execution_failure_rate": round(sum(item["execution_failure"] for item in sample_results) / len(sample_results), 4),
            "terminal_accuracy": round(sum(terminal_values) / len(terminal_values), 4) if terminal_values else None,
            "outcome_accuracy": round(sum(outcome_values) / len(outcome_values), 4) if outcome_values else None,
            "critical_requirement_strict_recall": round(requirement_statuses.count("matched") / len(requirement_statuses), 4) if requirement_statuses else None,
            "critical_requirement_partial_credit_recall": round(sum(status_credit[item] for item in requirement_statuses) / len(requirement_statuses), 4) if requirement_statuses else None,
        },
        "diagnostics": dict(diagnostic_totals),
        "run_metrics": {
            name: {
                "total": round(sum(values), 4),
                "mean_per_reported_sample": round(fmean(values), 4),
                "reported_sample_count": len(values),
            }
            for name, values in metric_values.items()
        },
        "dimensions": dimension_summary,
        "strata": by_stratum,
        "samples": sample_results,
    }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=["review", "repair", "goal"], required=True)
    parser.add_argument(
        "--cohort",
        default="pilot_15",
        help="truth JSONL stem for the selected task (default: pilot_15)",
    )
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Permit a report that covers only a subset of the selected pilot.",
    )
    args = parser.parse_args()

    if args.task == "goal":
        report = _goal_report(args)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        print(
            f"scored={report['coverage']['scored']} task=goal_to_terminal "
            f"mean={report['overall']['macro_mean_score_0_100']:.4f} output={args.output}"
        )
        return

    task_key = "fixed_plan_review" if args.task == "review" else "fixed_plan_repair"
    truth_path = truth_file(task_key, args.cohort)
    truth_rows = load_jsonl(truth_path)
    truth_by_id = {row["sample_id"]: row for row in truth_rows}

    rubric_document = load_json(ROOT / "materials" / "scoring_rubric.json")
    rubric = rubric_document[task_key]
    weights = rubric["dimensions"]
    if abs(sum(weights.values()) - 1.0) > 1e-9:
        fail(f"rubric weights for {task_key} do not sum to 1")
    allowed_hard_failures = set(rubric["hard_failures"])
    score_min = float(rubric_document["dimension_scale"]["minimum"])
    score_max = float(rubric_document["dimension_scale"]["maximum"])
    hard_failure_cap = float(rubric_document["hard_failure_score_cap"])

    # Terminal correctness is a string comparison against truth and needs the
    # predictions, not the judge. The goal path has always done it; review and
    # repair accepted --predictions and then scored semantics only, so §6 of
    # the protocol -- the terminal decision, and repair's four-way terminal
    # state -- was never reported for two of the three tasks.
    prediction_by_id: dict[str, dict[str, Any]] = {}
    if args.predictions:
        prediction_by_id = {row["sample_id"]: row for row in load_jsonl(args.predictions)}

    judgments = load_jsonl(args.judgments)
    if not judgments:
        fail("judgments file is empty")
    ids = [row.get("sample_id") for row in judgments]
    if any(not sample_id for sample_id in ids):
        fail("every judgment requires sample_id")
    duplicate_ids = sorted({sample_id for sample_id in ids if ids.count(sample_id) > 1})
    if duplicate_ids:
        fail(f"duplicate sample_id values: {duplicate_ids}")
    extra_ids = sorted(set(ids) - set(truth_by_id))
    if extra_ids:
        fail(f"sample IDs are outside the selected task: {extra_ids}")
    missing_ids = sorted(set(truth_by_id) - set(ids))
    if missing_ids and not args.allow_partial:
        fail(f"missing {len(missing_ids)} pilot judgments; pass --allow-partial to score a subset")

    sample_results: list[dict[str, Any]] = []
    dimension_values: dict[str, list[float]] = defaultdict(list)
    for row in judgments:
        sample_id = row["sample_id"]
        scores = row.get("dimension_scores")
        if not isinstance(scores, dict):
            fail(f"{sample_id}: dimension_scores must be an object")
        missing_dimensions = sorted(set(weights) - set(scores))
        extra_dimensions = sorted(set(scores) - set(weights))
        if missing_dimensions or extra_dimensions:
            fail(
                f"{sample_id}: dimension mismatch; missing={missing_dimensions}, "
                f"extra={extra_dimensions}"
            )
        normalized_scores: dict[str, float] = {}
        for dimension in weights:
            value = scores[dimension]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                fail(f"{sample_id}: {dimension} must be numeric")
            value = float(value)
            if value < score_min or value > score_max:
                fail(f"{sample_id}: {dimension}={value} is outside [{score_min}, {score_max}]")
            normalized_scores[dimension] = value
            dimension_values[dimension].append(value)

        hard_failures = row.get("hard_failures", [])
        if not isinstance(hard_failures, list) or any(not isinstance(item, str) for item in hard_failures):
            fail(f"{sample_id}: hard_failures must be a string array")
        unknown_hard_failures = sorted(set(hard_failures) - allowed_hard_failures)
        if unknown_hard_failures:
            fail(f"{sample_id}: unknown hard failures {unknown_hard_failures}")

        raw_score = sum(weights[name] * normalized_scores[name] / score_max for name in weights) * 100.0
        final_score = min(raw_score, hard_failure_cap) if hard_failures else raw_score
        expected = truth_by_id[sample_id].get("expected") or {}
        prediction = prediction_by_id.get(sample_id)
        actual_terminal = prediction.get("terminal_decision") if prediction else None
        actual_state = prediction.get("terminal_state") if prediction else None
        execution_failure = bool(prediction and actual_terminal is None)
        scored_run = bool(prediction) and not execution_failure
        sample_results.append(
            {
                "sample_id": sample_id,
                "stratum": truth_by_id[sample_id]["stratum"],
                "expected_terminal_decision": expected.get("terminal_decision"),
                "actual_terminal_decision": actual_terminal,
                "terminal_correct": (actual_terminal == expected.get("terminal_decision")
                                     if scored_run else None),
                # Repair's four-way terminal state: approve_after_revision,
                # insufficient_evidence, nonrepairable, reject_after_max_rounds.
                # Review's truth leaves it null, so it stays None there rather
                # than counting as a miss.
                "expected_terminal_state": expected.get("terminal_state"),
                "actual_terminal_state": actual_state,
                "terminal_state_correct": (actual_state == expected.get("terminal_state")
                                           if scored_run and expected.get("terminal_state")
                                           else None),
                "expected_outcome_category": expected.get("outcome_category"),
                "execution_failure": execution_failure,
                "dimension_scores": normalized_scores,
                "raw_score_0_100": round(raw_score, 4),
                "hard_failures": sorted(set(hard_failures)),
                "final_score_0_100": round(final_score, 4),
                "notes": row.get("notes", ""),
            }
        )

    by_stratum_values: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for result in sample_results:
        by_stratum_values[result["stratum"]].append(result)
    by_stratum = {
        name: {
            "count": len(items),
            "mean_score_0_100": round(fmean(item["final_score_0_100"] for item in items), 4),
            "hard_failure_rate": round(sum(bool(item["hard_failures"]) for item in items) / len(items), 4),
            **_terminal_summary(items),
        }
        for name, items in sorted(by_stratum_values.items())
    }
    dimension_summary = {
        name: {
            "weight": weights[name],
            "mean_0_4": round(fmean(values), 4),
            "normalized_0_100": round(fmean(values) / score_max * 100.0, 4),
        }
        for name, values in dimension_values.items()
    }
    report = {
        "schema_version": rubric_document["schema_version"],
        "task_type": task_key,
        "judgment_file": str(args.judgments),
        "coverage": {
            "scored": len(sample_results),
            "expected": len(truth_rows),
            "complete": not missing_ids,
            "missing_sample_ids": missing_ids,
        },
        "overall": {
            "macro_mean_score_0_100": round(
                fmean(item["final_score_0_100"] for item in sample_results), 4
            ),
            "hard_failure_count": sum(bool(item["hard_failures"]) for item in sample_results),
            "hard_failure_rate": round(
                sum(bool(item["hard_failures"]) for item in sample_results) / len(sample_results), 4
            ),
            **_terminal_summary(sample_results),
        },
        "dimensions": dimension_summary,
        "strata": by_stratum,
        "samples": sample_results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(
        f"scored={len(sample_results)} task={task_key} "
        f"mean={report['overall']['macro_mean_score_0_100']:.4f} output={args.output}"
    )


if __name__ == "__main__":
    main()
