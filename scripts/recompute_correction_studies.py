#!/usr/bin/env python3
"""Recompute the released controls offline, from the archive in any checkout."""

import argparse
import csv
import json
import math
import subprocess
import tempfile
from pathlib import Path

from evaluate_prompt_matched_ablation import evaluate_ablation
from evaluate_committee_repair_study import evaluate_study
from evaluate_router_scope_pilot import evaluate as evaluate_scope
from evaluate_source_quantity_sensitivity import evaluate as evaluate_quantity
from evaluate_wording_comparison import evaluate as evaluate_wording
from run_obligation_gap_resolver import merge_prediction

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "results/supplementary_studies"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def relocate(value, extracted):
    """Change only derived plan paths; never edit the retained raw records."""
    if isinstance(value, dict):
        return {key: relocate(item, extracted) for key, item in value.items()}
    if isinstance(value, list):
        return [relocate(item, extracted) for item in value]
    if isinstance(value, str) and value.startswith("/"):
        for prefix in ("results/correction_experiments_20261001/",
                       "results/prompt_matched_ablation/current_account_20261001/"):
            marker = "/" + prefix
            if marker in value:
                return str(extracted / prefix / value.split(marker, 1)[1])
        for prefix in ("data/", "ideas/"):
            marker = "/" + prefix
            if marker in value:
                from study_paths import resolve_study_path

                return str(resolve_study_path(prefix + value.split(marker, 1)[1], ROOT))
    return value


def archived_paths(value, extracted):
    """Keep saved raw/log locations relative to the archive, not a deleted temp."""
    if isinstance(value, dict):
        return {key: archived_paths(item, extracted) for key, item in value.items()}
    if isinstance(value, list):
        return [archived_paths(item, extracted) for item in value]
    prefix = str(extracted) + "/"
    if isinstance(value, str) and value.startswith(prefix):
        return value[len(prefix):]
    return value


def compare(actual, expected, location="report"):
    """Compare measured values and statuses, including the reported intervals."""
    if isinstance(expected, dict):
        if set(actual) != set(expected):
            raise ValueError(f"{location}: report fields differ")
        for key in expected:
            compare(actual[key], expected[key], f"{location}.{key}")
    elif isinstance(expected, list):
        if len(actual) != len(expected):
            raise ValueError(f"{location}: list lengths differ")
        for i, (left, right) in enumerate(zip(actual, expected)):
            compare(left, right, f"{location}[{i}]")
    elif isinstance(expected, (int, float)) and not isinstance(expected, bool):
        if not math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-10):
            raise ValueError(f"{location}: {actual!r} differs from {expected!r}")
    elif actual != expected:
        raise ValueError(f"{location}: {actual!r} differs from {expected!r}")


def run(archive, output):
    # Output is a new derived calculation, not a replacement for the release.
    output.mkdir(parents=True, exist_ok=False)
    evidence = {}
    with tempfile.TemporaryDirectory(prefix="chemtriage-offline-recompute-") as directory:
        extracted = Path(directory)
        subprocess.run(["tar", "-xzf", str(archive), "-C", str(extracted)], check=True)
        controls = extracted / "results/correction_experiments_20261001"
        prompt_root = extracted / "results/prompt_matched_ablation/current_account_20261001"
        plan = relocate(read_json(prompt_root / "plan.json"), extracted)
        original = read_json(RELEASE / "prompt_matched/evaluation.json")
        settings = original["analysis_parameters"]
        report = evaluate_ablation(plan, read_jsonl(Path(plan["truth_jsonl"])),
                                  draws=settings["bootstrap_draws"], seed=settings["bootstrap_seed"])
        for key in ("conditions", "paired_contrasts", "paired_resource_contrasts", "router_claim_checks"):
            compare(report[key], original[key], "prompt_matched." + key)
        evidence["prompt_matched"] = report

        plan = relocate(read_json(controls / "committee_pair/plan.json"), extracted)
        execution = relocate(read_json(controls / "committee_pair/execution_summary.json"), extracted)
        original = read_json(RELEASE / "committee_pair/summary.json")
        settings = original["paired_comparison"]
        report = evaluate_study(plan, read_jsonl(Path(plan["truth"])), execution=execution,
                                draws=settings["bootstrap_draws"], seed=settings["bootstrap_seed"])
        for key in ("conditions", "paired_comparison"):
            compare(report[key], original[key], "committee_pair." + key)
        evidence["committee_pair"] = report

        plan = relocate(read_json(controls / "wording_pair/plan.json"), extracted)
        execution = relocate(read_json(controls / "wording_pair/execution_summary.json"), extracted)
        original = read_json(RELEASE / "wording_pair/summary.json")
        settings = original["analysis_parameters"]
        report = evaluate_wording(plan, execution=execution, draws=settings["draws"], seed=settings["seed"])
        for key in ("conditions", "paired_comparisons", "pairs"):
            compare(report[key], original[key], "wording_pair." + key)
        evidence["wording_pair"] = report

        plan = relocate(read_json(controls / "router_scope/plan.json"), extracted)
        execution = relocate(read_json(controls / "router_scope/execution_summary.json"), extracted)
        original = read_json(RELEASE / "router_scope/summary.json")
        settings = original["analysis_parameters"]
        report = evaluate_scope(plan, execution=execution, draws=settings["draws"], seed=settings["seed"])
        for key in ("conditions", "mother_level_bootstrap", "mother_level_resource_bootstrap", "pairs"):
            compare(report[key], original[key], "router_scope." + key)
        evidence["router_scope"] = report

        fixed = controls / "scope_fixed_trace"
        prediction = read_jsonl(fixed / "retained_verifier.jsonl")[0]
        raw = read_json(fixed / "raw/PB1-GOAL-263.json")
        resolved = merge_prediction(prediction, raw["resolutions"])
        expected = read_jsonl(RELEASE / "scope_fixed_trace/predictions.jsonl")[0]
        for key in ("terminal_decision", "requirement_assessments", "decision_basis"):
            compare(resolved[key], expected[key], "scope_fixed_trace." + key)
        usage = raw["run_metrics"]
        evidence["scope_fixed_trace"] = {
            "terminal_decision": resolved["terminal_decision"], "resolutions": raw["resolutions"],
            "recorded_calls": usage["api_calls"],
            "frozen_rate_cost_usd": (usage["prompt_tokens"] * 5 + usage["completion_tokens"] * 30) / 1e6,
        }

        with (ROOT / "results/primary/runs.csv").open() as handle:
            report = evaluate_quantity(list(csv.DictReader(handle)), evidence["wording_pair"])
        compare(report, read_json(RELEASE / "source_quantity_sensitivity/summary.json"), "source_quantity")
        evidence["source_quantity_sensitivity"] = report
        for name, report in evidence.items():
            (output / f"{name}.json").write_text(json.dumps(archived_paths(report, extracted), indent=2) + "\n")

    result = {"status": "all_released_measurements_recomputed", "model_requests": 0,
              "source_records_modified": False, "studies": list(evidence),
              "archive": str(archive), "raw_and_log_path_base": "archive contents",
              "compared": "condition counts, errors, recorded costs, source-clustered intervals and paired action changes"}
    (output / "recomputation.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=ROOT / "results/raw/correction_experiments.tar.gz")
    parser.add_argument("--output-root", type=Path, required=True, help="a new directory for derived reports")
    args = parser.parse_args()
    try:
        result = run(args.archive.resolve(), args.output_root.resolve())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"offline_recomputation_failed: {exc}\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
