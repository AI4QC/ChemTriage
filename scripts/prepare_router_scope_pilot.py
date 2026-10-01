#!/usr/bin/env python3
"""Prepare 30 candidate Scope-router runs; reuse the observed development baseline."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import RATE_CARDS, SOL, TERRA  # noqa: E402
from build_wording_control_pilot import _read_jsonl  # noqa: E402
from compile_prompt_matched_ablation import condition_command  # noqa: E402
from execute_prompt_matched_ablation_plan import git_head  # noqa: E402
from export_locked_meor_public import _prediction_rows  # noqa: E402

SCHEMA = "chemtriage_router_scope_pilot_plan_v1"
CANDIDATE_HEAD = "21960ed3ea5dcf453825fe4ad0eefff287f70286"
CANDIDATE_CONDITION = "MEOR-S-Terra-S-Sol-v4-scope"
BASELINE_CONDITION = "MEOR-S-Terra-S-Sol-v3"
DEFAULT_EXECUTION_ROOT = Path("/Users/nagato/.codex/worktrees/chemtriage-scope-validation/ChemConsensus")
DEFAULT_BASELINE_PLAN = Path("/Users/nagato/.codex/worktrees/chemtriage-repaired-validation/ChemConsensus/results/prompt_matched_ablation/current_account_20261001/plan.json")
DEFAULT_OUTPUT_ROOT = PROJECT / "results/correction_experiments_20261001/router_scope"


def prepare(*, execution_root: Path, baseline_plan: Path, output_root: Path, env_file: Path | None = None) -> dict:
    execution_root, baseline_plan, output_root = (path.resolve() for path in (execution_root, baseline_plan, output_root))
    if output_root == execution_root or execution_root in output_root.parents:
        raise ValueError("output must be outside the clean execution checkout")
    if output_root.exists() and any(path.name != "plan.json" for path in output_root.iterdir()):
        raise ValueError("output contains attempts or analysis; choose a new root to preserve them")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=execution_root, text=True).strip()
    if head != CANDIDATE_HEAD:
        raise ValueError("candidate execution checkout must be 21960ed")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=execution_root, text=True).strip():
        raise ValueError("candidate execution checkout must remain clean")
    python = execution_root / ".venv/bin/python"
    if not python.is_file():
        raise ValueError(f"execution Python is absent: {python}")
    baseline = json.loads(baseline_plan.read_text(encoding="utf-8"))
    if baseline.get("dataset_split") != "development" or baseline.get("repeats") != 1:
        raise ValueError("baseline must be the observed one-repeat development pilot")
    runtime_path, truth_path = Path(baseline["runtime_jsonl"]), Path(baseline["truth_jsonl"])
    runtime, truth = _read_jsonl(runtime_path), _read_jsonl(truth_path)
    if set(runtime) != set(truth) or len(runtime) != 30 or len({row["mother_id"] for row in runtime.values()}) != 10:
        raise ValueError("expected the original 10-mother/30-record development runtime and truth")
    baseline_units = []
    seen = set()
    cohort = None
    for unit in baseline["units"]:
        if unit["condition"] != "Ledger-Router":
            continue
        command = unit["command"]
        cohort = command[command.index("--cohort") + 1]
        if env_file is None:
            env_file = Path(command[command.index("--env-file") + 1])
        sample_ids = unit.get("sample_ids") or [unit["sample_id"]]
        predictions = _prediction_rows(Path(unit["predictions"]), set(sample_ids))
        if set(predictions) != set(sample_ids):
            raise ValueError(f"baseline predictions are incomplete: {unit['predictions']}; do not rerun them here")
        for sid in sample_ids:
            if sid in seen or sid not in truth or runtime[sid]["mother_id"] != truth[sid]["mother_id"]:
                raise ValueError(f"baseline/runtime/truth identity differs: {sid}")
            seen.add(sid)
            baseline_units.append({"sample_id": sid, "mother_id": truth[sid]["mother_id"],
                                   "predictions": unit["predictions"], "raw_dir": unit["raw_dir"], "run_dir": unit["run_dir"]})
    if seen != set(truth):
        raise ValueError("baseline units must cover these same 30 samples exactly once")
    units = []
    for sid in sorted(truth, key=lambda sid: (truth[sid]["mother_id"], sid)):
        directory = output_root / "units" / sid
        predictions, raw_dir = directory / "predictions.jsonl", directory / "raw"
        command = condition_command("Ledger-Router", runtime=runtime_path, cohort=cohort, env_file=env_file.resolve(),
                                    sample_ids=[sid], predictions=predictions, raw_dir=raw_dir)
        command[0], command[1] = str(python), str(execution_root / command[1])
        units.append({"condition": CANDIDATE_CONDITION, "reporting_condition": CANDIDATE_CONDITION,
                      "repeat": "r1", "sample_id": sid, "mother_id": truth[sid]["mother_id"],
                      "execution_root": str(execution_root), "run_dir": str(directory),
                      "predictions": str(predictions), "raw_dir": str(raw_dir), "command": command})
    plan = {
        "schema_version": SCHEMA, "code_head": git_head(), "execution_code_head": head,
        "execution_root": str(execution_root), "execution_versions": {"candidate": {"root": str(execution_root), "code_head": head}},
        "status": "engineering_development_pilot", "analysis_role": "engineering_pilot",
        "dataset_split": "development", "claim_eligible": False, "repeats": 1,
        "runtime": str(runtime_path), "truth": str(truth_path), "env_file": str(env_file.resolve()),
        "baseline_plan": str(baseline_plan), "baseline_execution_code_head": baseline.get("execution_code_head") or baseline["code_head"],
        "baseline_condition": BASELINE_CONDITION, "candidate_condition": CANDIDATE_CONDITION,
        "baseline_already_observed": True, "baseline_units": baseline_units,
        "sample_ids": sorted(truth), "independent_mothers": 10, "requested_records_per_condition": 30,
        "planned_units": 30, "automatic_retry": False, "model_requests_started": False,
        "output_root": str(output_root), "generation": {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 12288,
            "request_timeout_seconds": 600.0, "per_call_max_retries": 0, "prompt_mode": "obligation_router_v2", "outer_retries": 0},
        "rate_card": {"name": "openai", "usd_per_million_tokens": {model: RATE_CARDS["openai"][model] for model in (TERRA, SOL)}},
        "comparison_policy": "Later engineering candidate versus already observed development baseline; no baseline reruns and no held-out claim.",
        "units": units,
    }
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execution-root", type=Path, default=DEFAULT_EXECUTION_ROOT)
    parser.add_argument("--baseline-plan", type=Path, default=DEFAULT_BASELINE_PLAN)
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument("--env-file", type=Path, help="otherwise reuse the path recorded in the old plan, without reading credentials")
    args = parser.parse_args()
    try:
        plan = prepare(execution_root=args.execution_root, baseline_plan=args.baseline_plan, output_root=args.output_root, env_file=args.env_file)
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"router_scope_preparation=blocked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"plan": str(Path(plan["output_root"]) / "plan.json"), "planned": 30,
                      "baseline_reruns": 0, "models_called": 0, "status": plan["status"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
