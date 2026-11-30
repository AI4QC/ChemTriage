#!/usr/bin/env python3
"""Isolated one-sample worker for the interactive ChemTriage platform."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
sys.path.insert(0, str(PROJECT / "src"))
sys.path.insert(0, str(PROJECT / "scripts"))

from benchmark_profiles import (  # noqa: E402
    COMMON_ROLES,
    EXPERT_ROLES,
    PROFILES,
    BenchmarkProfile,
    estimate_usd,
    is_priced,
)
from apps.triage.platform import (  # noqa: E402
    WORKER_RESULT_PREFIX,
    build_platform_sample,
)
from evaluate_locked_meor_matrix import _failure_class  # noqa: E402
from run_meor import main_async as run_h3  # noqa: E402
from run_plan_benchmark_v1 import execute as run_plan  # noqa: E402


TOKEN_PAIR = re.compile(r"(?:Tokens:\s*)?(\d+)p/(\d+)c")


def _redact(text: Any) -> str:
    value = " ".join(str(text or "").split())
    secret = os.getenv("LLM_API_KEY", "")
    if secret:
        value = value.replace(secret, "[REDACTED]")
    value = re.sub(r"(?i)bearer\s+[A-Za-z0-9._-]+", "Bearer [REDACTED]", value)
    value = re.sub(r"\bsk-[A-Za-z0-9_-]{8,}\b", "[REDACTED]", value)
    return value[:800]


def _profile_names(request: dict[str, Any]) -> tuple[str, list[str]]:
    mode = request["system"]
    config = request.get("system_config") or {}
    if mode == "single-agent":
        model = str(config["model"]).strip()
        name = "Platform-Single"
        PROFILES[name] = BenchmarkProfile(
            name=name,
            system="single-agent",
            description="Interactive platform single-agent configuration.",
            single_agent_model=model,
            temperature=0.0,
            top_p=1.0,
        )
        return name, [model]
    if mode == "h3":
        screen_model = str(config["screen_model"]).strip()
        verifier_model = str(config["verifier_model"]).strip()
        for name, model in (
            ("Platform-H3-Screen", screen_model),
            ("Platform-H3-Verifier", verifier_model),
        ):
            PROFILES[name] = BenchmarkProfile(
                name=name,
                system="single-agent",
                description="Interactive platform H3 stage.",
                single_agent_model=model,
                temperature=0.0,
                top_p=1.0,
            )
        return "Platform-H3-Screen", [screen_model, verifier_model]

    default_model = str(config["default_model"]).strip()
    overrides = {
        str(key): str(value).strip()
        for key, value in (config.get("role_models") or {}).items()
        if str(value).strip()
    }
    roles = set(COMMON_ROLES) | set(EXPERT_ROLES)
    unknown = sorted(set(overrides) - roles)
    if unknown:
        raise ValueError(f"unknown committee roles: {unknown}")
    role_models = {role: overrides.get(role, default_model) for role in roles}
    name = "Platform-Committee"
    PROFILES[name] = BenchmarkProfile(
        name=name,
        system="chemtriage",
        description="Interactive platform committee configuration.",
        role_models=role_models,
        temperature=0.0,
        top_p=1.0,
        committee_max_concurrency=int(config.get("max_concurrency") or 4),
    )
    return name, sorted(set(role_models.values()))


def _checker_usage(log_text: str, model: str) -> dict[str, Any]:
    lines = log_text.splitlines()
    completed = priced = prompt = completion = 0
    for index, line in enumerate(lines):
        if "Inconsistency Checker" not in line or "Response via" not in line:
            continue
        completed += 1
        match = TOKEN_PAIR.search(line)
        if match is None and index + 1 < len(lines):
            match = TOKEN_PAIR.search(lines[index + 1])
        if match:
            priced += 1
            prompt += int(match.group(1))
            completion += int(match.group(2))
    return {
        "completed_calls": completed,
        "calls_with_explicit_tokens": priced,
        "calls_with_unknown_tokens": completed - priced,
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "cost_usd": estimate_usd(model, prompt, completion, card="openai"),
    }


def _metrics(prediction: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    return dict(
        raw.get("run_metrics")
        or prediction.get("run_metrics")
        or (prediction.get("run_metadata") or {}).get("run_metrics")
        or {}
    )


def _official_primary_cost(
    metrics: dict[str, Any], requested_models: list[str]
) -> tuple[float | None, str]:
    by_model = metrics.get("by_model") or {}
    if by_model:
        total = 0.0
        for model, usage in by_model.items():
            if not is_priced(model, card="openai"):
                return None, "unavailable_unpriced_model"
            total += estimate_usd(
                model,
                int((usage or {}).get("prompt_tokens") or 0),
                int((usage or {}).get("completion_tokens") or 0),
                card="openai",
            )
        return total, "complete_frozen_official_price_card"

    call_rows = [
        row
        for row in metrics.get("calls") or []
        if int(row.get("prompt_tokens") or 0)
        or int(row.get("completion_tokens") or 0)
    ]
    if call_rows:
        total = 0.0
        for row in call_rows:
            model = str(row.get("actual_model") or row.get("requested_model") or "")
            if not is_priced(model, card="openai"):
                return None, "unavailable_unpriced_model"
            total += estimate_usd(
                model,
                int(row.get("prompt_tokens") or 0),
                int(row.get("completion_tokens") or 0),
                card="openai",
            )
        return total, "complete_frozen_official_price_card"

    unique_models = sorted(set(requested_models))
    if len(unique_models) == 1 and is_priced(unique_models[0], card="openai"):
        return (
            estimate_usd(
                unique_models[0],
                int(metrics.get("prompt_tokens") or 0),
                int(metrics.get("completion_tokens") or 0),
                card="openai",
            ),
            "complete_frozen_official_price_card",
        )
    if any(not is_priced(model, card="openai") for model in unique_models):
        return None, "unavailable_unpriced_model"
    return None, "unavailable_incomplete_model_telemetry"


def public_result(
    request: dict[str, Any],
    prediction: dict[str, Any],
    raw: dict[str, Any],
    log_text: str,
    return_code: int,
    requested_models: list[str],
) -> dict[str, Any]:
    mode = request["system"]
    config = request.get("system_config") or {}
    metrics = _metrics(prediction, raw)
    api_calls = int(metrics.get("api_calls") or 0)
    prompt_tokens = int(metrics.get("prompt_tokens") or 0)
    completion_tokens = int(metrics.get("completion_tokens") or 0)
    priced_cost, cost_status = _official_primary_cost(metrics, requested_models)
    checker = None
    if mode == "committee":
        checker_model = str(
            (config.get("role_models") or {}).get("inconsistency_checker")
            or config.get("default_model")
            or ""
        )
        checker = _checker_usage(log_text, checker_model)
        api_calls += int(checker["completed_calls"])
        prompt_tokens += int(checker["prompt_tokens"])
        completion_tokens += int(checker["completion_tokens"])
        if priced_cost is not None:
            priced_cost += float(checker["cost_usd"])

    if priced_cost is None:
        cost_usd = None
    elif checker and checker["calls_with_unknown_tokens"]:
        cost_usd = round(priced_cost, 6)
        cost_status = "lower_bound_checker_tokens_unavailable"
    else:
        cost_usd = round(priced_cost, 6)
        cost_status = "complete_frozen_official_price_card"

    failure_class = _failure_class(raw)
    failure_text = raw.get("execution_error")
    for stage_name in ("verifier", "resolver", "screen"):
        stage = raw.get(stage_name) or {}
        failure_text = failure_text or stage.get("execution_error")
    decision = prediction.get("terminal_decision")
    status = "completed" if decision in {"approve", "escalate", "reject"} else "failed"
    submitted_requirements = [
        {
            "origin": "success_criterion",
            "input_ref": f"SC-{index}",
            "requirement_text": text,
            "status": "not_reported_by_system",
        }
        for index, text in enumerate(request.get("success_criteria") or [], start=1)
    ] + [
        {
            "origin": "constraint",
            "input_ref": f"C{index}",
            "requirement_text": text,
            "status": "not_reported_by_system",
        }
        for index, text in enumerate(request.get("constraints") or [], start=1)
    ]
    result = {
        "schema_version": "chemtriage_interactive_result_v1",
        "status": status,
        "sample_id": "PLATFORM-GOAL-001",
        "system": {
            "mode": mode,
            "requested_models": requested_models,
            "provider": (request.get("connection") or {}).get("provider"),
            "base_url": (request.get("connection") or {}).get("base_url"),
            "configuration": config,
        },
        "terminal_decision": decision,
        "decision_basis": prediction.get("decision_basis"),
        "confidence": prediction.get("confidence"),
        "router": prediction.get("router"),
        "requirement_assessments": prediction.get("requirement_assessments") or [],
        "submitted_requirements": submitted_requirements,
        "identified_issues": prediction.get("identified_issues") or [],
        "unresolved_issues": prediction.get("unresolved_issues") or [],
        "uncertainties": prediction.get("uncertainties") or [],
        "resource_use": {
            "successful_api_calls": api_calls,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
            "elapsed_seconds": float(
                metrics.get("elapsed_seconds") or raw.get("elapsed_seconds") or 0.0
            ),
            "frozen_official_cost_usd": cost_usd,
            "cost_status": cost_status,
            "committee_checker_correction": checker,
        },
        "failure": {
            "class": failure_class or None,
            "message": _redact(failure_text) or None,
            "worker_return_code": return_code,
        },
        "execution_contract": {
            "closed_evidence_packet": True,
            "external_retrieval_allowed": False,
            "real_laboratory_execution_authorized": False,
            "api_token_returned_or_exported": False,
        },
    }
    # The public result deliberately excludes final_plan, raw_response, full
    # logs, child environment, and every credential-bearing field.
    return result


async def _execute_request_with_profiles(request: dict[str, Any]) -> dict[str, Any]:
    sample = build_platform_sample(request)
    profile_name, models = _profile_names(request)
    mode = request["system"]
    timeout = float(request.get("request_timeout_seconds") or 600.0)
    maximum_rounds = int(request.get("maximum_rounds") or 3)

    with tempfile.TemporaryDirectory(prefix="chemtriage-platform-") as directory:
        root = Path(directory)
        runtime = root / "runtime.jsonl"
        output = root / "predictions.jsonl"
        raw_dir = root / "raw"
        runtime.write_text(json.dumps(sample, ensure_ascii=False) + "\n", encoding="utf-8")
        log_buffer = io.StringIO()
        with contextlib.redirect_stdout(log_buffer), contextlib.redirect_stderr(log_buffer):
            if mode == "h3":
                return_code = await run_h3(
                    argparse.Namespace(
                        cohort="platform",
                        runtime_jsonl=runtime,
                        screen_profile="Platform-H3-Screen",
                        verifier_profile="Platform-H3-Verifier",
                        prompt_mode="obligation_router",
                        env_file=Path("/dev/null"),
                        output=output,
                        raw_dir=raw_dir,
                        sample_id=[],
                        limit=1,
                        request_timeout=timeout,
                        max_retries=0,
                        resume_existing=False,
                    )
                )
            else:
                return_code = await run_plan(
                    argparse.Namespace(
                        system=("single-agent" if mode == "single-agent" else "chemtriage"),
                        task="goal",
                        cohort="platform",
                        runtime_jsonl=runtime,
                        output=output,
                        raw_dir=raw_dir,
                        env_file=Path("/dev/null"),
                        sample_id=[],
                        limit=1,
                        temperature=0.0,
                        top_p=1.0,
                        request_timeout=timeout,
                        sample_timeout=max(timeout * maximum_rounds * 6, timeout),
                        max_retries=0,
                        max_output_tokens=12288,
                        profile=profile_name,
                        retry_transient=0,
                        rate_card="openai",
                        max_spend_usd=None,
                        resume_existing=False,
                        dry_run=False,
                        continue_on_error=True,
                    )
                )
        predictions = [
            json.loads(line)
            for line in output.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ] if output.is_file() else []
        raw_path = raw_dir / "PLATFORM-GOAL-001.json"
        raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.is_file() else {}
        prediction = predictions[0] if predictions else (raw.get("prediction") or {})
        return public_result(
            request,
            prediction,
            raw,
            log_buffer.getvalue(),
            int(return_code),
            models,
        )


async def execute_request(request: dict[str, Any]) -> dict[str, Any]:
    existing_profiles = set(PROFILES)
    try:
        return await _execute_request_with_profiles(request)
    finally:
        for name in set(PROFILES) - existing_profiles:
            PROFILES.pop(name, None)


def main() -> int:
    try:
        request = json.loads(sys.stdin.read())
        result = asyncio.run(execute_request(request))
    except Exception as error:
        result = {
            "schema_version": "chemtriage_interactive_result_v1",
            "status": "failed",
            "terminal_decision": None,
            "failure": {
                "class": "platform_worker_error",
                "message": _redact(f"{type(error).__name__}: {error}"),
            },
            "execution_contract": {
                "real_laboratory_execution_authorized": False,
                "api_token_returned_or_exported": False,
            },
        }
    print(WORKER_RESULT_PREFIX + json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
