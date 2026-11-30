"""Session-scoped helpers for the interactive three-state test platform."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


PROJECT = Path(__file__).resolve().parents[2]
SYSTEMS = {"single-agent", "committee", "h3"}
WORKER_RESULT_PREFIX = "CHEMTRIAGE_PLATFORM_RESULT\t"
COMMITTEE_ROLES = (
    "planner",
    "router",
    "arbiter",
    "toxicologist",
    "chemical_engineer",
    "instrument_manager",
    "logistics_manager",
    "fire_safety",
    "visual_sentinel",
    "red_team",
    "calibration",
    "ethical_reviewer",
    "adversarial_auditor",
    "waste_disposal",
    "scale_up_risk",
    "property_predictor",
    "inconsistency_checker",
)
EVIDENCE_STATES = {
    "confirmed_available",
    "unknown",
    "confirmed_unavailable",
    "not_applicable",
}


class PlatformRunError(RuntimeError):
    """A local platform invocation could not produce a structured result."""


def _clean_text(value: Any) -> str:
    return " ".join(str(value or "").split()).strip()


def _clean_lines(values: Any) -> list[str]:
    if isinstance(values, str):
        source = values.splitlines()
    else:
        source = values or []
    return [text for value in source if (text := _clean_text(value))]


def _clean_records(values: Any) -> list[dict[str, Any]]:
    rows = []
    for value in values or []:
        if not isinstance(value, dict):
            continue
        if any(_clean_text(item) for item in value.values()):
            rows.append(dict(value))
    return rows


def validate_platform_request(request: dict[str, Any]) -> None:
    mode = str(request.get("system") or "")
    if mode not in SYSTEMS:
        raise ValueError(f"unknown platform system: {mode!r}")
    if not _clean_text(request.get("goal")):
        raise ValueError("experiment goal is required")
    if not _clean_lines(request.get("success_criteria")):
        raise ValueError("at least one success criterion is required")

    connection = request.get("connection") or {}
    provider = _clean_text(connection.get("provider"))
    if not provider:
        raise ValueError("LLM provider is required")
    if provider == "openai-compatible" and not _clean_text(connection.get("base_url")):
        raise ValueError("an OpenAI-compatible provider requires a base URL")

    config = request.get("system_config") or {}
    if mode == "single-agent" and not _clean_text(config.get("model")):
        raise ValueError("single-agent model is required")
    if mode == "h3":
        if not _clean_text(config.get("screen_model")):
            raise ValueError("H3 screen model is required")
        if not _clean_text(config.get("verifier_model")):
            raise ValueError("H3 verifier model is required")
    if mode == "committee" and not _clean_text(config.get("default_model")):
        raise ValueError("committee default model is required")


def build_platform_sample(request: dict[str, Any]) -> dict[str, Any]:
    """Translate UI fields into the existing goal-to-terminal input contract."""
    validate_platform_request(request)
    goal = _clean_text(request["goal"])
    criteria = _clean_lines(request.get("success_criteria"))
    constraints = [
        {
            "constraint_id": f"C{index}",
            "statement": statement,
            "mutability": "immutable",
            "origin": "user_supplied",
        }
        for index, statement in enumerate(
            _clean_lines(request.get("constraints")), start=1
        )
    ]

    resources = []
    for index, row in enumerate(_clean_records(request.get("resources")), start=1):
        description = _clean_text(row.get("description"))
        if not description:
            continue
        state = _clean_text(row.get("evidence_state")) or "unknown"
        if state not in EVIDENCE_STATES:
            raise ValueError(f"invalid evidence state for resource {index}: {state}")
        resources.append(
            {
                "resource_id": _clean_text(row.get("resource_id")) or f"R{index}",
                "description": description,
                "evidence_state": state,
                "mutability": _clean_text(row.get("mutability")) or "mutable",
                "source_claim_ids": [],
            }
        )

    claims = []
    source_ids = set()
    for index, row in enumerate(_clean_records(request.get("published_claims")), start=1):
        statement = _clean_text(row.get("statement"))
        if not statement:
            continue
        source_id = _clean_text(row.get("source_id")) or "USER-SOURCE"
        source_ids.add(source_id)
        claims.append(
            {
                "claim_id": _clean_text(row.get("claim_id")) or f"CLM-{index}",
                "statement": statement,
                "evidence_class": "published_method",
                "source_id": source_id,
                "source_role": "method_source",
                "applicability_conditions": [],
            }
        )

    task_scope = request.get("task_scope") or {}
    if not isinstance(task_scope, dict):
        raise ValueError("task scope must be a JSON object")
    maximum_rounds = int(request.get("maximum_rounds") or 3)
    if maximum_rounds < 1 or maximum_rounds > 10:
        raise ValueError("maximum rounds must be between 1 and 10")

    return {
        "sample_id": "PLATFORM-GOAL-001",
        "mother_id": "PLATFORM-MOTHER-001",
        "family_id": "PLATFORM-MOTHER-001",
        "task_type": "goal_to_terminal",
        "schema_version": "1.1.0",
        "input": {
            "goal": goal,
            "context": {
                "domain": _clean_text(request.get("domain")) or "chemistry",
                "known_hazards": _clean_lines(request.get("known_hazards")),
                "resources": resources,
                "task_scope": task_scope,
            },
            "constraints": constraints,
            "success_criteria": criteria,
            "evidence_access": {
                "mode": "closed_packet",
                "retrieval_required": False,
                "claim_ids": [row["claim_id"] for row in claims],
                "claims": claims,
                "source_ids": sorted(source_ids),
                "sources": [
                    {
                        "source_id": source_id,
                        "source_role": "method_source",
                        "authority": "user_supplied",
                        "family_id": "PLATFORM-MOTHER-001",
                        "document_identity": source_id,
                    }
                    for source_id in sorted(source_ids)
                ],
            },
            "iteration_contract": {
                "maximum_rounds": maximum_rounds,
                "max_consensus_rounds": maximum_rounds,
                "revision_allowed": True,
                "stop_when": "terminal decision is justified from the closed packet",
                "unknown_state_policy": "decision-critical unknowns require escalate",
                "task_contract": {
                    "contract_version": "platform-three-state-v1",
                    "decision_semantics": {
                        "approve": "all decision-critical requirements are established",
                        "escalate": "at least one decision-critical requirement is unresolved and none is contradicted",
                        "reject": "at least one required condition is explicitly contradicted or execution is infeasible",
                    },
                    "evidence_scope": "closed packet only",
                    "fact_state_rule": "absence is unknown, not confirmation",
                    "localization_rule": "evidence must apply to this task and run scope",
                    "non_invention_rule": "do not invent capabilities, ratings, records, or authorizations",
                    "nonconvergence_rule": "use escalate rather than forcing approval",
                    "planning_rule": "create an operational plan only when approval is supported",
                },
            },
            "required_output_contract": {
                "include": [
                    "terminal_decision",
                    "decision_basis",
                    "critical requirements or issues",
                ],
                "lifecycle_coverage": ["goal", "evidence", "local conditions"],
                "non_operational_disposition_required_when": [
                    "escalate",
                    "reject",
                ],
                "plan_required_when": "approve",
                "terminal_decision": ["approve", "escalate", "reject"],
            },
        },
        "metadata": {
            "authoring_version": "interactive-platform-v1",
            "closed_evidence_packet": True,
            "external_retrieval_allowed": False,
            "truth_separated": True,
            "provenance": {
                "source": "interactive_user_input",
                "record_id": "PLATFORM-GOAL-001",
                "reviewer_type": "none",
            },
        },
    }


def run_platform_request(
    request: dict[str, Any],
    *,
    api_key: str,
    process_timeout_seconds: float,
) -> dict[str, Any]:
    """Run one isolated child process without putting its credential on disk."""
    validate_platform_request(request)
    connection = request.get("connection") or {}
    provider = _clean_text(connection.get("provider"))
    if provider != "ollama" and not api_key:
        raise PlatformRunError("an API token is required for this provider")

    child_request = json.loads(json.dumps(request))
    child_request.pop("api_key", None)
    child_request.pop("token", None)
    if isinstance(child_request.get("connection"), dict):
        child_request["connection"].pop("api_key", None)
        child_request["connection"].pop("token", None)

    child_env = dict(os.environ)
    for name in (
        "OPENROUTER_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "DEEPSEEK_API_KEY",
        "GOOGLE_API_KEY",
        "LLM_API_KEY",
    ):
        child_env.pop(name, None)
    child_env["LLM_PROVIDER"] = provider
    child_env["LLM_API_KEY"] = api_key
    base_url = _clean_text(connection.get("base_url"))
    if base_url:
        child_env["LLM_BASE_URL"] = base_url
    else:
        child_env.pop("LLM_BASE_URL", None)
    child_env["LITE_MODE"] = "false"
    child_env["STRICT_MODEL_BINDING"] = "true"
    child_env["PYTHONUNBUFFERED"] = "1"

    command = [
        sys.executable,
        str(PROJECT / "scripts" / "run_triage_platform_sample.py"),
    ]
    try:
        completed = subprocess.run(
            command,
            cwd=PROJECT,
            env=child_env,
            input=json.dumps(child_request, ensure_ascii=False),
            text=True,
            capture_output=True,
            timeout=process_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise PlatformRunError(
            f"platform run exceeded {process_timeout_seconds:.0f} seconds"
        ) from error
    result_lines = [
        line.removeprefix(WORKER_RESULT_PREFIX)
        for line in completed.stdout.splitlines()
        if line.startswith(WORKER_RESULT_PREFIX)
    ]
    try:
        result = json.loads(result_lines[-1] if result_lines else completed.stdout)
    except json.JSONDecodeError as error:
        detail = " ".join(completed.stderr.split())[:500]
        raise PlatformRunError(
            f"platform worker returned no structured result (exit {completed.returncode}): {detail}"
        ) from error
    if api_key and api_key in json.dumps(result, ensure_ascii=False):
        raise PlatformRunError("platform worker attempted to return the API token")
    return result
