#!/usr/bin/env python3
"""Prepare an exploratory original/reworded comparison without model calls.

Only the pivot resource description changes. Reference actions are inherited
from the parent packets with project human confirmation; rewritten prose has
an AI-assisted author fact review, not new human or independently blinded labels.
"""

from __future__ import annotations

import argparse
import copy
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import RATE_CARDS  # noqa: E402
from build_wording_control_pilot import _pivot, _read_jsonl, _surface_audit, _write_jsonl  # noqa: E402
from compile_prompt_matched_ablation import CONDITIONS, condition_command  # noqa: E402
from execute_prompt_matched_ablation_plan import git_head  # noqa: E402

SCHEMA = "chemtriage_wording_comparison_plan_v1"
VARIANTS = ("original", "reworded")
EXECUTION_HEAD = "dbb43e8233cbf639cc8b1168e3f5820e0f17d9bc"
DEFAULT_EXECUTION_ROOT = Path("/Users/nagato/.codex/worktrees/chemtriage-repaired-validation/ChemConsensus")
DEFAULT_REWRITES = PROJECT / "ideas/wording_control_fact_preserving_20261001.json"
DECISIONS = {"approve", "escalate", "reject"}
FROZEN_CONDITION_NAMES = {
    "Sol-Compact": "S-Sol", "Terra-Ledger-Only": "LedgerOnly-S-Terra-v2",
    "Sol-Ledger-Only": "LedgerOnly-S-Sol-v2", "Ledger-Router": "MEOR-S-Terra-S-Sol-v3",
}


def resolve_source(path: str | Path) -> Path:
    path = Path(path)
    return (path if path.is_absolute() else PROJECT / path).resolve()


def reporting_condition(condition: str, variant: str) -> str:
    return f"{condition}__{variant}"


def block_order(mother_position: int) -> list[tuple[str, str]]:
    # Paired mothers share the system rotation and reverse the version order.
    # Across 12 mothers each system has six original-first/reworded-first
    # blocks; each of the eight reporting conditions occupies each position
    # once or twice (12 cannot divide evenly into eight positions).
    offset = (mother_position // 2) % len(CONDITIONS)
    systems = CONDITIONS[offset:] + CONDITIONS[:offset]
    variants = VARIANTS if mother_position % 2 == 0 else VARIANTS[::-1]
    return [(condition, variant) for condition in systems for variant in variants]


def build_variants(runtime: dict, truth: dict, rewrites: dict) -> tuple[dict, dict, list[dict]]:
    if rewrites.get("schema_version") != "chemtriage_wording_control_rewrites_v1" or rewrites.get("claim_eligible") is not False:
        raise ValueError("expected the claim-ineligible fact-preserving rewrite packet")
    rewrite_rows = rewrites["records"]
    by_mother = {row["mother_id"]: row for row in rewrite_rows}
    if len(by_mother) != len(rewrite_rows):
        raise ValueError("duplicate rewrite mother")
    selected_truth = {sid: row for sid, row in truth.items() if row.get("mother_id") in by_mother}
    if len(by_mother) != 12 or len(selected_truth) != 36:
        raise ValueError("this exploratory pilot requires 12 mothers and 36 parent records")
    classes: dict[str, list[str]] = defaultdict(list)
    original, reworded, changes = {}, {}, []
    for sid, reference in sorted(selected_truth.items()):
        mother = reference["mother_id"]
        decision = reference["expected"]["terminal_decision"]
        classes[mother].append(decision)
        source = runtime[sid]
        if source.get("mother_id") != mother:
            raise ValueError(f"runtime/truth mother differs: {sid}")
        rewrite = by_mother[mother]
        before = _pivot(source["input"]["context"]["resources"], rewrite["pivot_resource_id"])["description"]
        after = rewrite[decision]
        if not isinstance(after, str) or not after.strip() or after == before:
            raise ValueError(f"missing or unchanged pivot description: {sid}")
        original[sid] = copy.deepcopy(source)
        reworded[sid] = copy.deepcopy(source)
        _pivot(reworded[sid]["input"]["context"]["resources"], rewrite["pivot_resource_id"])["description"] = after
        restored = copy.deepcopy(reworded[sid])
        _pivot(restored["input"]["context"]["resources"], rewrite["pivot_resource_id"])["description"] = before
        if restored != source:
            raise ValueError(f"a field other than pivot.description changed: {sid}")
        changes.append({"sample_id": sid, "mother_id": mother, "pivot_resource_id": rewrite["pivot_resource_id"],
                        "changed_field": "input.context.resources[pivot].description", "before": before, "after": after})
    if any(len(values) != 3 or set(values) != DECISIONS for values in classes.values()):
        raise ValueError("each parent mother must have one record for each reference action")
    return {"original": original, "reworded": reworded}, selected_truth, changes


def prepare(
    *, execution_root: Path, rewrites_path: Path, env_file: Path, output_root: Path,
    runtime_path: Path | None = None, truth_path: Path | None = None, python: Path | None = None,
) -> dict[str, Any]:
    execution_root, rewrites_path, env_file, output_root = (
        path.resolve() for path in (execution_root, rewrites_path, env_file, output_root)
    )
    if output_root == execution_root or execution_root in output_root.parents:
        raise ValueError("output must be outside the clean execution checkout")
    if output_root.exists() and any(output_root.iterdir()):
        raise ValueError("choose a new output root to preserve all previous attempts")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=execution_root, text=True).strip()
    if head != EXECUTION_HEAD:
        raise ValueError("execution root must be the dbb43e8 repaired checkout")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=execution_root, text=True).strip():
        raise ValueError("execution checkout must remain clean")
    interpreter = python.absolute() if python else execution_root / ".venv/bin/python"
    if not interpreter.is_file():
        raise ValueError(f"execution Python is absent: {interpreter}")
    rewrites = json.loads(rewrites_path.read_text(encoding="utf-8"))
    runtime_path = resolve_source(runtime_path or rewrites["source_runtime"])
    truth_path = resolve_source(truth_path or rewrites["source_truth"])
    datasets, truth, changes = build_variants(_read_jsonl(runtime_path), _read_jsonl(truth_path), rewrites)
    selection_path = resolve_source(rewrites["selection"])
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    if {row["mother_id"] for row in selection["mothers"]} != {row["mother_id"] for row in truth.values()}:
        raise ValueError("rewrite mothers differ from the recorded parent selection")
    review = {
        "reference_action_review": {"basis": "inherited project human confirmation of original parent reference actions",
                                    "source_truth": str(truth_path), "new_reference_actions_created": False},
        "rewrite_review": {"nature": "AI-assisted author fact review", "recorded_on": rewrites["recorded_on"],
                           "new_human_review": False, "independent_blinded_label_review": False,
                           "reference_review_statement": rewrites["reference_review"],
                           "authoring_rule": rewrites["authoring_rule"],
                           "corrections_to_previous_draft": rewrites["corrections_to_previous_draft"]},
    }
    # Diagnostics are recorded once for this fixed rewrite file. No threshold
    # gates execution and no classifier feedback alters any description.
    diagnostics = {
        "schema_version": "chemtriage_wording_surface_diagnostics_v1",
        "status": "exploratory_pilot", "claim_eligible": False, **review,
        "original": _surface_audit(datasets["original"], truth),
        "reworded": _surface_audit(datasets["reworded"], truth),
        "interpretation": "Surface-text diagnostics describe this fixed author-reviewed intervention; they do not establish chemical equivalence, new human labels, or independent generalization. Scores are not used to rewrite toward chance.",
    }
    variant_paths = {variant: {"runtime": str(output_root / "datasets" / variant / "runtime.jsonl"),
                               "truth": str(output_root / "datasets" / variant / "truth.jsonl")} for variant in VARIANTS}
    by_mother: dict[str, list[str]] = defaultdict(list)
    for sid, row in truth.items():
        by_mother[row["mother_id"]].append(sid)
    positions: Counter = Counter()
    units = []
    for mother_position, mother in enumerate(sorted(by_mother)):
        order = block_order(mother_position)
        for position, (condition, variant) in enumerate(order, start=1):
            positions[(reporting_condition(condition, variant), position)] += 1
        for sid in sorted(by_mother[mother]):
            for position, (condition, variant) in enumerate(order, start=1):
                name = reporting_condition(condition, variant)
                directory = output_root / "units" / sid / name
                predictions, raw_dir = directory / "predictions.jsonl", directory / "raw"
                command = condition_command(
                    condition, runtime=Path(variant_paths[variant]["runtime"]),
                    cohort="fact_preserving_wording_pilot_20261001", env_file=env_file,
                    sample_ids=[sid], predictions=predictions, raw_dir=raw_dir,
                )
                command[0], command[1] = str(interpreter), str(execution_root / command[1])
                units.append({"condition": condition, "variant": variant, "reporting_condition": name,
                              "repeat": "r1", "mother_id": mother, "sample_id": sid, "block_position": position,
                              "execution_root": str(execution_root), "run_dir": str(directory),
                              "predictions": str(predictions), "raw_dir": str(raw_dir), "command": command})
    plan = {
        "schema_version": SCHEMA, "status": "exploratory_pilot", "claim_eligible": False,
        "analysis_role": "author_assisted_lexical_intervention_pilot", "recorded_on": rewrites["recorded_on"], **review,
        "code_head": git_head(), "execution_code_head": head, "execution_root": str(execution_root),
        "execution_versions": {"shared": {"root": str(execution_root), "code_head": head}},
        "rewrites": str(rewrites_path), "source_selection": str(selection_path),
        "selection_seed": selection["selection_seed"], "selection_uses_system_results": selection["selection_uses_system_results"],
        "source_runtime": str(runtime_path), "source_truth": str(truth_path), "variants": variant_paths,
        "output_root": str(output_root), "env_file": str(env_file), "conditions": list(CONDITIONS),
        "recorded_condition_names": FROZEN_CONDITION_NAMES,
        "sample_ids": sorted(truth), "independent_mothers": len(by_mother), "records_per_variant": len(truth),
        "repeats": 1, "planned_units": len(units), "automatic_retry": False, "model_requests_started": False,
        "rate_card": {"name": "openai", "usd_per_million_tokens": RATE_CARDS["openai"]},
        "generation": {"temperature": 0.0, "top_p": 1.0, "max_output_tokens": 12288,
                       "request_timeout_seconds": 600, "per_call_max_retries": 0, "outer_retries": 0},
        "position_counts_by_mother": {reporting_condition(condition, variant): {
            str(position): positions[(reporting_condition(condition, variant), position)] for position in range(1, 9)
        } for condition in CONDITIONS for variant in VARIANTS},
        "surface_diagnostics": str(output_root / "surface_diagnostics.json"),
        "description_changes": str(output_root / "description_changes.json"),
        "execution_policy": "Use the existing bounded execute_plan pool, including jobs=8. Submit each system/sample/version once; retain every failed or unsubmitted attempt and do not rerun failures.",
        "units": units,
    }
    output_root.mkdir(parents=True, exist_ok=True)
    for variant in VARIANTS:
        _write_jsonl(Path(variant_paths[variant]["runtime"]), [datasets[variant][sid] for sid in sorted(truth)])
        _write_jsonl(Path(variant_paths[variant]["truth"]), [truth[sid] for sid in sorted(truth)])
    for filename, payload in (("plan.json", plan), ("surface_diagnostics.json", diagnostics),
                              ("description_changes.json", {"status": "exploratory_pilot", "claim_eligible": False,
                                                             **review, "changes": changes})):
        (output_root / filename).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execution-root", type=Path, default=DEFAULT_EXECUTION_ROOT)
    parser.add_argument("--rewrites", type=Path, default=DEFAULT_REWRITES)
    parser.add_argument("--runtime", type=Path)
    parser.add_argument("--truth", type=Path)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--python", type=Path)
    args = parser.parse_args()
    try:
        plan = prepare(execution_root=args.execution_root, rewrites_path=args.rewrites,
                       runtime_path=args.runtime, truth_path=args.truth, env_file=args.env_file,
                       output_root=args.output_root, python=args.python)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"wording_comparison_preparation=blocked: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"plan": str(Path(plan["output_root"]) / "plan.json"), "status": plan["status"],
                      "planned_units": len(plan["units"]), "models_called": 0,
                      "surface_diagnostics": plan["surface_diagnostics"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
