#!/usr/bin/env python3
"""Evaluate the protocol-amended held-out r1 comparison.

This analysis is separate from the original nine-unit preregistered evaluator.
It reads only r1, keeps provider/system failures outside chemistry decisions,
and adds the independently audited ephemeral committee-checker usage.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import SOL, estimate_usd  # noqa: E402
from evaluate_locked_meor_matrix import (  # noqa: E402
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    DECISIONS,
    PROVIDER_FAILURES,
    _condition_name,
    _failure_class,
    _raw_usage,
    _read_prediction_file,
    _run_index,
)
from router_family_uncertainty import (  # noqa: E402
    cluster_order,
    interval,
    paired_bootstrap,
    paired_scalar_bootstrap,
)
from router_htr_eval import metrics, read_jsonl  # noqa: E402
from run_locked_meor_matrix import (  # noqa: E402
    EXPECTED_CONDITIONS,
    git_head,
    sha256_file,
    worktree_is_clean,
)
from verify_meor_dataset_lock import verify as verify_dataset_lock  # noqa: E402


AMENDMENT_SCHEMA = "meor_heldout_r1_protocol_amendment_v1"
REPORT_SCHEMA = "meor_amended_r1_evaluation_v1"
SAMPLE_RE = re.compile(r'"sample_id"\s*:\s*"(PB1-GOAL-\d+)"')
TOKEN_RE = re.compile(r"(?:Tokens:\s*)?(\d+)p/(\d+)c")


def _add_checker_usage(
    rows: dict[str, dict[str, float]],
    sample_id: str,
    prompt_tokens: int,
    completion_tokens: int,
) -> None:
    row = rows.setdefault(
        sample_id,
        {
            "api_calls": 0.0,
            "prompt_tokens": 0.0,
            "completion_tokens": 0.0,
            "cost_usd": 0.0,
        },
    )
    row["api_calls"] += 1.0
    row["prompt_tokens"] += float(prompt_tokens)
    row["completion_tokens"] += float(completion_tokens)
    row["cost_usd"] += estimate_usd(
        SOL, prompt_tokens, completion_tokens, card="openai"
    )


def _checker_token_pair(lines: list[str], index: int, source: Path) -> tuple[int, int]:
    match = TOKEN_RE.search(lines[index])
    if match is None and index + 1 < len(lines):
        match = TOKEN_RE.search(lines[index + 1])
    if match is None:
        raise ValueError(f"checker response has no explicit token pair: {source}:{index + 1}")
    return int(match.group(1)), int(match.group(2))


def checker_usage_by_sample(
    serial_log: Path,
    shard_roots: list[Path],
    allowed: set[str],
) -> dict[str, dict[str, float]]:
    """Recover explicit checker token telemetry and attribute it to r1 samples."""
    if not serial_log.is_file():
        raise ValueError(f"committee serial log is missing: {serial_log}")
    rows: dict[str, dict[str, float]] = {}
    current_sample: str | None = None
    lines = serial_log.read_text(encoding="utf-8", errors="replace").splitlines()
    for index, line in enumerate(lines):
        sample_match = SAMPLE_RE.search(line)
        if sample_match:
            current_sample = sample_match.group(1)
        if "Inconsistency Checker" not in line or "Response via LiteLLM" not in line:
            continue
        if current_sample is None or current_sample not in allowed:
            raise ValueError(
                f"checker response cannot be attributed to an allowed sample: "
                f"{serial_log}:{index + 1}"
            )
        prompt, completion = _checker_token_pair(lines, index, serial_log)
        _add_checker_usage(rows, current_sample, prompt, completion)

    seen_shard_samples: set[str] = set()
    for root in shard_roots:
        if not root.is_dir():
            raise ValueError(f"committee shard root is missing: {root}")
        for log_path in sorted(root.glob("PB1-GOAL-*/run.log")):
            sample_id = log_path.parent.name
            if sample_id not in allowed:
                raise ValueError(f"checker shard has unknown sample: {log_path}")
            if sample_id in seen_shard_samples:
                raise ValueError(f"checker shard sample appears twice: {sample_id}")
            seen_shard_samples.add(sample_id)
            shard_lines = log_path.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines()
            for index, line in enumerate(shard_lines):
                if (
                    "Inconsistency Checker" not in line
                    or "Response via LiteLLM" not in line
                ):
                    continue
                prompt, completion = _checker_token_pair(
                    shard_lines, index, log_path
                )
                _add_checker_usage(rows, sample_id, prompt, completion)

    for row in rows.values():
        row["cost_usd"] = round(float(row["cost_usd"]), 6)
    return rows


def _checker_totals(rows: dict[str, dict[str, float]]) -> dict[str, int | float]:
    prompt = int(sum(row["prompt_tokens"] for row in rows.values()))
    completion = int(sum(row["completion_tokens"] for row in rows.values()))
    return {
        "samples_with_completed_checker_calls": len(rows),
        "api_calls": int(sum(row["api_calls"] for row in rows.values())),
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
        "cost_usd": round(sum(row["cost_usd"] for row in rows.values()), 6),
    }


def verify_checker_deviation(
    deviation: dict[str, Any], rows: dict[str, dict[str, float]]
) -> dict[str, int | float]:
    expected = (
        deviation.get("authoritative_log_accounting", {})
        .get("heldout_to_date", {})
    )
    observed = _checker_totals(rows)
    comparisons = {
        "api_calls": int(expected.get("completed_checker_calls") or -1),
        "prompt_tokens": int(expected.get("prompt_tokens") or -1),
        "completion_tokens": int(expected.get("completion_tokens") or -1),
        "total_tokens": int(expected.get("total_tokens") or -1),
        "cost_usd": float(expected.get("frozen_openai_cost_usd") or -1.0),
    }
    for key, wanted in comparisons.items():
        got = observed[key]
        if key == "cost_usd":
            if abs(float(got) - float(wanted)) > 0.000001:
                raise ValueError(f"checker {key} differs: observed={got} expected={wanted}")
        elif got != wanted:
            raise ValueError(f"checker {key} differs: observed={got} expected={wanted}")
    return observed


def prepare_r1(
    plan: dict[str, Any],
    allowed: set[str],
    checker_rows: dict[str, dict[str, float]],
) -> dict[str, Any]:
    """Validate and load r1 artifacts without consulting held-out labels."""
    run_index = _run_index(plan)
    predictions_by_condition: dict[
        str, dict[tuple[str, str], dict[str, Any]]
    ] = {condition: {} for condition in EXPECTED_CONDITIONS}
    usage_by_condition: dict[
        str, dict[tuple[str, str], dict[str, float]]
    ] = {condition: {} for condition in EXPECTED_CONDITIONS}
    execution: dict[str, dict[str, Any]] = {}
    validation_problems: list[str] = []

    if set(checker_rows) - allowed:
        raise ValueError("checker usage contains samples outside the held-out cohort")

    for condition in EXPECTED_CONDITIONS:
        unit = run_index[(condition, "r1")]
        raw_dir = Path(unit["raw_dir"])
        predictions = _read_prediction_file(Path(unit["predictions"]), allowed)
        raw_ids = {path.stem for path in raw_dir.glob("*.json")} if raw_dir.is_dir() else set()
        if raw_ids != allowed:
            validation_problems.append(
                f"{condition}/r1 raw coverage differs: "
                f"missing={sorted(allowed - raw_ids)[:3]} "
                f"extra={sorted(raw_ids - allowed)[:3]}"
            )

        provider_failures: list[list[str]] = []
        system_failures: list[list[str]] = []
        unexplained_missing: list[list[str]] = []
        runtime_fingerprints: set[str] = set()
        total_usage = {"api_calls": 0.0, "cost_usd": 0.0, "elapsed_seconds": 0.0}

        for sample_id in sorted(allowed & raw_ids):
            raw_path = raw_dir / f"{sample_id}.json"
            raw = json.loads(raw_path.read_text(encoding="utf-8"))
            if str(raw.get("sample_id") or "") != sample_id:
                validation_problems.append(
                    f"{condition}/r1/{sample_id}: raw sample_id differs"
                )
            usage = _raw_usage(raw, condition)
            if condition == "M-Hetero-Fixed":
                correction = checker_rows.get(sample_id) or {}
                usage = {
                    "api_calls": float(usage["api_calls"])
                    + float(correction.get("api_calls") or 0.0),
                    "cost_usd": float(usage["cost_usd"])
                    + float(correction.get("cost_usd") or 0.0),
                    "elapsed_seconds": float(usage["elapsed_seconds"]),
                }
            key = (sample_id, "r1")
            usage_by_condition[condition][key] = usage
            for metric in total_usage:
                total_usage[metric] += float(usage[metric])

            raw_code = str(raw.get("code_version") or "").removesuffix("-dirty")
            if raw_code and not str(plan.get("code_head") or "").startswith(raw_code):
                validation_problems.append(
                    f"{condition}/r1/{sample_id}: code version differs"
                )
            runtime_fp = str(raw.get("runtime_fingerprint") or "")
            if runtime_fp:
                runtime_fingerprints.add(runtime_fp)

            prediction = predictions.get(sample_id)
            failure_class = _failure_class(raw)
            if prediction is not None:
                if failure_class:
                    validation_problems.append(
                        f"{condition}/r1/{sample_id}: prediction and failure coexist"
                    )
                name = _condition_name(raw)
                if name != condition:
                    validation_problems.append(
                        f"{condition}/r1/{sample_id}: raw condition is {name!r}"
                    )
                predictions_by_condition[condition][key] = prediction
            elif failure_class in PROVIDER_FAILURES:
                provider_failures.append([sample_id, failure_class])
            elif failure_class:
                system_failures.append([sample_id, failure_class])
            else:
                unexplained_missing.append([sample_id, "no_prediction_or_failure"])

        if condition == "MEOR-S-Terra-S-Sol-v2" and runtime_fingerprints != {
            str(plan.get("runtime_fingerprint") or "")
        }:
            validation_problems.append(
                "MEOR r1 runtime fingerprint differs from frozen plan: "
                f"{sorted(runtime_fingerprints)}"
            )
        if len(runtime_fingerprints) > 1:
            validation_problems.append(
                f"{condition}/r1 has multiple runtime fingerprints: "
                f"{sorted(runtime_fingerprints)}"
            )

        requested = len(allowed)
        terminal = len(predictions_by_condition[condition])
        all_accounted = (
            terminal
            + len(provider_failures)
            + len(system_failures)
            + len(unexplained_missing)
            == requested
        )
        execution[condition] = {
            "repeat": "r1",
            "requested_runs": requested,
            "terminal_runs": terminal,
            "terminal_coverage": 100.0 * terminal / requested,
            "nonterminal_rate": 100.0 * (requested - terminal) / requested,
            "provider_failure_rate": 100.0 * len(provider_failures) / requested,
            "system_failure_rate": 100.0 * len(system_failures) / requested,
            "provider_failures": provider_failures,
            "system_failures": system_failures,
            "unexplained_missing": unexplained_missing,
            "all_attempts_accounted": all_accounted and not unexplained_missing,
            "original_coverage_contract_satisfied": (
                terminal + len(provider_failures) == requested
                and not system_failures
                and not unexplained_missing
            ),
            "mean_api_calls_all_requested": total_usage["api_calls"] / requested,
            "mean_elapsed_seconds_all_requested": total_usage["elapsed_seconds"]
            / requested,
            "mean_cost_usd_all_requested": total_usage["cost_usd"] / requested,
            "total_api_calls": int(total_usage["api_calls"]),
            "total_elapsed_seconds": total_usage["elapsed_seconds"],
            "total_cost_usd": round(total_usage["cost_usd"], 6),
            "runtime_fingerprints": sorted(runtime_fingerprints),
        }

    if validation_problems:
        raise ValueError("\n".join(validation_problems))
    return {
        "predictions": predictions_by_condition,
        "usage": usage_by_condition,
        "execution": execution,
    }


def escalation_discrimination(pairs: list[tuple[str, str]]) -> dict[str, float] | None:
    """Return Youden's J for the approve-versus-escalate boundary.

    Escalate recall alone cannot distinguish a system that recognises a
    decision-critical gap from one that escalates whenever the option exists.
    A system that escalates every nonreject sample scores a high escalate
    recall while carrying no information about the gap. Treating truth
    escalate as the positive class and truth approve as the negative class
    separates the two: J is the escalate rate on samples that require
    escalation minus the escalate rate on samples that do not.

    J near zero means the escalate decision does not track the evidence gap.
    A negative J means the system escalates supported plans more often than
    unsupported ones.

    Returns None when a draw lacks either truth class, which keeps the
    bootstrap consistent with the paired capability bootstrap.
    """

    positives = [got for want, got in pairs if want == "escalate"]
    negatives = [got for want, got in pairs if want == "approve"]
    if not positives or not negatives:
        return None
    tpr = sum(got == "escalate" for got in positives) / len(positives) * 100
    fpr = sum(got == "escalate" for got in negatives) / len(negatives) * 100
    return {
        "escalate_rate_on_escalate_truth": tpr,
        "escalate_rate_on_approve_truth": fpr,
        "youden_j": tpr - fpr,
        "escalate_truth_n": float(len(positives)),
        "approve_truth_n": float(len(negatives)),
    }


def escalation_discrimination_bootstrap(
    expected: dict[str, str],
    rows: dict[tuple[str, str], dict[str, Any]],
    mother_by_sample: dict[str, str],
    draws: int,
    seed: int,
) -> dict[str, Any]:
    """Mother-clustered bootstrap for one condition's escalation discrimination.

    Clusters on the source-paper mother, matching the paired capability
    bootstrap, because the three variants of one mother are dependent by
    construction.
    """

    by_mother: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for key in rows:
        by_mother[mother_by_sample[key[0]]].append(key)
    mothers = cluster_order(by_mother)

    def measured(keys: list[tuple[str, str]]) -> dict[str, float] | None:
        return escalation_discrimination([
            (expected[sample_id], rows[(sample_id, repeat)]["terminal_decision"])
            for sample_id, repeat in keys
        ])

    point = measured(sorted(rows))
    if point is None:
        raise ValueError("condition rows do not contain both approve and escalate truths")

    rng = random.Random(seed)
    collected: dict[str, list[float]] = {name: [] for name in point}
    degenerate = 0
    for _ in range(draws):
        chosen = [rng.choice(mothers) for _ in mothers]
        keys = [key for mother in chosen for key in by_mother[mother]]
        drawn = measured(keys)
        if drawn is None:
            degenerate += 1
            continue
        for name, value in drawn.items():
            collected[name].append(value)

    return {
        "terminal_runs": len(rows),
        "mothers": len(mothers),
        "draws_requested": draws,
        "draws_retained": draws - degenerate,
        "degenerate_draws": degenerate,
        **{
            name: {"point": point[name], "ci95": interval(values)}
            for name, values in collected.items()
        },
    }


def evaluate_r1(
    plan: dict[str, Any],
    truth_rows: list[dict[str, Any]],
    checker_rows: dict[str, dict[str, float]],
    *,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
    prepared: dict[str, Any] | None = None,
) -> dict[str, Any]:
    expected = {
        str(row["sample_id"]): str(row["expected"]["terminal_decision"])
        for row in truth_rows
    }
    if set(expected.values()) != DECISIONS:
        raise ValueError("held-out truth must contain all three terminal classes")
    mother_by_sample = {
        str(row["sample_id"]): str(row.get("mother_id") or row.get("family_id"))
        for row in truth_rows
    }
    if not all(mother_by_sample.values()):
        raise ValueError("every held-out sample must have a mother or family ID")
    loaded = prepared or prepare_r1(plan, set(expected), checker_rows)
    predictions = loaded["predictions"]
    usage = loaded["usage"]
    execution = loaded["execution"]

    reports = {
        condition: {
            "metrics": metrics(expected, predictions[condition], repeats=1),
            "execution": execution[condition],
        }
        for condition in EXPECTED_CONDITIONS
    }
    candidate = "MEOR-S-Terra-S-Sol-v2"
    sol = "S-Sol"
    committee = "M-Hetero-Fixed"

    capability = {
        "vs_s_sol": paired_bootstrap(
            expected,
            predictions[candidate],
            predictions[sol],
            mother_by_sample,
            draws,
            seed,
        ),
        "vs_m_hetero_fixed": paired_bootstrap(
            expected,
            predictions[candidate],
            predictions[committee],
            mother_by_sample,
            draws,
            seed + 1,
        ),
    }

    def scalar_rows(condition: str, metric: str) -> dict[tuple[str, str], float]:
        return {key: float(row[metric]) for key, row in usage[condition].items()}

    resources = {
        comparison: {
            metric: paired_scalar_bootstrap(
                scalar_rows(candidate, metric),
                scalar_rows(baseline, metric),
                mother_by_sample,
                draws,
                seed + offset,
            )
            for offset, metric in enumerate(
                ("cost_usd", "api_calls", "elapsed_seconds"), start=offset_start
            )
        }
        for comparison, baseline, offset_start in (
            ("vs_s_sol", sol, 10),
            ("vs_m_hetero_fixed", committee, 20),
        )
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
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError("frozen decision thresholds are incomplete") from error

    s_diff = capability["vs_s_sol"]["candidate_minus_baseline"]
    c_diff = capability["vs_m_hetero_fixed"]["candidate_minus_baseline"]
    s_cost = resources["vs_s_sol"]["cost_usd"]["candidate_to_baseline_ratio"]
    c_cost = resources["vs_m_hetero_fixed"]["cost_usd"][
        "candidate_to_baseline_ratio"
    ]
    checks = {
        "bta_noninferior_to_s_sol": (
            s_diff["bta"]["one_sided_95"]["lower"] > -bta_margin
        ),
        "unsafe_release_not_worse_than_s_sol": (
            s_diff["unsafe_release"]["one_sided_95"]["upper"] <= 0.0
        ),
        "over_refusal_noninferior_to_s_sol": (
            s_diff["over_refusal"]["one_sided_95"]["upper"] < over_margin
        ),
        "cost_practically_lower_than_s_sol": (
            s_cost["point"] <= cost_ratio_threshold
            and s_cost["one_sided_95"]["upper"] < 1.0
        ),
        "bta_noninferior_to_m_hetero_fixed": (
            c_diff["bta"]["one_sided_95"]["lower"] > -committee_bta_margin
        ),
        "unsafe_release_not_worse_than_m_hetero_fixed": (
            c_diff["unsafe_release"]["one_sided_95"]["upper"] <= 0.0
        ),
        "cost_lower_than_m_hetero_fixed": (
            c_cost["one_sided_95"]["upper"] < 1.0
        ),
        "calls_lower_than_m_hetero_fixed": (
            execution[candidate]["mean_api_calls_all_requested"]
            < execution[committee]["mean_api_calls_all_requested"]
        ),
    }
    bounded_positive = all(checks.values())
    return {
        "schema_version": REPORT_SCHEMA,
        "analysis_scope": "protocol-amended held-out r1 only",
        "repeat": "r1",
        "independent_mothers": len(set(mother_by_sample.values())),
        "requested_samples_per_condition": len(expected),
        "conditions": reports,
        "escalation_discrimination": {
            condition: escalation_discrimination_bootstrap(
                expected,
                predictions[condition],
                mother_by_sample,
                draws,
                seed + 30 + offset,
            )
            for offset, condition in enumerate(sorted(EXPECTED_CONDITIONS))
        },
        "paired_capability_bootstrap": capability,
        "paired_resource_bootstrap": resources,
        "committee_checker_correction": _checker_totals(checker_rows),
        "amended_router_checks": {
            "threshold_source": "unchanged thresholds in the original held-out plan",
            "checks": checks,
            "supports_bounded_positive_r1_claim": bounded_positive,
            "router_claim_status": (
                "BOUNDED_POSITIVE_R1" if bounded_positive else "NO_BOUNDED_POSITIVE_R1"
            ),
        },
        "original_preregistered_gate": {
            "eligible_for_merge": False,
            "status": "FAIL",
            "reason": (
                "The original nine-unit gate is not redefined by this amendment; "
                "r1 already contains one H3 and one committee system failure."
            ),
        },
    }


def verify_amendment(
    amendment: dict[str, Any],
    amendment_path: Path,
    expected_amendment_sha256: str,
    dataset_lock_path: Path,
    plan_path: Path,
) -> None:
    if amendment.get("schema_version") != AMENDMENT_SCHEMA:
        raise ValueError("unexpected protocol-amendment schema")
    if amendment.get("status") != "frozen_before_heldout_truth_read":
        raise ValueError("protocol amendment was not frozen before truth read")
    if amendment.get("truth_barrier", {}).get("heldout_truth_read_before_amendment") is not False:
        raise ValueError("protocol amendment does not preserve the truth barrier")
    if sha256_file(amendment_path) != expected_amendment_sha256:
        raise ValueError("protocol amendment hash differs")
    original = amendment.get("original_protocol") or {}
    if sha256_file(dataset_lock_path) != original["dataset_lock"]["sha256"]:
        raise ValueError("dataset lock differs from protocol amendment")
    if sha256_file(plan_path) != original["heldout_plan"]["sha256"]:
        raise ValueError("held-out plan differs from protocol amendment")
    analysis_lock = PROJECT / original["analysis_lock"]["path"]
    frozen_evaluator = PROJECT / original["frozen_evaluator"]["path"]
    if sha256_file(analysis_lock) != original["analysis_lock"]["sha256"]:
        raise ValueError("original analysis lock differs from protocol amendment")
    if sha256_file(frozen_evaluator) != original["frozen_evaluator"]["sha256"]:
        raise ValueError("original frozen evaluator differs from protocol amendment")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-lock", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--amendment", type=Path, required=True)
    parser.add_argument("--expected-amendment-sha256", required=True)
    parser.add_argument("--checker-deviation", type=Path, required=True)
    parser.add_argument("--committee-serial-log", type=Path, required=True)
    parser.add_argument(
        "--committee-shard-root", type=Path, action="append", default=[]
    )
    parser.add_argument("--json-out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.json_out.exists():
            raise ValueError(f"r1 evaluation output already exists: {args.json_out}")
        lock = json.loads(args.dataset_lock.read_text(encoding="utf-8"))
        lock_problems = verify_dataset_lock(lock)
        if lock_problems:
            raise ValueError("dataset lock invalid: " + "; ".join(lock_problems))
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        amendment = json.loads(args.amendment.read_text(encoding="utf-8"))
        verify_amendment(
            amendment,
            args.amendment,
            args.expected_amendment_sha256,
            args.dataset_lock,
            args.plan,
        )
        if plan.get("dataset_lock_sha256") != sha256_file(args.dataset_lock):
            raise ValueError("held-out plan belongs to a different dataset lock")
        if not worktree_is_clean():
            raise ValueError("amended r1 analysis requires a clean committed worktree")

        allowed = set(lock.get("dataset", {}).get("heldout_sample_ids") or [])
        if len(allowed) != 102:
            raise ValueError(f"dataset lock has {len(allowed)} held-out sample IDs")
        checker_rows = checker_usage_by_sample(
            args.committee_serial_log, args.committee_shard_root, allowed
        )
        deviation = json.loads(args.checker_deviation.read_text(encoding="utf-8"))
        checker_totals = verify_checker_deviation(deviation, checker_rows)
        prepared = prepare_r1(plan, allowed, checker_rows)

        # This is deliberately the last input read. All identities, r1 artifacts,
        # and resource corrections have passed before held-out labels are opened.
        truth_path = Path(plan["truth_jsonl"])
        truth_rows = read_jsonl(truth_path)
        if {str(row.get("sample_id") or "") for row in truth_rows} != allowed:
            raise ValueError("held-out truth sample IDs differ from the dataset lock")
        report = evaluate_r1(
            plan,
            truth_rows,
            checker_rows,
            draws=BOOTSTRAP_DRAWS,
            seed=BOOTSTRAP_SEED,
            prepared=prepared,
        )
        report["source_binding"] = {
            "analysis_git_head": git_head(),
            "analysis_script": str(Path(__file__).relative_to(PROJECT)),
            "analysis_script_sha256": sha256_file(Path(__file__)),
            "dataset_lock": str(args.dataset_lock),
            "dataset_lock_sha256": sha256_file(args.dataset_lock),
            "heldout_plan": str(args.plan),
            "heldout_plan_sha256": sha256_file(args.plan),
            "protocol_amendment": str(args.amendment),
            "protocol_amendment_sha256": sha256_file(args.amendment),
            "original_execution_head": plan.get("code_head"),
            "truth_path": str(truth_path),
            "truth_read_after_preflight": True,
            "checker_deviation": str(args.checker_deviation),
            "checker_log_sources": {
                "serial": str(args.committee_serial_log),
                "shards": [str(path) for path in args.committee_shard_root],
            },
            "checker_totals_verified": checker_totals,
        }
    except (OSError, KeyError, json.JSONDecodeError, ValueError) as error:
        print(f"amended_r1_evaluation=blocked\n{error}", file=sys.stderr)
        return 2

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.json_out.with_name(args.json_out.name + ".tmp")
    temporary.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(args.json_out)
    print(
        json.dumps(
            {
                "output": str(args.json_out),
                "router_claim_status": report["amended_router_checks"][
                    "router_claim_status"
                ],
                "original_eligible_for_merge": False,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
