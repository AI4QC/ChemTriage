#!/usr/bin/env python3
"""Freeze a passing development analysis before any held-out MEOR run."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from run_locked_meor_matrix import (  # noqa: E402
    git_head,
    sha256_file,
    worktree_is_clean,
)
from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402
from evaluate_locked_meor_matrix import (  # noqa: E402
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    evaluate_matrix,
)
from router_htr_eval import read_jsonl  # noqa: E402


ANALYSIS_PATHS = (
    "scripts/evaluate_locked_meor_matrix.py",
    "scripts/router_htr_eval.py",
    "scripts/router_family_uncertainty.py",
    "scripts/benchmark_profiles.py",
    "scripts/run_locked_meor_matrix.py",
    "scripts/verify_meor_dataset_lock.py",
    "scripts/verify_meor_analysis_lock.py",
)


def recompute_evaluation(
    plan: dict[str, Any],
    evaluation: dict[str, Any],
) -> dict[str, Any]:
    parameters = evaluation.get("analysis_parameters") or {}
    if parameters.get("bootstrap_draws") != BOOTSTRAP_DRAWS or parameters.get(
        "bootstrap_seed"
    ) != BOOTSTRAP_SEED:
        raise ValueError("development evaluation used non-frozen analysis parameters")
    if parameters.get("decision_thresholds") != plan.get("decision_thresholds"):
        raise ValueError("development evaluation used non-frozen decision thresholds")
    return evaluate_matrix(
        plan,
        read_jsonl(Path(plan["truth_jsonl"])),
        draws=BOOTSTRAP_DRAWS,
        seed=BOOTSTRAP_SEED,
    )


def build_analysis_lock(args: argparse.Namespace) -> dict[str, Any]:
    dataset = json.loads(args.dataset_lock.read_text(encoding="utf-8"))
    dataset_problems = verify_dataset_lock(dataset)
    if dataset_problems:
        raise ValueError("dataset lock invalid: " + "; ".join(dataset_problems))
    dataset_hash = sha256_file(args.dataset_lock)
    plan = json.loads(args.development_plan.read_text(encoding="utf-8"))
    evaluation = json.loads(args.development_evaluation.read_text(encoding="utf-8"))
    if plan.get("phase") != "development" or evaluation.get("phase") != "development":
        raise ValueError("analysis lock requires development plan and evaluation")
    if plan.get("dataset_lock_sha256") != dataset_hash:
        raise ValueError("development plan belongs to a different dataset lock")
    if evaluation.get("dataset_lock_sha256") != dataset_hash:
        raise ValueError("development evaluation belongs to a different dataset lock")
    if evaluation.get("code_head") != plan.get("code_head"):
        raise ValueError("development plan/evaluation code heads differ")
    if not worktree_is_clean():
        raise ValueError("analysis freeze requires a clean analysis worktree")
    analysis_code_head = git_head()
    gates = evaluation.get("candidate_gates") or {}
    if not gates.get("eligible_for_analysis_freeze"):
        raise ValueError("development gates did not authorize an analysis freeze")
    recomputed = recompute_evaluation(plan, evaluation)
    if recomputed != evaluation:
        raise ValueError("development evaluation does not reproduce from locked raw results")
    analysis_files = {
        relative: {
            "path": relative,
            "sha256": sha256_file(PROJECT / relative),
        }
        for relative in ANALYSIS_PATHS
    }
    return {
        "schema_version": "meor_analysis_lock_v1",
        "frozen_on": args.frozen_on,
        "status": "development_analysis_frozen",
        "dataset_lock_sha256": dataset_hash,
        "development_code_head": plan["code_head"],
        "analysis_code_head": analysis_code_head,
        "inputs": {
            "dataset_lock": {
                "path": str(args.dataset_lock.resolve()),
                "sha256": dataset_hash,
            },
            "development_plan": {
                "path": str(args.development_plan.resolve()),
                "sha256": sha256_file(args.development_plan),
            },
            "development_evaluation": {
                "path": str(args.development_evaluation.resolve()),
                "sha256": sha256_file(args.development_evaluation),
            },
        },
        "analysis_files": analysis_files,
        "analysis_parameters": evaluation.get("analysis_parameters") or {},
        "development_gate_checks": gates.get("checks") or {},
        "development_metrics": {
            condition: report.get("metrics") or {}
            for condition, report in (evaluation.get("conditions") or {}).items()
        },
        "heldout_authorization": (
            "one locked held-out matrix may run with the same conditions, decoding, "
            "evaluator, metrics, and gates; no post-heldout tuning"
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frozen-on", required=True)
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument("--development-plan", type=Path, required=True)
    parser.add_argument("--development-evaluation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        payload = build_analysis_lock(args)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"analysis_lock=blocked\n{exc}", file=sys.stderr)
        return 2
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "analysis_lock": "frozen",
        "output": str(args.output),
        "dataset_lock_sha256": payload["dataset_lock_sha256"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
