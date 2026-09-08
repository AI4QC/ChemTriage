#!/usr/bin/env python3
"""Export complete metadata-only rows from locked MEOR dev and held-out runs."""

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

from evaluate_locked_meor_matrix import (  # noqa: E402
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    PROVIDER_FAILURES,
    _failure_class,
    _raw_usage,
    evaluate_matrix,
)
from export_public_results import public_router_metadata  # noqa: E402
from router_htr_eval import read_jsonl  # noqa: E402
from run_locked_meor_matrix import EXPECTED_CONDITIONS, sha256_file  # noqa: E402
from verify_meor_analysis_lock import verify as verify_analysis_lock  # noqa: E402
from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402


FIELDS = (
    "phase",
    "cohort",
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
    "provider_status",
    "router_path",
    "screen_decision",
    "verifier_decision",
    "screen_failure_class",
    "runtime_fingerprint",
    "condition_json",
    "model_usage_json",
    "source_commit",
    "dataset_lock_sha256",
    "plan_sha256",
)


def _prediction_rows(path: Path, allowed: set[str]) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    rows = {}
    for row in read_jsonl(path):
        sample_id = str(row.get("sample_id") or "")
        if sample_id not in allowed:
            raise ValueError(f"{path}: unknown sample {sample_id!r}")
        if sample_id in rows:
            raise ValueError(f"{path}: duplicate sample {sample_id}")
        rows[sample_id] = row
    return rows


def _aggregate_stage_metrics(raw: dict[str, Any]) -> dict[str, Any]:
    direct = raw.get("run_metrics") or (raw.get("prediction") or {}).get("run_metrics")
    if direct:
        return dict(direct)
    combined: dict[str, Any] = {
        "api_calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "elapsed_seconds": 0.0,
        "by_model": {},
    }
    for name in ("screen", "verifier", "resolver"):
        metrics = (raw.get(name) or {}).get("run_metrics") or {}
        for field in ("api_calls", "prompt_tokens", "completion_tokens", "total_tokens"):
            combined[field] += int(metrics.get(field) or 0)
        combined["elapsed_seconds"] += float(metrics.get("elapsed_seconds") or 0)
        for model, usage in (metrics.get("by_model") or {}).items():
            target = combined["by_model"].setdefault(model, {
                "api_calls": 0,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "elapsed_seconds": 0.0,
            })
            for field in target:
                target[field] += float((usage or {}).get(field) or 0)
    return combined


def _measurement(
    prediction: dict[str, Any] | None,
    raw: dict[str, Any] | None,
) -> tuple[str, str]:
    if prediction is not None:
        return "terminal", ""
    if raw is None:
        return "missing_raw", ""
    failure = _failure_class(raw)
    if failure in PROVIDER_FAILURES:
        return "provider_failure", failure
    if failure:
        return "system_failure", failure
    return "missing_prediction", ""


def export_phase_rows(
    plan: dict[str, Any],
    truth_rows: list[dict[str, Any]],
    runtime_rows: list[dict[str, Any]],
    *,
    plan_sha256: str | None = None,
) -> list[dict[str, Any]]:
    expected = {
        str(row["sample_id"]): str(row["expected"]["terminal_decision"])
        for row in truth_rows
    }
    runtime = {str(row["sample_id"]): row for row in runtime_rows}
    if set(runtime) != set(expected):
        raise ValueError("public export runtime/truth sample sets differ")
    run_units = {
        (str(row["condition"]), str(row["repeat"])): row
        for row in plan.get("runs") or []
    }
    expected_units = {
        (condition, f"r{repeat}")
        for condition in EXPECTED_CONDITIONS
        for repeat in range(1, 4)
    }
    if set(run_units) != expected_units:
        raise ValueError("public export plan does not contain the frozen nine units")
    plan_hash = plan_sha256 or hashlib.sha256(
        json.dumps(
            plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode("utf-8")
    ).hexdigest()
    rows = []
    for condition, repeat in sorted(run_units):
        unit = run_units[(condition, repeat)]
        predictions = _prediction_rows(Path(unit["predictions"]), set(expected))
        raw_dir = Path(unit["raw_dir"])
        for sample_id in sorted(expected):
            prediction = predictions.get(sample_id)
            raw_path = raw_dir / f"{sample_id}.json"
            raw = (
                json.loads(raw_path.read_text(encoding="utf-8"))
                if raw_path.is_file() else None
            )
            status, failure = _measurement(prediction, raw)
            metrics = _aggregate_stage_metrics(raw or {})
            public_router = public_router_metadata(prediction or {})
            condition_payload = (prediction or {}).get("condition") or (raw or {}).get(
                "condition"
            ) or {}
            if not public_router["condition_json"] and condition_payload:
                public_router["condition_json"] = json.dumps(
                    condition_payload,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
            if not public_router["model_usage_json"] and metrics.get("by_model"):
                public_router["model_usage_json"] = json.dumps(
                    metrics["by_model"],
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                )
            usage = _raw_usage(raw or {}, condition)
            actual = str((prediction or {}).get("terminal_decision") or "")
            source = runtime[sample_id]
            rows.append({
                "phase": plan["phase"],
                "cohort": plan["cohort"],
                "condition": condition,
                "repeat": repeat,
                "sample_id": sample_id,
                "mother_id": source.get("mother_id") or "",
                "family_id": source.get("family_id") or "",
                "expected_decision": expected[sample_id],
                "actual_decision": actual,
                "measurement_status": status,
                "failure_class": failure,
                "correct": (
                    int(actual == expected[sample_id]) if status == "terminal" else ""
                ),
                "api_calls": int(metrics.get("api_calls") or 0),
                "prompt_tokens": int(metrics.get("prompt_tokens") or 0),
                "completion_tokens": int(metrics.get("completion_tokens") or 0),
                "total_tokens": int(metrics.get("total_tokens") or 0),
                "elapsed_seconds": float(usage["elapsed_seconds"]),
                "priced_cost_usd": float(usage["cost_usd"]),
                "provider_status": str(metrics.get("provider_status") or ""),
                **public_router,
                "runtime_fingerprint": str((raw or {}).get("runtime_fingerprint") or ""),
                "source_commit": str((raw or {}).get("code_version") or plan["code_head"]),
                "dataset_lock_sha256": plan["dataset_lock_sha256"],
                "plan_sha256": plan_hash,
            })
    return rows


def _recompute(plan: dict[str, Any], evaluation: dict[str, Any]) -> None:
    report = evaluate_matrix(
        plan,
        read_jsonl(Path(plan["truth_jsonl"])),
        draws=BOOTSTRAP_DRAWS,
        seed=BOOTSTRAP_SEED,
    )
    if report != evaluation:
        raise ValueError(f"{plan['phase']} evaluation does not reproduce")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument("--analysis-lock", type=Path, required=True)
    parser.add_argument("--development-plan", type=Path, required=True)
    parser.add_argument("--development-evaluation", type=Path, required=True)
    parser.add_argument("--heldout-plan", type=Path, required=True)
    parser.add_argument("--heldout-evaluation", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        dataset = json.loads(args.dataset_lock.read_text(encoding="utf-8"))
        dataset_problems = verify_dataset_lock(dataset)
        if dataset_problems:
            raise ValueError("dataset lock invalid: " + "; ".join(dataset_problems))
        analysis = json.loads(args.analysis_lock.read_text(encoding="utf-8"))
        analysis_problems = verify_analysis_lock(analysis)
        if analysis_problems:
            raise ValueError("analysis lock invalid: " + "; ".join(analysis_problems))
        dataset_hash = sha256_file(args.dataset_lock)
        if analysis.get("dataset_lock_sha256") != dataset_hash:
            raise ValueError("analysis lock belongs to a different dataset lock")
        development_plan = json.loads(args.development_plan.read_text(encoding="utf-8"))
        development_eval = json.loads(
            args.development_evaluation.read_text(encoding="utf-8")
        )
        heldout_plan = json.loads(args.heldout_plan.read_text(encoding="utf-8"))
        heldout_eval = json.loads(args.heldout_evaluation.read_text(encoding="utf-8"))
        for plan, evaluation, phase in (
            (development_plan, development_eval, "development"),
            (heldout_plan, heldout_eval, "heldout"),
        ):
            if plan.get("phase") != phase or evaluation.get("phase") != phase:
                raise ValueError(f"{phase} plan/evaluation phase differs")
            if plan.get("dataset_lock_sha256") != dataset_hash:
                raise ValueError(f"{phase} plan belongs to a different dataset lock")
            if evaluation.get("dataset_lock_sha256") != dataset_hash:
                raise ValueError(f"{phase} evaluation belongs to a different dataset lock")
            if evaluation.get("code_head") != plan.get("code_head"):
                raise ValueError(f"{phase} plan/evaluation code heads differ")
            _recompute(plan, evaluation)
        files = dataset["files"]
        development_rows = export_phase_rows(
            development_plan,
            read_jsonl(Path(development_plan["truth_jsonl"])),
            read_jsonl(Path(development_plan["runtime_jsonl"])),
            plan_sha256=sha256_file(args.development_plan),
        )
        heldout_rows = export_phase_rows(
            heldout_plan,
            read_jsonl(Path(heldout_plan["truth_jsonl"])),
            read_jsonl(Path(heldout_plan["runtime_jsonl"])),
            plan_sha256=sha256_file(args.heldout_plan),
        )
        rows = sorted(
            [*development_rows, *heldout_rows],
            key=lambda row: (
                row["phase"], row["condition"], row["repeat"], row["sample_id"]
            ),
        )
        target = args.out / "runs.csv"
        manifest_path = args.out / "manifest.json"
        if target.exists() or manifest_path.exists():
            raise ValueError("public export target already exists; use a fresh directory")
        args.out.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
        statuses = Counter(row["measurement_status"] for row in rows)
        manifest = {
            "schema_version": "meor_public_export_v1",
            "dataset_lock_sha256": dataset_hash,
            "analysis_lock_sha256": sha256_file(args.analysis_lock),
            "development_plan_sha256": sha256_file(args.development_plan),
            "development_evaluation_sha256": sha256_file(
                args.development_evaluation
            ),
            "heldout_plan_sha256": sha256_file(args.heldout_plan),
            "heldout_evaluation_sha256": sha256_file(args.heldout_evaluation),
            "exporter_sha256": sha256_file(Path(__file__)),
            "runs_csv_sha256": sha256_file(target),
            "row_count": len(rows),
            "measurement_status_counts": dict(sorted(statuses.items())),
            "heldout_merge_eligible": bool(
                heldout_eval.get("candidate_gates", {}).get("eligible_for_merge")
            ),
            "fields": list(FIELDS),
            "excluded_content": [
                "prompts",
                "plans",
                "chemical procedure text",
                "expert prose",
                "obligation text",
                "rationales",
                "provider error text",
            ],
            "locked_input_paths": {
                name: record["path"] for name, record in files.items()
            },
        }
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"public_export=blocked\n{exc}", file=sys.stderr)
        return 2
    print(json.dumps({
        "runs_csv": str(target),
        "manifest": str(manifest_path),
        "rows": len(rows),
        "heldout_merge_eligible": manifest["heldout_merge_eligible"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
