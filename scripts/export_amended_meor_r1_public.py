#!/usr/bin/env python3
"""Export one metadata-only row for every requested held-out-r1 decision.

The export is derived from the same frozen plan, raw usage records, terminal
predictions, and committee-checker correction used by the amended r1
evaluator.  It deliberately excludes prompts, chemical procedure text, model
responses, expert prose, obligation text, rationales, and provider error text.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from evaluate_amended_meor_r1 import (  # noqa: E402
    checker_usage_by_sample,
    prepare_r1,
    verify_checker_deviation,
)
from evaluate_locked_meor_matrix import (  # noqa: E402
    _raw_usage,
)
from export_locked_meor_public import (  # noqa: E402
    _aggregate_stage_metrics,
    _measurement,
    _prediction_rows,
)
from export_public_results import public_router_metadata  # noqa: E402
from router_htr_eval import read_jsonl  # noqa: E402
from run_locked_meor_matrix import EXPECTED_CONDITIONS, sha256_file  # noqa: E402
from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402


PUBLIC_FIELDS = (
    "condition",
    "repeat",
    "sample_id",
    "mother_id",
    "family_id",
    "expected_decision",
    "actual_decision",
    "measurement_status",
    "failure_class",
    "correct",
    "api_calls",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "elapsed_seconds",
    "priced_cost_usd",
    "checker_api_calls",
    "checker_prompt_tokens",
    "checker_completion_tokens",
    "checker_cost_usd",
    "router_path",
    "screen_decision",
    "verifier_decision",
    "screen_failure_class",
    "runtime_fingerprint",
    "source_commit",
    "dataset_lock_sha256",
    "plan_sha256",
)

EXCLUDED_CONTENT = (
    "prompts",
    "chemical procedure text",
    "model responses",
    "expert prose",
    "obligation text",
    "rationales",
    "provider error text",
    "credentials",
    "local absolute paths",
)


def _safe_int(value: Any) -> int:
    return int(float(value or 0))


def build_r1_rows(
    plan: dict[str, Any],
    truth_rows: list[dict[str, Any]],
    runtime_rows: list[dict[str, Any]],
    checker_rows: dict[str, dict[str, float]],
    *,
    plan_sha256: str | None = None,
) -> list[dict[str, Any]]:
    expected = {
        str(row["sample_id"]): str(row["expected"]["terminal_decision"])
        for row in truth_rows
    }
    runtime = {str(row["sample_id"]): row for row in runtime_rows}
    if set(runtime) != set(expected):
        raise ValueError("r1 public export runtime/truth sample sets differ")
    if set(checker_rows) - set(expected):
        raise ValueError("checker correction contains a sample outside held-out r1")

    run_index: dict[tuple[str, str], dict[str, Any]] = {}
    for unit in plan.get("runs") or []:
        key = (str(unit.get("condition") or ""), str(unit.get("repeat") or ""))
        if key in run_index:
            raise ValueError(f"duplicate held-out run unit {key}")
        run_index[key] = unit
    missing_units = [
        (condition, "r1")
        for condition in EXPECTED_CONDITIONS
        if (condition, "r1") not in run_index
    ]
    if missing_units:
        raise ValueError(f"held-out plan lacks r1 units: {missing_units}")

    plan_hash = plan_sha256 or hashlib.sha256(
        json.dumps(
            plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()
    rows: list[dict[str, Any]] = []
    for condition in EXPECTED_CONDITIONS:
        unit = run_index[(condition, "r1")]
        predictions = _prediction_rows(Path(unit["predictions"]), set(expected))
        raw_dir = Path(unit["raw_dir"])
        for sample_id in sorted(expected):
            raw_path = raw_dir / f"{sample_id}.json"
            if not raw_path.is_file():
                raise ValueError(f"{condition}/r1 lacks raw record for {sample_id}")
            raw = json.loads(raw_path.read_text(encoding="utf-8"))
            if str(raw.get("sample_id") or "") != sample_id:
                raise ValueError(f"{condition}/r1 raw sample ID differs for {sample_id}")

            prediction = predictions.get(sample_id)
            measurement_status, failure_class = _measurement(prediction, raw)
            metrics = _aggregate_stage_metrics(raw)
            usage = _raw_usage(raw, condition)
            correction = (
                checker_rows.get(sample_id) or {}
                if condition == "M-Hetero-Fixed"
                else {}
            )
            checker_calls = _safe_int(correction.get("api_calls"))
            checker_prompt = _safe_int(correction.get("prompt_tokens"))
            checker_completion = _safe_int(correction.get("completion_tokens"))
            checker_cost = float(correction.get("cost_usd") or 0.0)
            actual = str((prediction or {}).get("terminal_decision") or "")
            router = public_router_metadata(prediction or {})
            source = runtime[sample_id]

            rows.append(
                {
                    "condition": condition,
                    "repeat": "r1",
                    "sample_id": sample_id,
                    "mother_id": str(source.get("mother_id") or ""),
                    "family_id": str(source.get("family_id") or ""),
                    "expected_decision": expected[sample_id],
                    "actual_decision": actual,
                    "measurement_status": measurement_status,
                    "failure_class": failure_class,
                    "correct": (
                        int(actual == expected[sample_id])
                        if measurement_status == "terminal"
                        else ""
                    ),
                    "api_calls": _safe_int(metrics.get("api_calls"))
                    + checker_calls,
                    "prompt_tokens": _safe_int(metrics.get("prompt_tokens"))
                    + checker_prompt,
                    "completion_tokens": _safe_int(
                        metrics.get("completion_tokens")
                    )
                    + checker_completion,
                    "total_tokens": _safe_int(metrics.get("total_tokens"))
                    + checker_prompt
                    + checker_completion,
                    "elapsed_seconds": float(usage["elapsed_seconds"]),
                    "priced_cost_usd": round(
                        float(usage["cost_usd"]) + checker_cost, 9
                    ),
                    "checker_api_calls": checker_calls,
                    "checker_prompt_tokens": checker_prompt,
                    "checker_completion_tokens": checker_completion,
                    "checker_cost_usd": round(checker_cost, 9),
                    "router_path": router["router_path"],
                    "screen_decision": router["screen_decision"],
                    "verifier_decision": router["verifier_decision"],
                    "screen_failure_class": router["screen_failure_class"],
                    "runtime_fingerprint": str(
                        raw.get("runtime_fingerprint") or ""
                    ),
                    "source_commit": str(
                        raw.get("code_version") or plan.get("code_head") or ""
                    ),
                    "dataset_lock_sha256": str(
                        plan.get("dataset_lock_sha256") or ""
                    ),
                    "plan_sha256": plan_hash,
                }
            )
    return rows


def verify_against_evaluation(
    rows: list[dict[str, Any]], evaluation: dict[str, Any]
) -> None:
    expected_count = int(evaluation.get("requested_samples_per_condition") or 0)
    expected_conditions = evaluation.get("conditions") or {}
    for condition in EXPECTED_CONDITIONS:
        selected = [row for row in rows if row["condition"] == condition]
        if len(selected) != expected_count:
            raise ValueError(
                f"{condition}: public row count {len(selected)} != {expected_count}"
            )
        execution = (expected_conditions.get(condition) or {}).get("execution") or {}
        statuses = Counter(row["measurement_status"] for row in selected)
        observed = {
            "terminal_runs": statuses["terminal"],
            "provider_failures": statuses["provider_failure"],
            "system_failures": statuses["system_failure"],
            "total_api_calls": sum(int(row["api_calls"]) for row in selected),
            "total_cost_usd": round(
                sum(float(row["priced_cost_usd"]) for row in selected), 6
            ),
            "total_elapsed_seconds": sum(
                float(row["elapsed_seconds"]) for row in selected
            ),
        }
        expected = {
            "terminal_runs": int(execution.get("terminal_runs") or 0),
            "provider_failures": len(execution.get("provider_failures") or []),
            "system_failures": len(execution.get("system_failures") or []),
            "total_api_calls": int(execution.get("total_api_calls") or 0),
            "total_cost_usd": round(float(execution.get("total_cost_usd") or 0), 6),
            "total_elapsed_seconds": float(
                execution.get("total_elapsed_seconds") or 0
            ),
        }
        for key in (
            "terminal_runs",
            "provider_failures",
            "system_failures",
            "total_api_calls",
            "total_cost_usd",
        ):
            if observed[key] != expected[key]:
                raise ValueError(
                    f"{condition}: public {key}={observed[key]} "
                    f"differs from evaluation {expected[key]}"
                )
        if abs(
            float(observed["total_elapsed_seconds"])
            - float(expected["total_elapsed_seconds"])
        ) > 0.000001:
            raise ValueError(f"{condition}: public elapsed time differs from evaluation")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--evaluation", type=Path, required=True)
    parser.add_argument("--checker-deviation", type=Path, required=True)
    parser.add_argument("--committee-serial-log", type=Path, required=True)
    parser.add_argument(
        "--committee-shard-root", type=Path, action="append", default=[]
    )
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    try:
        if args.out.exists():
            raise ValueError(f"public export target already exists: {args.out}")
        lock = json.loads(args.dataset_lock.read_text(encoding="utf-8"))
        lock_problems = verify_dataset_lock(lock)
        if lock_problems:
            raise ValueError("dataset lock invalid: " + "; ".join(lock_problems))
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        evaluation = json.loads(args.evaluation.read_text(encoding="utf-8"))
        dataset_hash = sha256_file(args.dataset_lock)
        plan_hash = sha256_file(args.plan)
        source_binding = evaluation.get("source_binding") or {}
        if plan.get("dataset_lock_sha256") != dataset_hash:
            raise ValueError("held-out plan belongs to another dataset lock")
        if source_binding.get("dataset_lock_sha256") != dataset_hash:
            raise ValueError("evaluation belongs to another dataset lock")
        if source_binding.get("heldout_plan_sha256") != plan_hash:
            raise ValueError("evaluation belongs to another held-out plan")

        allowed = set(lock.get("dataset", {}).get("heldout_sample_ids") or [])
        if len(allowed) != 102:
            raise ValueError(f"dataset lock has {len(allowed)} held-out samples")
        checker_rows = checker_usage_by_sample(
            args.committee_serial_log, args.committee_shard_root, allowed
        )
        deviation = json.loads(args.checker_deviation.read_text(encoding="utf-8"))
        checker_totals = verify_checker_deviation(deviation, checker_rows)
        prepare_r1(plan, allowed, checker_rows)

        truth_path = Path(plan["truth_jsonl"])
        runtime_path = Path(plan["runtime_jsonl"])
        truth_rows = read_jsonl(truth_path)
        runtime_rows = read_jsonl(runtime_path)
        rows = build_r1_rows(
            plan,
            truth_rows,
            runtime_rows,
            checker_rows,
            plan_sha256=plan_hash,
        )
        verify_against_evaluation(rows, evaluation)

        args.out.mkdir(parents=True)
        runs_path = args.out / "runs.csv"
        with runs_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=PUBLIC_FIELDS, lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
        statuses = Counter(row["measurement_status"] for row in rows)
        manifest = {
            "schema_version": "meor_amended_r1_public_export_v1",
            "analysis_scope": "protocol-amended held-out r1 only",
            "conditions": list(EXPECTED_CONDITIONS),
            "requested_samples_per_condition": 102,
            "row_count": len(rows),
            "measurement_status_counts": dict(sorted(statuses.items())),
            "fields": list(PUBLIC_FIELDS),
            "excluded_content": list(EXCLUDED_CONTENT),
            "dataset_lock_sha256": dataset_hash,
            "heldout_plan_sha256": plan_hash,
            "evaluation_sha256": sha256_file(args.evaluation),
            "checker_deviation_sha256": sha256_file(args.checker_deviation),
            "checker_totals_verified": checker_totals,
            "runs_csv_sha256": sha256_file(runs_path),
        }
        manifest_path = args.out / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
    except (OSError, KeyError, json.JSONDecodeError, ValueError) as error:
        print(f"amended_r1_public_export=blocked\n{error}", file=sys.stderr)
        return 2

    print(
        json.dumps(
            {
                "runs_csv": str(runs_path),
                "manifest": str(manifest_path),
                "rows": len(rows),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
