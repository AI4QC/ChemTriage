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


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def fail(message: str) -> None:
    raise SystemExit(f"score input error: {message}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=["review", "repair"], required=True)
    parser.add_argument("--judgments", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--allow-partial",
        action="store_true",
        help="Permit a report that covers only a subset of the selected pilot.",
    )
    args = parser.parse_args()

    task_key = "fixed_plan_review" if args.task == "review" else "fixed_plan_repair"
    truth_path = ROOT / "truth" / task_key / "pilot_15.truth.jsonl"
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
        sample_results.append(
            {
                "sample_id": sample_id,
                "stratum": truth_by_id[sample_id]["stratum"],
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
