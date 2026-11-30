#!/usr/bin/env python3
"""Compile and optionally execute the frozen three-condition MEOR matrix.

The script contains no model logic.  It verifies a reviewed dataset lock, reads
the conditions and repeat count from the immutable base preregistration, and
invokes the existing condition runners once per predeclared unit.  By default
it only writes/prints the exact command plan; ``--execute`` is an explicit API
spend action.  Output directories must be new, and failed units are recorded
without automatic post-hoc reruns.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402
from verify_meor_analysis_lock import verify as verify_analysis_lock  # noqa: E402
from benchmark_profiles import get_profile  # noqa: E402


EXPECTED_CONDITIONS = (
    "S-Sol",
    "M-Hetero-Fixed",
    "MEOR-S-Terra-S-Sol-v2",
)
# A 3x3 cyclic Latin square balances provider/time position: every condition is
# first, second, and third exactly once.  Repeats remain technical replicates;
# this ordering only prevents a fixed condition order from being confounded
# with quota drift, endpoint warm-up, or time of day.
BALANCED_RUN_ORDER = (
    ("S-Sol", "M-Hetero-Fixed", "MEOR-S-Terra-S-Sol-v2"),
    ("M-Hetero-Fixed", "MEOR-S-Terra-S-Sol-v2", "S-Sol"),
    ("MEOR-S-Terra-S-Sol-v2", "S-Sol", "M-Hetero-Fixed"),
)
REQUEST_TIMEOUT = "600"
MAX_RETRIES = "2"
SAMPLE_TIMEOUT = "3600"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolve_locked(path_text: str) -> Path:
    from study_paths import resolve_study_path

    return resolve_study_path(path_text, PROJECT)


def git_head() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def worktree_is_clean() -> bool:
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        check=True,
    )
    return not result.stdout.strip()


def _condition_command(
    condition: str,
    *,
    runtime: Path,
    cohort: str,
    env_file: Path,
    predictions: Path,
    raw_dir: Path,
) -> list[str]:
    common = [
        "--cohort", cohort,
        "--runtime-jsonl", str(runtime),
        "--env-file", str(env_file),
        "--output", str(predictions),
        "--raw-dir", str(raw_dir),
        "--request-timeout", REQUEST_TIMEOUT,
        "--max-retries", MAX_RETRIES,
    ]
    if condition == "MEOR-S-Terra-S-Sol-v2":
        return [sys.executable, "scripts/run_meor.py", *common]
    system = "single-agent" if condition == "S-Sol" else "chemtriage"
    return [
        sys.executable,
        "scripts/run_plan_benchmark_v1.py",
        "--system", system,
        "--task", "goal",
        "--profile", condition,
        "--temperature", "0.0",
        "--top-p", "1.0",
        "--sample-timeout", SAMPLE_TIMEOUT,
        "--retry-transient", "0",
        "--rate-card", "openai",
        "--continue-on-error",
        *common,
    ]


def compile_plan(
    lock: dict[str, Any],
    *,
    lock_path: Path,
    phase: str,
    env_file: Path,
    output_root: Path,
) -> dict[str, Any]:
    lock_path = lock_path.resolve()
    env_file = env_file.resolve()
    output_root = output_root.resolve()
    files = lock.get("files") or {}
    mechanism_path = resolve_locked(files["mechanism_manifest"]["path"])
    mechanism = json.loads(mechanism_path.read_text(encoding="utf-8"))
    conditions = tuple(mechanism.get("conditions") or [])
    if conditions != EXPECTED_CONDITIONS:
        raise ValueError(
            f"frozen conditions differ: expected={EXPECTED_CONDITIONS} got={conditions}"
        )
    repeats = int((mechanism.get("execution") or {}).get("repeats") or 0)
    if repeats != 3:
        raise ValueError(f"frozen repeat count must be 3, got {repeats}")
    frozen_order = tuple(
        tuple(row)
        for row in (mechanism.get("execution") or {}).get("balanced_run_order", [])
    )
    if frozen_order != BALANCED_RUN_ORDER:
        raise ValueError(
            "frozen balanced run order differs: "
            f"expected={BALANCED_RUN_ORDER} got={frozen_order}"
        )
    decision_thresholds = mechanism.get("decision_thresholds") or {}
    if not decision_thresholds.get("vs_s_sol") or not decision_thresholds.get(
        "vs_m_hetero_fixed"
    ):
        raise ValueError("frozen decision thresholds are missing")
    expected_committee_concurrency = get_profile(
        "M-Hetero-Fixed"
    ).committee_max_concurrency
    frozen_committee_concurrency = (
        (mechanism.get("execution") or {})
        .get("committee_max_concurrency", {})
        .get("M-Hetero-Fixed")
    )
    if frozen_committee_concurrency != expected_committee_concurrency:
        raise ValueError(
            "frozen committee concurrency differs: "
            f"expected={expected_committee_concurrency} "
            f"got={frozen_committee_concurrency}"
        )
    if phase == "development":
        runtime_key = "runtime"
        truth_key = "truth"
        cohort = str(lock.get("cohort") or "locked_dev")
    elif phase == "heldout":
        runtime_key = "heldout_runtime"
        truth_key = "heldout_truth"
        cohort = f"{lock.get('cohort') or 'locked'}_heldout"
    else:
        raise ValueError(f"unknown phase {phase!r}")
    runtime = resolve_locked(files[runtime_key]["path"])
    truth = resolve_locked(files[truth_key]["path"])
    lock_hash = sha256_file(lock_path)
    phase_root = output_root / lock_hash[:12] / phase
    runs = []
    for repeat, condition_order in enumerate(BALANCED_RUN_ORDER, start=1):
        for position, condition in enumerate(condition_order, start=1):
            run_dir = phase_root / condition / f"r{repeat}"
            predictions = run_dir / "predictions.jsonl"
            raw_dir = run_dir / "raw"
            runs.append({
                "condition": condition,
                "repeat": f"r{repeat}",
                "run_position": position,
                "run_dir": str(run_dir),
                "predictions": str(predictions),
                "raw_dir": str(raw_dir),
                "command": _condition_command(
                    condition,
                    runtime=runtime,
                    cohort=cohort,
                    env_file=env_file,
                    predictions=predictions,
                    raw_dir=raw_dir,
                ),
            })
    return {
        "schema_version": "meor_locked_matrix_plan_v1",
        "dataset_lock": str(lock_path.resolve()),
        "dataset_lock_sha256": lock_hash,
        "phase": phase,
        "cohort": cohort,
        "runtime_jsonl": str(runtime),
        "truth_jsonl": str(truth),
        "mechanism_manifest": str(mechanism_path),
        "condition_fingerprint": lock["mechanism"]["condition_fingerprint"],
        "runtime_fingerprint": lock["mechanism"]["runtime_fingerprint"],
        "decision_thresholds": decision_thresholds,
        "code_head": git_head(),
        "decoding": {
            "temperature": 0.0,
            "top_p": 1.0,
            "request_timeout_seconds": int(REQUEST_TIMEOUT),
            "per_call_max_retries": int(MAX_RETRIES),
            "outer_sample_retries": 0,
            "committee_sample_timeout_seconds": int(SAMPLE_TIMEOUT),
            "rate_card": "openai",
            "committee_max_concurrency": frozen_committee_concurrency,
        },
        "balanced_run_order": [list(row) for row in BALANCED_RUN_ORDER],
        "automatic_posthoc_reruns": False,
        "run_count": len(runs),
        "runs": runs,
    }


def _validate_fresh_outputs(plan: dict[str, Any]) -> None:
    occupied = []
    for run in plan["runs"]:
        run_dir = Path(run["run_dir"])
        if run_dir.exists() and any(run_dir.iterdir()):
            occupied.append(str(run_dir))
    if occupied:
        raise ValueError(
            "locked run directories are not empty; no overwrite/resume is allowed:\n"
            + "\n".join(occupied)
        )


def _verify_analysis_lock(path: Path, dataset_lock_hash: str) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    problems = verify_analysis_lock(payload)
    if problems:
        raise ValueError("analysis lock invalid: " + "; ".join(problems))
    if payload.get("dataset_lock_sha256") != dataset_lock_hash:
        raise ValueError("analysis lock belongs to a different dataset lock")


def _unit_stopped_for_provider_cooldown(log_path: Path) -> bool:
    return (
        log_path.is_file()
        and "provider_cooldown_stopped=true"
        in log_path.read_text(encoding="utf-8", errors="replace")
    )


def execute_plan(plan: dict[str, Any], *, analysis_lock: Path | None) -> dict[str, Any]:
    if plan["phase"] == "heldout":
        if analysis_lock is None:
            raise ValueError("held-out execution requires --analysis-lock")
        _verify_analysis_lock(analysis_lock, plan["dataset_lock_sha256"])
    _validate_fresh_outputs(plan)
    outcomes = []
    for run in plan["runs"]:
        run_dir = Path(run["run_dir"])
        run_dir.mkdir(parents=True, exist_ok=False)
        log_path = run_dir / "run.log"
        print(
            f"[{run['condition']} {run['repeat']}] "
            + shlex.join(run["command"]),
            flush=True,
        )
        with log_path.open("w", encoding="utf-8") as log:
            completed = subprocess.run(
                run["command"],
                cwd=PROJECT,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        provider_cooldown_stopped = _unit_stopped_for_provider_cooldown(log_path)
        outcomes.append({
            "condition": run["condition"],
            "repeat": run["repeat"],
            "exit_code": completed.returncode,
            "log": str(log_path),
            "provider_cooldown_stopped": provider_cooldown_stopped,
        })
        if provider_cooldown_stopped:
            break
    return {
        "schema_version": "meor_locked_matrix_execution_v1",
        "dataset_lock_sha256": plan["dataset_lock_sha256"],
        "phase": plan["phase"],
        "code_head": plan["code_head"],
        "outcomes": outcomes,
        "matrix_stopped_on_provider_cooldown": any(
            row["provider_cooldown_stopped"] for row in outcomes
        ),
        "all_units_exit_zero": all(row["exit_code"] == 0 for row in outcomes),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument("--phase", choices=("development", "heldout"), required=True)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--plan-out", type=Path, required=True)
    parser.add_argument("--analysis-lock", type=Path)
    parser.add_argument("--execute", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    lock = json.loads(args.dataset_lock.read_text(encoding="utf-8"))
    problems = verify_dataset_lock(lock)
    if problems:
        print("dataset_lock=FAIL", file=sys.stderr)
        for problem in problems:
            print(f"  {problem}", file=sys.stderr)
        return 2
    if not args.env_file.is_file():
        print(f"missing env file: {args.env_file}", file=sys.stderr)
        return 2
    if args.execute and not worktree_is_clean():
        print(
            "locked_matrix=blocked\nofficial locked execution requires a clean worktree",
            file=sys.stderr,
        )
        return 2
    try:
        plan = compile_plan(
            lock,
            lock_path=args.dataset_lock,
            phase=args.phase,
            env_file=args.env_file,
            output_root=args.output_root,
        )
        _validate_fresh_outputs(plan)
        args.plan_out.parent.mkdir(parents=True, exist_ok=True)
        args.plan_out.write_text(
            json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(json.dumps({
            "plan": str(args.plan_out),
            "phase": plan["phase"],
            "runs": plan["run_count"],
            "execute": bool(args.execute),
        }, indent=2))
        if not args.execute:
            for run in plan["runs"]:
                print(shlex.join(run["command"]))
            return 0
        execution = execute_plan(plan, analysis_lock=args.analysis_lock)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"locked_matrix=blocked\n{exc}", file=sys.stderr)
        return 2
    execution_path = args.plan_out.with_name("execution_summary.json")
    execution_path.write_text(
        json.dumps(execution, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(f"execution_summary={execution_path}")
    return 0 if execution["all_units_exit_zero"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
