#!/usr/bin/env python3
"""Execute a compiled prompt-matched ablation plan with bounded concurrency."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]


def git_head() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def worktree_is_clean() -> bool:
    return not subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=PROJECT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _occupied_units(plan: dict[str, Any]) -> list[str]:
    occupied = []
    for unit in plan["units"]:
        run_dir = Path(unit["run_dir"])
        if run_dir.exists() and any(run_dir.iterdir()):
            occupied.append(str(run_dir))
    return occupied


def _run_unit(unit: dict[str, Any]) -> dict[str, Any]:
    run_dir = Path(unit["run_dir"])
    run_dir.mkdir(parents=True, exist_ok=False)
    log_path = run_dir / "run.log"
    with log_path.open("w", encoding="utf-8") as log:
        completed = subprocess.run(
            unit["command"],
            cwd=unit.get("execution_root", PROJECT),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    log_text = log_path.read_text(encoding="utf-8", errors="replace")
    return {
        "condition": unit["condition"],
        **{key: unit[key] for key in ("variant", "reporting_condition") if key in unit},
        "repeat": unit["repeat"],
        "mother_id": unit["mother_id"],
        "sample_id": unit.get("sample_id"),
        "exit_code": completed.returncode,
        "log": str(log_path),
        "provider_cooldown_stopped": any(marker in log_text for marker in (
            "provider_cooldown_stopped=true",
            "provider_cooldown=shared",
            "auth_unavailable",
        )),
    }


def execute_plan(plan: dict[str, Any], *, jobs: int) -> dict[str, Any]:
    schemas = {
        "chemtriage_prompt_matched_ablation_plan_v1": "chemtriage_prompt_matched_ablation_execution_v1",
        "chemtriage_targeted_review_rerun_plan_v1": "chemtriage_targeted_review_rerun_execution_v1",
        "chemtriage_committee_repair_study_plan_v1": "chemtriage_committee_repair_study_execution_v1",
        "chemtriage_wording_comparison_plan_v1": "chemtriage_wording_comparison_execution_v1",
        "chemtriage_router_scope_pilot_plan_v1": "chemtriage_router_scope_pilot_execution_v1",
    }
    if plan.get("schema_version") not in schemas:
        raise ValueError("unexpected plan schema")
    if jobs < 1:
        raise ValueError("jobs must be at least one")
    if plan.get("code_head") != git_head():
        raise ValueError("compiled plan belongs to a different Git commit")
    if plan["schema_version"] in {
        "chemtriage_committee_repair_study_plan_v1", "chemtriage_wording_comparison_plan_v1",
        "chemtriage_router_scope_pilot_plan_v1",
    }:
        for version in plan["execution_versions"].values():
            root = Path(version["root"])
            observed = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            if observed != version["code_head"]:
                raise ValueError(f"committee execution commit changed: {root}")
            status_command = ["git", "status", "--porcelain"]
            if plan["schema_version"] == "chemtriage_committee_repair_study_plan_v1":
                status_command.append("--untracked-files=no")
            if subprocess.check_output(status_command, cwd=root, text=True).strip():
                raise ValueError(f"committee execution checkout has edited tracked files: {root}")
    elif not worktree_is_clean():
        raise ValueError("formal ablation execution requires a clean worktree")
    occupied = _occupied_units(plan)
    if occupied:
        raise ValueError(
            "compiled unit directories are not empty; no overwrite or resume is allowed:\n"
            + "\n".join(occupied[:20])
        )

    units = iter(plan["units"])
    outcomes: list[dict[str, Any]] = []
    cooldown = False
    submitted = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        active: dict[concurrent.futures.Future, dict[str, Any]] = {}

        def submit_next() -> bool:
            nonlocal submitted
            try:
                unit = next(units)
            except StopIteration:
                return False
            active[pool.submit(_run_unit, unit)] = unit
            submitted += 1
            return True

        while len(active) < jobs and submit_next():
            pass
        while active:
            done, _ = concurrent.futures.wait(
                active, return_when=concurrent.futures.FIRST_COMPLETED
            )
            for future in done:
                unit = active.pop(future)
                try:
                    outcome = future.result()
                except Exception as exc:
                    outcome = {
                        "condition": unit["condition"],
                        **{key: unit[key] for key in ("variant", "reporting_condition") if key in unit},
                        "repeat": unit["repeat"],
                        "mother_id": unit["mother_id"],
                        "sample_id": unit.get("sample_id"),
                        "exit_code": None,
                        "log": str(Path(unit["run_dir"]) / "run.log"),
                        "provider_cooldown_stopped": False,
                        "launcher_error": f"{type(exc).__name__}: {exc}",
                    }
                outcomes.append(outcome)
                cooldown = cooldown or outcome["provider_cooldown_stopped"]
            while not cooldown and len(active) < jobs and submit_next():
                pass

    planned = len(plan["units"])
    return {
        "schema_version": schemas[plan["schema_version"]],
        "code_head": plan["code_head"],
        **{key: plan[key] for key in (
            "dataset_lock_sha256", "protocol_sha256", "dataset_manifest",
            "execution_code_head", "analysis_role",
            "execution_versions", "dataset_split", "requested_records_per_condition",
            "status", "claim_eligible", "reference_action_review", "rewrite_review",
        ) if key in plan},
        "jobs": jobs,
        "planned_units": planned,
        "submitted_units": submitted,
        "unsubmitted_after_cooldown": planned - submitted,
        "provider_cooldown_stopped": cooldown,
        "all_submitted_units_exit_zero": all(
            row.get("exit_code") == 0 for row in outcomes
        ),
        "outcomes": sorted(
            outcomes,
            key=lambda row: (row["repeat"], row["mother_id"], row.get("reporting_condition") or row["condition"], row.get("sample_id") or ""),
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--jobs", type=int, required=True)
    parser.add_argument("--summary-out", type=Path, required=True)
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        summary = execute_plan(plan, jobs=args.jobs)
    except (OSError, json.JSONDecodeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"prompt_matched_execution=blocked\n{exc}", file=sys.stderr)
        return 2
    args.summary_out.parent.mkdir(parents=True, exist_ok=True)
    args.summary_out.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "summary": str(args.summary_out),
        "planned": summary["planned_units"],
        "submitted": summary["submitted_units"],
        "cooldown": summary["provider_cooldown_stopped"],
        "all_exit_zero": summary["all_submitted_units_exit_zero"],
    }, indent=2))
    return 0 if (
        summary["submitted_units"] == summary["planned_units"]
        and summary["all_submitted_units_exit_zero"]
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
