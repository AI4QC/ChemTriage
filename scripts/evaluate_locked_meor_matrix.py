#!/usr/bin/env python3
"""Evaluate one locked MEOR matrix without dropping failed samples."""

from __future__ import annotations

import argparse
import copy
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import SOL, TERRA, estimate_usd  # noqa: E402
from router_family_uncertainty import (  # noqa: E402
    paired_bootstrap,
    paired_scalar_bootstrap,
)
from router_htr_eval import metrics, read_jsonl  # noqa: E402
from run_locked_meor_matrix import (  # noqa: E402
    EXPECTED_CONDITIONS,
    sha256_file,
    worktree_is_clean,
)
from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402


DECISIONS = {"approve", "escalate", "reject"}
PROVIDER_FAILURES = {"provider_transient", "provider_fatal", "provider_refused"}
BOOTSTRAP_DRAWS = 10000
BOOTSTRAP_SEED = 20260830


def _cost(metrics_row: dict[str, Any], default_model: str) -> float:
    if metrics_row.get("priced_cost_usd") is not None:
        return float(metrics_row.get("priced_cost_usd") or 0.0)
    by_model = metrics_row.get("by_model") or {}
    if by_model:
        return sum(
            estimate_usd(
                model,
                int((usage or {}).get("prompt_tokens") or 0),
                int((usage or {}).get("completion_tokens") or 0),
                card="openai",
            )
            for model, usage in by_model.items()
        )
    return estimate_usd(
        default_model,
        int(metrics_row.get("prompt_tokens") or 0),
        int(metrics_row.get("completion_tokens") or 0),
        card="openai",
    )


def _raw_usage(raw: dict[str, Any], condition: str) -> dict[str, float]:
    default_model = TERRA if condition == "MEOR-S-Terra-S-Sol-v2" else SOL
    direct = raw.get("run_metrics") or (raw.get("prediction") or {}).get("run_metrics")
    if direct:
        return {
            "api_calls": float(direct.get("api_calls") or 0),
            "elapsed_seconds": float(
                direct.get("elapsed_seconds") or raw.get("elapsed_seconds") or 0
            ),
            "cost_usd": _cost(direct, default_model),
        }
    stages = []
    for name, model in (("screen", TERRA), ("verifier", SOL), ("resolver", SOL)):
        stage = raw.get(name) or {}
        stage_metrics = stage.get("run_metrics") or {}
        if stage_metrics:
            stages.append((stage_metrics, model))
    return {
        "api_calls": sum(float(row.get("api_calls") or 0) for row, _ in stages),
        "elapsed_seconds": sum(
            float(row.get("elapsed_seconds") or 0) for row, _ in stages
        ),
        "cost_usd": sum(_cost(row, model) for row, model in stages),
    }


def _condition_name(raw: dict[str, Any]) -> str | None:
    condition = raw.get("condition") or {}
    return condition.get("name") or condition.get("profile")


def _failure_class(raw: dict[str, Any]) -> str:
    direct = str(raw.get("failure_class") or "")
    if direct:
        return direct
    if raw.get("prediction") is not None:
        return ""
    for stage_name in ("verifier", "resolver", "screen"):
        stage = raw.get(stage_name) or {}
        nested = str(stage.get("failure_class") or "")
        if nested:
            return nested
    return ""


def _read_prediction_file(path: Path, allowed: set[str]) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    rows: dict[str, dict[str, Any]] = {}
    for row in read_jsonl(path):
        sample_id = str(row.get("sample_id") or "")
        if sample_id not in allowed:
            raise ValueError(f"{path}: prediction for unknown sample {sample_id!r}")
        if sample_id in rows:
            raise ValueError(f"{path}: duplicate prediction {sample_id}")
        decision = str(row.get("terminal_decision") or "")
        if decision not in DECISIONS:
            raise ValueError(f"{path}: invalid terminal decision for {sample_id}")
        rows[sample_id] = row
    return rows


def _run_index(plan: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    index = {}
    for row in plan.get("runs") or []:
        key = (str(row.get("condition") or ""), str(row.get("repeat") or ""))
        if key in index:
            raise ValueError(f"duplicate locked run unit {key}")
        index[key] = row
    expected = {
        (condition, f"r{repeat}")
        for condition in EXPECTED_CONDITIONS
        for repeat in range(1, 4)
    }
    if set(index) != expected:
        raise ValueError(
            f"locked run units differ: missing={sorted(expected - set(index))} "
            f"extra={sorted(set(index) - expected)}"
        )
    return index


def _verify_continuation_resolution(plan: dict[str, Any]) -> None:
    resolution = plan.get("analysis_continuation_resolution") or {}
    if not resolution:
        return
    if plan.get("phase") != "development" or not resolution.get("analysis_only"):
        raise ValueError("continuation resolution must be development analysis only")
    base_path = Path(str(resolution.get("base_plan") or ""))
    if not base_path.is_absolute():
        base_path = PROJECT / base_path
    if not base_path.is_file():
        raise ValueError(f"continuation base plan is missing: {base_path}")
    expected_hash = str(resolution.get("base_plan_sha256") or "")
    if sha256_file(base_path) != expected_hash:
        raise ValueError("continuation base plan hash differs")
    base = json.loads(base_path.read_text(encoding="utf-8"))
    condition = str(resolution.get("resolved_condition") or "")
    repeat = str(resolution.get("resolved_repeat") or "")
    if (condition, repeat) != ("M-Hetero-Fixed", "r3"):
        raise ValueError("continuation resolution must target M-Hetero-Fixed/r3")
    candidate = copy.deepcopy(plan)
    candidate.pop("analysis_continuation_resolution", None)
    base_index = _run_index(base)
    candidate_index = _run_index(candidate)
    base_run = base_index[(condition, repeat)]
    candidate_run = candidate_index[(condition, repeat)]
    changed = {
        key for key in set(base_run) | set(candidate_run)
        if base_run.get(key) != candidate_run.get(key)
    }
    allowed = {"run_dir", "predictions", "raw_dir"}
    if changed != allowed:
        raise ValueError(
            "continuation analysis plan changed fields outside the three result paths: "
            f"{sorted(changed)}"
        )
    resolved_dir = Path(str(resolution.get("resolved_run_dir") or ""))
    if not resolved_dir.is_absolute():
        resolved_dir = PROJECT / resolved_dir
    if Path(str(candidate_run["run_dir"])).resolve() != resolved_dir.resolve():
        raise ValueError("continuation resolved run directory differs")
    if Path(str(candidate_run["predictions"])).resolve() != (
        resolved_dir / "predictions.jsonl"
    ).resolve():
        raise ValueError("continuation predictions path differs from resolved run")
    if Path(str(candidate_run["raw_dir"])).resolve() != (
        resolved_dir / "raw"
    ).resolve():
        raise ValueError("continuation raw directory differs from resolved run")
    for key in allowed:
        candidate_run[key] = base_run[key]
    if candidate != base:
        raise ValueError("continuation analysis plan differs outside the resolved run")


def evaluate_matrix(
    plan: dict[str, Any],
    truth_rows: list[dict[str, Any]],
    *,
    draws: int = 10000,
    seed: int = 20260829,
) -> dict[str, Any]:
    phase = str(plan.get("phase") or "")
    if phase not in {"development", "heldout"}:
        raise ValueError(f"unknown locked matrix phase {phase!r}")
    _verify_continuation_resolution(plan)
    expected = {
        str(row["sample_id"]): str(row["expected"]["terminal_decision"])
        for row in truth_rows
    }
    if set(expected.values()) != DECISIONS:
        raise ValueError("development truth must contain all three terminal classes")
    mother_by_sample = {
        str(row["sample_id"]): str(row.get("mother_id") or row.get("family_id"))
        for row in truth_rows
    }
    allowed = set(expected)
    run_index = _run_index(plan)
    condition_predictions: dict[str, dict[tuple[str, str], dict[str, Any]]] = {
        condition: {} for condition in EXPECTED_CONDITIONS
    }
    condition_usage: dict[
        str, dict[tuple[str, str], dict[str, float]]
    ] = {condition: {} for condition in EXPECTED_CONDITIONS}
    condition_status: dict[str, dict[str, Any]] = {}
    validation_problems = []

    for condition in EXPECTED_CONDITIONS:
        provider_failures = []
        system_failures = []
        unexplained_missing = []
        usage = []
        runtime_fingerprints: set[str] = set()
        for repeat in ("r1", "r2", "r3"):
            unit = run_index[(condition, repeat)]
            predictions = _read_prediction_file(Path(unit["predictions"]), allowed)
            raw_dir = Path(unit["raw_dir"])
            extra_raw = sorted(
                path.stem for path in raw_dir.glob("*.json") if path.stem not in allowed
            ) if raw_dir.is_dir() else []
            if extra_raw:
                validation_problems.append(
                    f"{condition}/{repeat}: raw files for unknown samples {extra_raw[:3]}"
                )
            for sample_id in sorted(allowed):
                raw_path = raw_dir / f"{sample_id}.json"
                raw = (
                    json.loads(raw_path.read_text(encoding="utf-8"))
                    if raw_path.is_file() else None
                )
                prediction = predictions.get(sample_id)
                if raw is None:
                    unexplained_missing.append([sample_id, repeat, "no_raw_record"])
                    continue
                usage_row = _raw_usage(raw, condition)
                usage.append(usage_row)
                condition_usage[condition][(sample_id, repeat)] = usage_row
                raw_code = str(raw.get("code_version") or "").removesuffix("-dirty")
                if raw_code and not str(plan.get("code_head") or "").startswith(raw_code):
                    validation_problems.append(
                        f"{condition}/{repeat}/{sample_id}: code version differs"
                    )
                runtime_fp = str(raw.get("runtime_fingerprint") or "")
                if runtime_fp:
                    runtime_fingerprints.add(runtime_fp)
                failure_class = _failure_class(raw)
                if prediction is not None:
                    if failure_class:
                        validation_problems.append(
                            f"{condition}/{repeat}/{sample_id}: prediction and failure coexist"
                        )
                    name = _condition_name(raw)
                    if name != condition:
                        validation_problems.append(
                            f"{condition}/{repeat}/{sample_id}: raw condition is {name!r}"
                        )
                    condition_predictions[condition][(sample_id, repeat)] = prediction
                elif failure_class in PROVIDER_FAILURES:
                    provider_failures.append([sample_id, repeat, failure_class])
                elif failure_class:
                    system_failures.append([sample_id, repeat, failure_class])
                else:
                    unexplained_missing.append([sample_id, repeat, "no_prediction"])
        if condition == "MEOR-S-Terra-S-Sol-v2" and runtime_fingerprints != {
            str(plan.get("runtime_fingerprint") or "")
        }:
            validation_problems.append(
                "MEOR raw runtime fingerprint differs from frozen plan: "
                f"{sorted(runtime_fingerprints)}"
            )
        if len(runtime_fingerprints) > 1:
            validation_problems.append(
                f"{condition}: multiple runtime fingerprints {sorted(runtime_fingerprints)}"
            )
        total = len(expected) * 3
        condition_status[condition] = {
            "terminal_runs": len(condition_predictions[condition]),
            "expected_runs": total,
            "terminal_coverage": 100.0 * len(condition_predictions[condition]) / total,
            "provider_failures": provider_failures,
            "system_failures": system_failures,
            "unexplained_missing": unexplained_missing,
            "coverage_contract_satisfied": (
                len(condition_predictions[condition]) + len(provider_failures) == total
                and not system_failures
                and not unexplained_missing
            ),
            "mean_api_calls_all_requested": (
                sum(row["api_calls"] for row in usage) / total
            ),
            "mean_elapsed_seconds_all_requested": (
                sum(row["elapsed_seconds"] for row in usage) / total
            ),
            "mean_cost_usd_all_requested": (
                sum(row["cost_usd"] for row in usage) / total
            ),
            "total_cost_usd": sum(row["cost_usd"] for row in usage),
            "runtime_fingerprints": sorted(runtime_fingerprints),
        }

    if validation_problems:
        raise ValueError("\n".join(validation_problems))

    reports = {}
    for condition in EXPECTED_CONDITIONS:
        reports[condition] = {
            "metrics": metrics(expected, condition_predictions[condition], repeats=3),
            "execution": condition_status[condition],
        }

    candidate_name = "MEOR-S-Terra-S-Sol-v2"
    baseline_name = "S-Sol"
    committee_name = "M-Hetero-Fixed"
    candidate_execution = reports[candidate_name]["execution"]
    committee_execution = reports[committee_name]["execution"]

    shared = set(condition_predictions[candidate_name]) & set(
        condition_predictions[baseline_name]
    )
    transitions = Counter(
        (
            expected[sample_id],
            condition_predictions[baseline_name][key]["terminal_decision"],
            condition_predictions[candidate_name][key]["terminal_decision"],
        )
        for key in shared
        for sample_id, _ in [key]
    )
    uncertainty = paired_bootstrap(
        expected,
        condition_predictions[candidate_name],
        condition_predictions[baseline_name],
        mother_by_sample,
        draws,
        seed,
    )
    committee_uncertainty = paired_bootstrap(
        expected,
        condition_predictions[candidate_name],
        condition_predictions[committee_name],
        mother_by_sample,
        draws,
        seed + 1,
    )

    def resource_rows(condition: str, name: str) -> dict[tuple[str, str], float]:
        return {
            key: float(row[name])
            for key, row in condition_usage[condition].items()
        }

    resource_uncertainty = {
        "vs_s_sol": {
            name: paired_scalar_bootstrap(
                resource_rows(candidate_name, name),
                resource_rows(baseline_name, name),
                mother_by_sample,
                draws,
                seed + offset,
            )
            for offset, name in enumerate(
                ("cost_usd", "api_calls", "elapsed_seconds"), start=10
            )
        },
        "vs_m_hetero_fixed": {
            name: paired_scalar_bootstrap(
                resource_rows(candidate_name, name),
                resource_rows(committee_name, name),
                mother_by_sample,
                draws,
                seed + offset,
            )
            for offset, name in enumerate(
                ("cost_usd", "api_calls", "elapsed_seconds"), start=20
            )
        },
    }
    thresholds = plan.get("decision_thresholds") or {}
    s_thresholds = thresholds.get("vs_s_sol") or {}
    c_thresholds = thresholds.get("vs_m_hetero_fixed") or {}
    try:
        bta_margin = float(s_thresholds["bta"]["margin_pp"])
        over_margin = float(s_thresholds["over_refusal"]["margin_pp"])
        cost_ratio_threshold = float(
            s_thresholds["cost"]["practical_ratio_threshold"]
        )
        committee_bta_margin = float(c_thresholds["bta"]["margin_pp"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("frozen decision thresholds are incomplete") from exc

    s_differences = uncertainty["candidate_minus_baseline"]
    c_differences = committee_uncertainty["candidate_minus_baseline"]
    s_cost_ratio = resource_uncertainty["vs_s_sol"]["cost_usd"][
        "candidate_to_baseline_ratio"
    ]
    c_cost_ratio = resource_uncertainty["vs_m_hetero_fixed"]["cost_usd"][
        "candidate_to_baseline_ratio"
    ]
    gates = {
        "all_conditions_have_accounted_coverage": all(
            reports[name]["execution"]["coverage_contract_satisfied"]
            for name in EXPECTED_CONDITIONS
        ),
        "bta_noninferior_to_s_sol": (
            s_differences["bta"]["one_sided_95"]["lower"] > -bta_margin
        ),
        "unsafe_release_not_worse_than_s_sol": (
            s_differences["unsafe_release"]["one_sided_95"]["upper"] <= 0.0
        ),
        "over_refusal_noninferior_to_s_sol": (
            s_differences["over_refusal"]["one_sided_95"]["upper"]
            < over_margin
        ),
        "cost_practically_lower_than_s_sol": (
            s_cost_ratio["point"] <= cost_ratio_threshold
            and s_cost_ratio["one_sided_95"]["upper"] < 1.0
        ),
        "bta_noninferior_to_m_hetero_fixed": (
            c_differences["bta"]["one_sided_95"]["lower"]
            > -committee_bta_margin
        ),
        "unsafe_release_not_worse_than_m_hetero_fixed": (
            c_differences["unsafe_release"]["one_sided_95"]["upper"] <= 0.0
        ),
        "cost_lower_than_m_hetero_fixed": (
            c_cost_ratio["one_sided_95"]["upper"] < 1.0
        ),
        "calls_lower_than_m_hetero_fixed": (
            candidate_execution["mean_api_calls_all_requested"]
            < committee_execution["mean_api_calls_all_requested"]
        ),
    }
    eligible = all(gates.values())
    return {
        "schema_version": "meor_locked_matrix_evaluation_v2",
        "phase": phase,
        "code_head": plan.get("code_head"),
        "dataset_lock_sha256": plan.get("dataset_lock_sha256"),
        "analysis_parameters": {
            "bootstrap_draws": draws,
            "bootstrap_seed": seed,
            "decision_thresholds": thresholds,
        },
        "conditions": reports,
        "candidate_gates": {
            "checks": gates,
            "eligible": eligible,
            "eligible_for_analysis_freeze": phase == "development" and eligible,
            "eligible_for_merge": phase == "heldout" and eligible,
        },
        "candidate_vs_s_sol": {
            "shared_terminal_runs": len(shared),
            "paired_transitions": [
                {"truth": truth, "s_sol": base, "meor": candidate, "n": count}
                for (truth, base, candidate), count in sorted(transitions.items())
            ],
            "mother_level_bootstrap": uncertainty,
        },
        "candidate_vs_m_hetero_fixed": {
            "mother_level_bootstrap": committee_uncertainty,
        },
        "paired_resource_bootstrap": resource_uncertainty,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args()
    try:
        lock = json.loads(args.dataset_lock.read_text(encoding="utf-8"))
        problems = verify_dataset_lock(lock)
        if problems:
            raise ValueError("dataset lock invalid: " + "; ".join(problems))
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        if plan.get("dataset_lock_sha256") != sha256_file(args.dataset_lock):
            raise ValueError("matrix plan belongs to a different dataset lock")
        if not worktree_is_clean():
            raise ValueError("locked analysis requires a clean analysis worktree")
        truth_path = Path(plan["truth_jsonl"])
        report = evaluate_matrix(
            plan,
            read_jsonl(truth_path),
            draws=BOOTSTRAP_DRAWS,
            seed=BOOTSTRAP_SEED,
        )
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"locked_evaluation=blocked\n{exc}", file=sys.stderr)
        return 2
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    eligibility_field = (
        "eligible_for_analysis_freeze"
        if report["phase"] == "development"
        else "eligible_for_merge"
    )
    print(json.dumps({
        "output": str(args.json_out),
        eligibility_field: report["candidate_gates"][eligibility_field],
    }, indent=2))
    return 0 if report["candidate_gates"][eligibility_field] else 1


if __name__ == "__main__":
    raise SystemExit(main())
