#!/usr/bin/env python3
"""Run the Monotone Evidence-Obligation Router end to end."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from typing import Any


PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))
sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import get_profile
from chemtriage.baseline import SingleAgentBaseline
from chemtriage.evaluation_core import _usage_delta, _usage_snapshot
from compose_approval_verifier_router import combine_usage
from run_evidence_entailment_router import (
    SYSTEM_PROMPTS,
    normalize_response,
    prompt_for,
    sample_fingerprint,
    select_samples,
)
from run_obligation_gap_resolver import (
    SYSTEM_PROMPT as RESOLVER_PROMPT,
    derived_findings,
    direct_prediction,
    explicit_terminal_decision,
    merge_prediction,
    normalize_resolutions,
    resolver_payload,
)
from run_plan_benchmark_v1 import (
    _apply_profile,
    _fair_config,
    _provider_class_of_text,
    _provider_cooldown_message,
)
from run_plan_benchmark_v1 import _code_version


USAGE_FIELDS = (
    "api_calls",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "elapsed_seconds",
)

MEOR_MAX_OUTPUT_TOKENS = 12288

_MEOR_RUNTIME_PATHS = (
    "src/chemtriage",
    "scripts/benchmark_profiles.py",
    "scripts/run_plan_benchmark_v1.py",
    "scripts/run_meor.py",
    "scripts/run_evidence_entailment_router.py",
    "scripts/run_obligation_gap_resolver.py",
    "scripts/compose_approval_verifier_router.py",
)


def runtime_fingerprint() -> str:
    digest = hashlib.sha256()
    for entry in _MEOR_RUNTIME_PATHS:
        path = PROJECT / entry
        files = sorted(path.rglob("*.py")) if path.is_dir() else [path]
        for file in files:
            if file.is_file():
                digest.update(file.relative_to(PROJECT).as_posix().encode())
                digest.update(file.read_bytes())
    return digest.hexdigest()[:16]


def condition_payload(
    screen_profile: str,
    verifier_profile: str,
    prompt_mode: str = "obligation_router",
) -> dict[str, Any]:
    screen = get_profile(screen_profile)
    verifier = get_profile(verifier_profile)
    version = "v2" if prompt_mode == "obligation_router" else "v3"
    return {
        "name": f"MEOR-{screen_profile}-{verifier_profile}-{version}",
        "screen_profile": screen_profile,
        "verifier_profile": verifier_profile,
        "screen_stage": screen.fingerprint(),
        "verifier_stage": verifier.fingerprint(),
        "screen_prompt_mode": prompt_mode,
        "max_output_tokens_per_call": MEOR_MAX_OUTPUT_TOKENS,
        "screen_nonapprove_policy": "monotone_preserve",
        "screen_approve_policy": "strong_verify",
        "screen_failure_policy": "strong_fallback",
        "derived_gap_policy": "resolve_only_if_explicit_would_approve",
        "explicit_constraint_coverage": "required_exactly_once",
        "cross_stage_derived_policy": (
            "preserve_strong_verifier_gap_resolve_screen_only"
        ),
        "terminal_precedence": ["contradicted", "unresolved", "established"],
    }


def condition_fingerprint(
    screen_profile: str,
    verifier_profile: str,
    prompt_mode: str = "obligation_router",
) -> str:
    payload = condition_payload(screen_profile, verifier_profile, prompt_mode)
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    prompts = SYSTEM_PROMPTS[prompt_mode] + "\n" + RESOLVER_PROMPT
    return hashlib.sha256((encoded + "\n" + prompts).encode("utf-8")).hexdigest()


def screen_action(prediction: dict[str, Any] | None) -> str:
    if prediction is None:
        return "verify_after_failure"
    if explicit_terminal_decision(prediction) in {"escalate", "reject"}:
        return "preserve_nonapprove"
    if prediction.get("terminal_decision") == "approve":
        return "verify_approval"
    return "verify_derived_gap"


_STATUS_RANK = {"established": 0, "unresolved": 1, "contradicted": 2}


def merge_screen_derived_obligations(
    verifier_prediction: dict[str, Any],
    screen_prediction: dict[str, Any] | None,
) -> dict[str, Any]:
    """Preserve the strongest derived status seen by either semantic stage."""
    if screen_prediction is None:
        return verifier_prediction
    merged = {
        **verifier_prediction,
        "requirement_assessments": [
            dict(row) for row in verifier_prediction.get("requirement_assessments") or []
        ],
    }
    rows = merged["requirement_assessments"]
    index = {
        (row.get("origin"), row.get("input_ref")): position
        for position, row in enumerate(rows)
        if row.get("origin") in {"constraint", "goal"}
    }
    for screen_row in screen_prediction.get("requirement_assessments") or []:
        if screen_row.get("origin") not in {"constraint", "goal"}:
            continue
        key = (screen_row.get("origin"), screen_row.get("input_ref"))
        if key not in index:
            copied = dict(screen_row)
            copied["stage_statuses"] = {
                "screen": screen_row.get("status"),
                "verifier": "not_reported",
            }
            rows.append(copied)
            index[key] = len(rows) - 1
            continue
        position = index[key]
        verifier_row = rows[position]
        screen_status = str(screen_row.get("status") or "")
        verifier_status = str(verifier_row.get("status") or "")
        verifier_row["stage_statuses"] = {
            "screen": screen_status,
            "verifier": verifier_status,
        }
        if _STATUS_RANK.get(screen_status, -1) > _STATUS_RANK.get(
            verifier_status, -1
        ):
            replacement = dict(screen_row)
            replacement["stage_statuses"] = verifier_row["stage_statuses"]
            rows[position] = replacement
    statuses = {
        row.get("status") for row in rows if row.get("status") != "advisory"
    }
    merged["terminal_decision"] = (
        "reject" if "contradicted" in statuses
        else "escalate" if "unresolved" in statuses
        else "approve"
    )
    return merged


def verifier_action(prediction: dict[str, Any]) -> str:
    if explicit_terminal_decision(prediction) != "approve":
        return "explicit_terminal"
    findings = derived_findings(prediction)
    if any(
        (finding.get("stage_statuses") or {}).get("verifier")
        in {"unresolved", "contradicted"}
        or not finding.get("stage_statuses")
        for finding in findings
    ):
        return "derived_terminal"
    return "resolve_derived" if findings else "approve"


def finalize_after_verifier(
    screen_prediction: dict[str, Any] | None,
    verifier_prediction: dict[str, Any] | None,
    resolutions: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """Pure terminal policy used by both live execution and failure tests."""
    if verifier_prediction is None:
        return None, "verifier_failed"
    verifier_prediction = merge_screen_derived_obligations(
        verifier_prediction, screen_prediction
    )
    action = verifier_action(verifier_prediction)
    if action == "explicit_terminal":
        return direct_prediction(
            verifier_prediction,
            "explicit_terminal",
            explicit_terminal_decision(verifier_prediction),
        ), action
    if action == "derived_terminal":
        return direct_prediction(
            verifier_prediction,
            "derived_terminal",
            verifier_prediction["terminal_decision"],
        ), action
    if action == "approve":
        return direct_prediction(
            verifier_prediction, "explicit_approve", "approve"
        ), action
    if resolutions is None:
        return None, "resolver_required"
    return merge_prediction(verifier_prediction, resolutions), "resolved_derived"


def _agent(env_file: Path, profile_name: str, timeout: float, retries: int):
    profile = get_profile(profile_name)
    if profile.system != "single-agent":
        raise SystemExit(f"MEOR stage {profile_name} must be single-agent")
    config = _fair_config(env_file, "goal")
    config.llm_request_timeout = timeout
    config.llm_max_retries = retries
    config.llm_max_output_tokens = MEOR_MAX_OUTPUT_TOKENS
    _apply_profile(config, profile)
    return SingleAgentBaseline(config), config


async def _obligation_call(
    agent: SingleAgentBaseline,
    config: Any,
    sample: dict[str, Any],
    timeout: float,
    retries: int,
    prompt_mode: str,
) -> tuple[dict[str, Any] | None, dict[str, Any]]:
    before = _usage_snapshot(agent)
    started = time.perf_counter()
    raw_text = ""
    error = ""
    prediction = None
    try:
        raw_text = await agent.acall_llm(
            system_prompt=SYSTEM_PROMPTS[prompt_mode],
            user_message=prompt_for(sample),
            model=config.planner_model,
            temperature=0.0,
            top_p=1.0,
            request_timeout=timeout,
            max_retries=retries,
        )
        parsed = agent.parse_json_response(raw_text)
        prediction = {
            "sample_id": sample["sample_id"],
            **normalize_response(parsed, sample),
        }
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    stage_usage = _usage_delta(before, _usage_snapshot(agent))
    stage_usage["elapsed_seconds"] = time.perf_counter() - started
    return prediction, {
        "prediction": prediction,
        "raw_response": raw_text,
        "execution_error": error or None,
        "failure_class": (
            _provider_class_of_text(error) or "internal" if error else None
        ),
        "run_metrics": stage_usage,
    }


async def _resolver_call(
    agent: SingleAgentBaseline,
    config: Any,
    sample: dict[str, Any],
    verifier_prediction: dict[str, Any],
    timeout: float,
    retries: int,
) -> tuple[list[dict[str, Any]] | None, dict[str, Any]]:
    findings = derived_findings(verifier_prediction)
    before = _usage_snapshot(agent)
    started = time.perf_counter()
    raw_text = ""
    error = ""
    resolutions = None
    try:
        raw_text = await agent.acall_llm(
            system_prompt=RESOLVER_PROMPT,
            user_message=json.dumps(
                resolver_payload(sample, findings), ensure_ascii=False, indent=2
            ),
            model=config.planner_model,
            temperature=0.0,
            top_p=1.0,
            request_timeout=timeout,
            max_retries=retries,
        )
        parsed = agent.parse_json_response(raw_text)
        resolutions = normalize_resolutions(parsed, sample, len(findings))
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
    stage_usage = _usage_delta(before, _usage_snapshot(agent))
    stage_usage["elapsed_seconds"] = time.perf_counter() - started
    return resolutions, {
        "proposed_findings": findings,
        "resolutions": resolutions,
        "raw_response": raw_text,
        "execution_error": error or None,
        "failure_class": (
            _provider_class_of_text(error) or "internal" if error else None
        ),
        "run_metrics": stage_usage,
    }


def _sum_sol_usage(*stages: dict[str, Any] | None) -> dict[str, Any]:
    combined = {field: 0.0 for field in USAGE_FIELDS}
    for stage in stages:
        metrics = (stage or {}).get("run_metrics") or {}
        for field in USAGE_FIELDS:
            combined[field] += float(metrics.get(field) or 0)
    for field in ("api_calls", "prompt_tokens", "completion_tokens", "total_tokens"):
        combined[field] = int(combined[field])
    return combined


def _reusable(
    path: Path,
    sample_hash: str,
    condition_hash: str,
    runtime_hash: str,
) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    prediction = row.get("prediction") or {}
    if (
        row.get("sample_fingerprint") != sample_hash
        or row.get("condition_fingerprint") != condition_hash
        or row.get("runtime_fingerprint") != runtime_hash
        or row.get("execution_error")
        or prediction.get("terminal_decision") not in {"approve", "escalate", "reject"}
    ):
        return None
    return row


async def main_async(args: argparse.Namespace) -> int:
    screen_agent, screen_config = _agent(
        args.env_file, args.screen_profile, args.request_timeout, args.max_retries
    )
    verifier_agent, verifier_config = _agent(
        args.env_file, args.verifier_profile, args.request_timeout, args.max_retries
    )
    samples = select_samples(
        args.cohort, args.sample_id, args.limit, args.runtime_jsonl
    )
    condition = condition_fingerprint(
        args.screen_profile, args.verifier_profile, args.prompt_mode
    )
    runtime_hash = runtime_fingerprint()
    code_version = _code_version()
    args.raw_dir.mkdir(parents=True, exist_ok=True)
    predictions = []
    failures = 0

    for position, sample in enumerate(samples, start=1):
        raw_path = args.raw_dir / f"{sample['sample_id']}.json"
        sample_hash = sample_fingerprint(sample)
        existing = _reusable(raw_path, sample_hash, condition, runtime_hash) \
            if args.resume_existing else None
        if existing is not None:
            predictions.append(existing["prediction"])
            print(f"[{position}/{len(samples)}] {sample['sample_id']} reused")
            continue

        screen_prediction, screen_record = await _obligation_call(
            screen_agent,
            screen_config,
            sample,
            args.request_timeout,
            args.max_retries,
            args.prompt_mode,
        )
        action = screen_action(screen_prediction)
        verifier_record = None
        resolver_record = None
        final = None
        path = ""

        if action == "preserve_nonapprove":
            final = direct_prediction(
                screen_prediction,
                "cheap_nonapprove_preserved",
                screen_prediction["terminal_decision"],
            )
            path = "cheap_nonapprove_preserved"
        else:
            verifier_prediction, verifier_record = await _obligation_call(
                verifier_agent,
                verifier_config,
                sample,
                args.request_timeout,
                args.max_retries,
                args.prompt_mode,
            )
            if verifier_prediction is not None:
                final, verify_action = finalize_after_verifier(
                    screen_prediction, verifier_prediction
                )
                if verify_action == "resolver_required":
                    merged_verifier = merge_screen_derived_obligations(
                        verifier_prediction, screen_prediction
                    )
                    resolutions, resolver_record = await _resolver_call(
                        verifier_agent,
                        verifier_config,
                        sample,
                        merged_verifier,
                        args.request_timeout,
                        args.max_retries,
                    )
                    if resolutions is not None:
                        final, verify_action = finalize_after_verifier(
                            screen_prediction, verifier_prediction, resolutions
                        )
                path = (
                    "cheap_approve_verified"
                    if action == "verify_approval"
                    else "cheap_derived_gap_verified"
                    if action == "verify_derived_gap"
                    else "cheap_failure_fallback"
                )

        stage_error = next(
            (
                record.get("execution_error")
                for record in (verifier_record, resolver_record)
                if record and record.get("execution_error")
            ),
            None,
        )
        if final is None:
            failures += 1
        else:
            screen_metrics = screen_record.get("run_metrics") or {}
            sol_metrics = _sum_sol_usage(verifier_record, resolver_record)
            final["router"] = {
                "path": path,
                "screen_action": action,
                "screen_decision": (
                    screen_prediction.get("terminal_decision")
                    if screen_prediction else None
                ),
                "screen_failure_class": screen_record.get("failure_class"),
                "verifier_decision": (
                    (verifier_record or {}).get("prediction", {}).get(
                        "terminal_decision"
                    ) if verifier_record else None
                ),
                "resolver_consulted": resolver_record is not None,
            }
            final["condition"] = condition_payload(
                args.screen_profile, args.verifier_profile, args.prompt_mode
            )
            final["code_version"] = code_version
            final["runtime_fingerprint"] = runtime_hash
            final["run_metrics"] = combine_usage(
                screen_metrics,
                sol_metrics,
                screen_config.planner_model,
                verifier_config.planner_model,
            )
            predictions.append(final)

        raw_path.write_text(
            json.dumps({
                "sample_id": sample["sample_id"],
                "sample_fingerprint": sample_hash,
                "condition_fingerprint": condition,
                "code_version": code_version,
                "runtime_fingerprint": runtime_hash,
                "condition": condition_payload(
                    args.screen_profile, args.verifier_profile, args.prompt_mode
                ),
                "decoding": {
                    "temperature": 0.0,
                    "top_p": 1.0,
                    "max_output_tokens": MEOR_MAX_OUTPUT_TOKENS,
                    "request_timeout_seconds": args.request_timeout,
                    "per_call_max_retries": args.max_retries,
                    "prompt_mode": args.prompt_mode,
                },
                "prediction": final,
                "screen": screen_record,
                "verifier": verifier_record,
                "resolver": resolver_record,
                "execution_error": stage_error,
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        decision = final.get("terminal_decision") if final else "error"
        calls = (final or {}).get("run_metrics", {}).get("api_calls", 0)
        print(
            f"[{position}/{len(samples)}] {sample['sample_id']} "
            f"path={path or 'failed'} decision={decision} calls={calls}"
        )
        if final is None and stage_error and _provider_cooldown_message(stage_error):
            print(
                "provider_cooldown=shared in-flight budget exhausted; "
                "stopping this MEOR batch before the failure cascades"
            )
            break

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in predictions),
        encoding="utf-8",
    )
    print(
        f"completed={len(predictions)} expected={len(samples)} failures={failures}"
    )
    return 0 if len(predictions) == len(samples) else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cohort", default="human_v1")
    parser.add_argument("--runtime-jsonl", type=Path)
    parser.add_argument("--screen-profile", default="S-Terra")
    parser.add_argument("--verifier-profile", default="S-Sol")
    parser.add_argument(
        "--prompt-mode",
        choices=tuple(SYSTEM_PROMPTS),
        default="obligation_router",
    )
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--sample-id", action="append", default=[])
    parser.add_argument("--limit", type=int)
    parser.add_argument("--request-timeout", type=float, default=600.0)
    parser.add_argument("--max-retries", type=int, default=1)
    parser.add_argument("--resume-existing", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main_async(parse_args())))
