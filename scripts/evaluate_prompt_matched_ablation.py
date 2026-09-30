#!/usr/bin/env python3
"""Evaluate the mother-blocked prompt-matched ablation without pseudoreplication."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from compile_prompt_matched_ablation import CONDITIONS, REPEATS, sha256_file  # noqa: E402
from evaluate_locked_meor_matrix import _failure_class, _raw_usage  # noqa: E402
from router_family_uncertainty import paired_bootstrap, paired_scalar_bootstrap  # noqa: E402
from router_htr_eval import metrics, read_jsonl  # noqa: E402
from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402


DECISIONS = {"approve", "escalate", "reject"}
PROVIDER_FAILURES = {"provider_transient", "provider_fatal", "provider_refused"}
BOOTSTRAP_DRAWS = 10000
BOOTSTRAP_SEED = 20260928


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


def _unit_index(plan: dict[str, Any]) -> dict[tuple[str, str, str], dict[str, Any]]:
    index: dict[tuple[str, str, str], dict[str, Any]] = {}
    for unit in plan.get("units") or []:
        key = (
            str(unit.get("condition") or ""),
            str(unit.get("repeat") or ""),
            str(unit.get("mother_id") or ""),
        )
        if key in index:
            raise ValueError(f"duplicate execution unit {key}")
        index[key] = unit
    mothers = sorted({key[2] for key in index})
    repeats = int(plan.get("repeats") or REPEATS)
    expected = {
        (condition, f"r{repeat}", mother)
        for condition in CONDITIONS
        for repeat in range(1, repeats + 1)
        for mother in mothers
    }
    if set(index) != expected:
        raise ValueError(
            f"execution units differ: missing={sorted(expected - set(index))[:3]} "
            f"extra={sorted(set(index) - expected)[:3]}"
        )
    return index


def _prediction_rows(path: Path, allowed: set[str]) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    result = {}
    for row in read_jsonl(path):
        sample_id = str(row.get("sample_id") or "")
        if sample_id not in allowed:
            raise ValueError(f"{path}: unknown sample {sample_id!r}")
        if sample_id in result:
            raise ValueError(f"{path}: duplicate sample {sample_id}")
        if row.get("terminal_decision") not in DECISIONS:
            raise ValueError(f"{path}: invalid decision for {sample_id}")
        result[sample_id] = row
    return result


def _identity_problems(
    raw: dict[str, Any],
    prediction: dict[str, Any] | None,
    condition: str,
    code_head: str,
) -> list[str]:
    problems = []
    code_version = str(raw.get("code_version") or "").removesuffix("-dirty")
    if not code_version or not code_head.startswith(code_version):
        problems.append("code version differs or is missing")
    if condition == "Sol-Compact":
        name = str((raw.get("condition") or {}).get("profile") or "")
        if name != "S-Sol":
            problems.append(f"raw profile is {name!r}, expected S-Sol")
        metadata = (prediction or {}).get("run_metadata") or {}
        if metadata.get("temperature") != 0.0 or metadata.get("top_p") != 1.0:
            problems.append("compact baseline decoding differs")
        if metadata.get("max_output_tokens") != 12288:
            problems.append("compact baseline max_output_tokens differs")
        if (raw.get("run_metrics") or {}).get("max_retries_per_call") != 0:
            problems.append("compact baseline retry setting differs")
        return problems

    expected_name = {
        "Terra-Ledger-Only": "LedgerOnly-S-Terra-v2",
        "Sol-Ledger-Only": "LedgerOnly-S-Sol-v2",
        "Ledger-Router": "MEOR-S-Terra-S-Sol-v3",
    }[condition]
    actual_name = str((raw.get("condition") or {}).get("name") or "")
    if actual_name != expected_name:
        problems.append(f"raw condition is {actual_name!r}, expected {expected_name!r}")
    decoding = raw.get("decoding") or {}
    expected_decoding = {
        "temperature": 0.0,
        "top_p": 1.0,
        "max_output_tokens": 12288,
        "request_timeout_seconds": 600.0,
        "per_call_max_retries": 0,
    }
    for key, value in expected_decoding.items():
        if decoding.get(key) != value:
            problems.append(f"decoding {key}={decoding.get(key)!r}, expected {value!r}")
    prompt_mode = (
        raw.get("prompt_mode")
        if condition in {"Terra-Ledger-Only", "Sol-Ledger-Only"}
        else decoding.get("prompt_mode")
    )
    if prompt_mode != "obligation_router_v2":
        problems.append(f"prompt_mode={prompt_mode!r}, expected obligation_router_v2")
    return problems


def _usage_for_condition(raw: dict[str, Any], condition: str) -> dict[str, float]:
    alias = (
        "MEOR-S-Terra-S-Sol-v2"
        if condition in {"Terra-Ledger-Only", "Ledger-Router"}
        else "S-Sol"
    )
    return _raw_usage(raw, alias)


def _repeat_agreement(
    predictions: dict[tuple[str, str], dict[str, Any]],
    expected: dict[str, str],
    repeat_labels: tuple[str, ...],
) -> dict[str, Any]:
    by_sample: dict[str, dict[str, str]] = defaultdict(dict)
    for (sample_id, repeat), row in predictions.items():
        by_sample[sample_id][repeat] = str(row["terminal_decision"])
    complete = {
        sample_id: decisions
        for sample_id, decisions in by_sample.items()
        if set(decisions) == set(repeat_labels)
    }
    unanimous = {
        sample_id: len(set(decisions.values())) == 1
        for sample_id, decisions in complete.items()
    }
    majority_predictions = {}
    for sample_id, decisions in complete.items():
        decision = Counter(decisions.values()).most_common(1)[0][0]
        majority_predictions[(sample_id, "majority")] = {
            "terminal_decision": decision
        }
    report = {
        "technical_repeats": len(repeat_labels),
        "records_with_all_terminal_repeats": len(complete),
        "records_with_three_terminal_repeats": (
            len(complete) if len(repeat_labels) == 3 else None
        ),
        "records_expected": len(expected),
        "unanimous_records": sum(unanimous.values()),
        "unanimous_pct": (
            100.0 * sum(unanimous.values()) / len(complete) if complete else None
        ),
        "nonunanimous_sample_ids": sorted(
            sample_id for sample_id, same in unanimous.items() if not same
        ),
        "majority_decision_metrics": (
            metrics(expected, majority_predictions, repeats=1)
            if majority_predictions and len(repeat_labels) > 1
            else None
        ),
    }
    if len(repeat_labels) == 1:
        report["unanimous_pct"] = None
        report["nonunanimous_sample_ids"] = []
    return report


def evaluate_ablation(
    plan: dict[str, Any],
    truth_rows: list[dict[str, Any]],
    *,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    if plan.get("schema_version") != "chemtriage_prompt_matched_ablation_plan_v1":
        raise ValueError("unexpected prompt-matched plan schema")
    expected = {
        str(row["sample_id"]): str(row["expected"]["terminal_decision"])
        for row in truth_rows
    }
    mother_by_sample = {
        str(row["sample_id"]): str(row.get("mother_id") or row.get("family_id") or "")
        for row in truth_rows
    }
    if set(expected.values()) != DECISIONS or not all(mother_by_sample.values()):
        raise ValueError("truth must contain all three classes and a mother for every sample")
    allowed = set(expected)
    unit_index = _unit_index(plan)
    repeats = int(plan.get("repeats") or REPEATS)
    repeat_labels = tuple(f"r{repeat}" for repeat in range(1, repeats + 1))
    conditions = {condition: {} for condition in CONDITIONS}
    usage = {condition: {} for condition in CONDITIONS}
    status = {}
    validation_problems = []

    for condition in CONDITIONS:
        provider_failures = []
        system_failures = []
        unexplained_missing = []
        for repeat in repeat_labels:
            for mother_id in sorted(set(mother_by_sample.values())):
                unit = unit_index[(condition, repeat, mother_id)]
                sample_ids = set(unit["sample_ids"])
                expected_ids = {
                    sample_id for sample_id, mother in mother_by_sample.items()
                    if mother == mother_id
                }
                if sample_ids != expected_ids:
                    validation_problems.append(
                        f"{condition}/{repeat}/{mother_id}: unit sample set differs"
                    )
                    continue
                prediction_rows = _prediction_rows(Path(unit["predictions"]), allowed)
                extra = sorted(set(prediction_rows) - sample_ids)
                if extra:
                    validation_problems.append(
                        f"{condition}/{repeat}/{mother_id}: predictions outside unit {extra}"
                    )
                raw_dir = Path(unit["raw_dir"])
                for sample_id in sorted(sample_ids):
                    raw_path = raw_dir / f"{sample_id}.json"
                    prediction = prediction_rows.get(sample_id)
                    if not raw_path.is_file():
                        unexplained_missing.append([sample_id, repeat, "no_raw_record"])
                        continue
                    raw = json.loads(raw_path.read_text(encoding="utf-8"))
                    for problem in _identity_problems(
                        raw, prediction, condition, str(plan["code_head"])
                    ):
                        validation_problems.append(
                            f"{condition}/{repeat}/{sample_id}: {problem}"
                        )
                    usage[condition][(sample_id, repeat)] = _usage_for_condition(
                        raw, condition
                    )
                    failure_class = _failure_class(raw)
                    if prediction is not None:
                        if failure_class:
                            validation_problems.append(
                                f"{condition}/{repeat}/{sample_id}: prediction and failure coexist"
                            )
                        conditions[condition][(sample_id, repeat)] = prediction
                    elif failure_class in PROVIDER_FAILURES:
                        provider_failures.append([sample_id, repeat, failure_class])
                    elif failure_class:
                        system_failures.append([sample_id, repeat, failure_class])
                    else:
                        unexplained_missing.append([sample_id, repeat, "no_prediction"])
        total = len(expected) * repeats
        measured_usage = list(usage[condition].values())
        status[condition] = {
            "terminal_runs": len(conditions[condition]),
            "expected_runs": total,
            "terminal_coverage": 100.0 * len(conditions[condition]) / total,
            "provider_failures": provider_failures,
            "system_failures": system_failures,
            "unexplained_missing": unexplained_missing,
            "all_attempts_accounted": (
                len(usage[condition]) == total and not unexplained_missing
            ),
            "mean_api_calls_all_requested": (
                sum(row["api_calls"] for row in measured_usage) / total
            ),
            "mean_cost_usd_all_requested": (
                sum(row["cost_usd"] for row in measured_usage) / total
            ),
            "mean_elapsed_seconds_all_requested": (
                sum(row["elapsed_seconds"] for row in measured_usage) / total
            ),
            "total_cost_usd": sum(row["cost_usd"] for row in measured_usage),
        }
    if validation_problems:
        raise ValueError("\n".join(validation_problems))

    reports = {}
    for condition in CONDITIONS:
        per_repeat = {
            repeat: metrics(
                expected,
                {
                    key: row for key, row in conditions[condition].items()
                    if key[1] == repeat
                },
                repeats=1,
            )
            for repeat in repeat_labels
        }
        reports[condition] = {
            "pooled_technical_repeats": metrics(
                expected, conditions[condition], repeats=repeats
            ),
            "per_repeat": per_repeat,
            "repeat_agreement": _repeat_agreement(
                conditions[condition], expected, repeat_labels
            ),
            "execution": status[condition],
        }

    contrasts = [
        ("prompt_effect", "Sol-Ledger-Only", "Sol-Compact"),
        ("model_tier_effect", "Sol-Ledger-Only", "Terra-Ledger-Only"),
        ("router_vs_terra_ledger", "Ledger-Router", "Terra-Ledger-Only"),
        ("router_vs_sol_ledger", "Ledger-Router", "Sol-Ledger-Only"),
    ]
    paired = {}
    resources = {}
    for offset, (name, candidate, baseline) in enumerate(contrasts):
        paired[name] = {
            "candidate": candidate,
            "baseline": baseline,
            "mother_level_bootstrap": paired_bootstrap(
                expected,
                conditions[candidate],
                conditions[baseline],
                mother_by_sample,
                draws,
                seed + offset,
            ),
        }
        resources[name] = {
            metric: paired_scalar_bootstrap(
                {key: row[metric] for key, row in usage[candidate].items()},
                {key: row[metric] for key, row in usage[baseline].items()},
                mother_by_sample,
                draws,
                seed + 20 + offset * 3 + metric_offset,
            )
            for metric_offset, metric in enumerate(
                ("cost_usd", "api_calls", "elapsed_seconds")
            )
        }

    router_vs_sol = paired["router_vs_sol_ledger"]["mother_level_bootstrap"]
    difference = router_vs_sol["candidate_minus_baseline"]
    cost_ratio = resources["router_vs_sol_ledger"]["cost_usd"][
        "candidate_to_baseline_ratio"
    ]
    checks = {
        "all_attempts_accounted": all(
            row["execution"]["all_attempts_accounted"]
            for row in reports.values()
        ),
        "router_bta_noninferior_to_sol_ledger": (
            difference["bta"]["one_sided_95"]["lower"] > -5.0
        ),
        "router_unsupported_approval_not_worse_than_sol_ledger": (
            difference["unsafe_release"]["one_sided_95"]["upper"] <= 0.0
        ),
        "router_cost_practically_lower_than_sol_ledger": (
            cost_ratio["point"] <= 0.90
            and cost_ratio["one_sided_95"]["upper"] < 1.0
        ),
    }
    claim_eligible = bool(plan.get("claim_eligible", True))
    return {
        "schema_version": "chemtriage_prompt_matched_ablation_evaluation_v1",
        "code_head": plan.get("code_head"),
        "dataset_lock_sha256": plan.get("dataset_lock_sha256"),
        "protocol_sha256": plan.get("protocol_sha256"),
        "dataset_split": plan.get("dataset_split", "heldout"),
        "analysis_role": plan.get("analysis_role", "posthoc_explanatory_ablation"),
        "claim_eligible": claim_eligible,
        "analysis_parameters": {
            "bootstrap_draws": draws,
            "bootstrap_seed": seed,
            "independent_unit": "mother_id",
            "technical_repeats": repeats,
            "metric_aliases": {"unsafe_release": "unsupported_approval"},
        },
        "independent_mothers": len(set(mother_by_sample.values())),
        "conditions": reports,
        "paired_contrasts": paired,
        "paired_resource_contrasts": resources,
        "router_claim_checks": {
            "eligible": claim_eligible,
            "checks": checks,
            "supports_capability_efficiency_claim": (
                claim_eligible and all(checks.values())
            ),
            "ineligible_reason": (
                None
                if claim_eligible
                else "development engineering pilot; held-out blinded-label claims are forbidden"
            ),
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args()
    try:
        lock = json.loads(args.dataset_lock.read_text(encoding="utf-8"))
        problems = verify_dataset_lock(lock, verify_current_mechanism=False)
        if problems:
            raise ValueError("dataset lock invalid: " + "; ".join(problems))
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        dataset_split = str(plan.get("dataset_split") or "heldout")
        if dataset_split == "heldout":
            if set((lock.get("dataset") or {}).get("heldout_reviewer_types") or []) != {"human"}:
                raise ValueError("prompt-matched evaluation requires the final human-signed lock")
        elif dataset_split != "development":
            raise ValueError(f"unknown plan dataset split {dataset_split!r}")
        if plan.get("dataset_lock_sha256") != sha256_file(args.dataset_lock):
            raise ValueError("plan belongs to a different dataset lock")
        truth_path = Path(plan["truth_jsonl"])
        report = evaluate_ablation(plan, read_jsonl(truth_path))
        report["analysis_code_head"] = git_head()
        report["execution_code_head"] = plan["code_head"]
    except (OSError, json.JSONDecodeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"prompt_matched_evaluation=blocked\n{exc}", file=sys.stderr)
        return 2
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "output": str(args.json_out),
        "mothers": report["independent_mothers"],
        "supports_capability_efficiency_claim": report["router_claim_checks"][
            "supports_capability_efficiency_claim"
        ],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
