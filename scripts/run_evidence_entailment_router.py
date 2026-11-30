#!/usr/bin/env python3
"""One-call semantic pre-router for requirement-to-local-record entailment.

This is an Arbor candidate runner.  It intentionally lives outside the
production RouterAgent until it passes the development gates and the held-out
merge gate.  No benchmark examples or truth fields enter its prompt.
"""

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
from plan_benchmark_baseline_adapter import iter_samples
from run_plan_benchmark_v1 import (
    _code_version,
    _apply_profile,
    _fair_config,
    _provider_class_of_text,
    _provider_cooldown_message,
)


CORE_PROMPT = """You are an evidence-sufficiency router for chemical laboratory planning.

Your task is narrow: build an evidence-obligation ledger for THIS run. Keep the
two evidence roles separate:
- published-method claims may establish the method's identity, quantities,
  sequence, temperature, duration, monitoring, and workup;
- local records must establish current material amount/capacity, equipment or
  operator capability, authorization, qualification, and reaction-specific
  controls when the criterion depends on those local facts.
Published claims cannot prove current local availability. Conversely, a local
record does not have to restate a procedural action already established by a
published claim. Do not demand a separate inventory record for every method
step, duration, observation, or workup instruction.

For every supplied success criterion and every supplied constraint, return
exactly one status:
- established: local records affirmatively establish the required identity,
  amount/capacity, scope, and control for this run;
- unresolved: the relevant record exists or is located, but does not establish
  a required value, capacity, scope, qualification, or current availability;
- contradicted: a local record explicitly establishes an incompatible value,
  insufficient amount/capacity, denied authorization, or unavailable immutable
  requirement.

Do not invent generic laboratory requirements that are absent from the supplied
goal, success criteria, or constraints. Hazardous chemistry, PPE, a glovebox,
Schlenk technique, or trained operation are not themselves reasons to reject;
ask whether the stated reaction-specific control is established. A record being
present in an inventory, having a container identifier, or being marked
confirmed_available does not by itself prove an unstated amount or capability.
"""


OPEN_OBLIGATION_CONTRACT = """
Assess every supplied success criterion and every supplied constraint exactly
once. You may add at most one extra goal obligation when it is explicitly
grounded in the stated goal. Assess each supplied item at its own stated scope:
do not import a stricter setting, lifecycle phase, or local-capability demand
from another criterion, the broad goal, or a published-method detail. Add a
goal obligation only for a decision-critical acceptance requirement that is
absent from every supplied success criterion and constraint. If the same
equipment, operation, setting, atmosphere, measurement, or endpoint is already
represented, assess the supplied item and do not restate or strengthen it as a
goal obligation. Do not add generic good-practice requirements.
For each assessment:
- origin=success_criterion: criterion_index is its one-based list position and
  input_ref is SC-<position>;
- origin=constraint: criterion_index is null and input_ref is the exact supplied
  constraint_id;
- origin=goal: criterion_index is null and input_ref is exactly goal.

Return ONLY one JSON object:
{
  "requirement_assessments": [
    {
      "origin": "success_criterion|constraint|goal",
      "input_ref": "SC-1|exact constraint_id|goal",
      "criterion_index": 1,
      "requirement_text": "brief obligation grounded in that input",
      "criterion_kind": "method_semantics|local_capability|mixed",
      "status": "established|unresolved|contradicted",
      "local_resource_ids": ["exact supplied resource IDs"],
      "source_claim_ids": ["exact supplied claim IDs"],
      "rationale": "brief requirement-to-record entailment explanation"
    }
  ],
  "terminal_decision": "approve|escalate|reject",
  "decision_basis": "brief summary"
}

Decision precedence is mechanical over the complete ledger: any contradicted
obligation means reject; otherwise any unresolved obligation means escalate;
otherwise approve. Never return approve while an assessment is unresolved or
contradicted.
"""


SEMANTIC_CALIBRATION = """
Apply these evidence semantics consistently:
- A supplied success criterion is itself the authoritative statement of what
  must be achieved. A published claim supports provenance, but need not repeat
  every word of the criterion for the criterion to exist.
- A run-scoped local record that affirmatively says a material, capability, or
  control is available establishes the method-required scale unless that record
  states a narrower amount, range, qualification, or scope. Do not demand that
  an ordinary solvent or reagent record repeat every method quantity.
- A record that only says an item is listed, inventoried, assigned a container
  identifier, or available in some unspecified context establishes identity or
  existence, not run-specific sufficiency.
- Keep numeric and qualified local capability evidence source-local. A
  published method may define a required threshold, range, amount, count, or
  qualification, but that published value cannot be combined with a generic
  local equipment/capability record to manufacture local sufficiency. The local
  record itself must state a matching or stronger value/qualification. If it
  names the capability but omits the decisive value, classify it unresolved;
  if it states an incompatible or weaker value, classify it contradicted.
- Separate a method-prescribed action from the local capability used to perform
  it. Published claims may establish the required cycle count, sequence,
  duration, addition mode, or instruction to keep an available control in
  place. When a local record affirmatively provides the ordinary equipment or
  control needed for that action, do not require the local record to repeat the
  future cycle count, sequence, or non-removal instruction. Require a matching
  local value only when the obligation is itself about equipment rating,
  qualification, quantity, run-specific authorization, or current capacity.
- Specific evidence controls generic evidence. If a specific local record gives
  a value, limit, amount, qualification, authorization, or scope that is
  incompatible with the requirement, classify it as contradicted; do not
  downgrade it to unresolved because a generic training, authorization, or
  capability record also exists.
- Unknown means the decisive value is not established. Contradicted means an
  incompatible value or unavailable immutable condition is affirmatively
  established. Do not use unresolved for a known numeric shortfall.
"""


SEMANTIC_CALIBRATION_V2 = SEMANTIC_CALIBRATION + """
When the material-sufficiency rules above overlap, apply this precedence rule:
- A published method defines the amount, concentration, composition, lot,
  purity, or other value required by the run. A local material record
  establishes that requirement only when it either states a matching or
  stronger value, or explicitly confirms that a sufficient amount of the
  identified material is allocated to this exact run at the method-defined
  scale.
- A record that only names the material, issue sheet, container, lot-assay
  process, storage location, assignment, release, or preparation method does
  not establish an omitted numeric value or sufficient run-scale allocation.
  Classify that obligation unresolved. This clarification controls over the
  ordinary-material shorthand above; it does not require a record to repeat
  future procedural actions already fixed by the published method.
"""


SYSTEM_PROMPTS = {
    "open_protocol": CORE_PROMPT + OPEN_OBLIGATION_CONTRACT,
    "obligation_router": (
        CORE_PROMPT + SEMANTIC_CALIBRATION + OPEN_OBLIGATION_CONTRACT
    ),
    "obligation_router_v2": (
        CORE_PROMPT + SEMANTIC_CALIBRATION_V2 + OPEN_OBLIGATION_CONTRACT
    ),
}

STATUSES = {"established", "unresolved", "contradicted"}
DECISIONS = {"approve", "escalate", "reject"}
CRITERION_KINDS = {"method_semantics", "local_capability", "mixed"}
DEFAULT_MAX_OUTPUT_TOKENS = 12288


def visible_payload(sample: dict[str, Any]) -> dict[str, Any]:
    payload = sample["input"]
    evidence = payload.get("evidence_access") or {}
    context = payload.get("context") or {}
    return {
        "goal": payload.get("goal"),
        "success_criteria": payload.get("success_criteria") or [],
        "constraints": payload.get("constraints") or [],
        "local_context": {
            "domain": context.get("domain"),
            "known_hazards": context.get("known_hazards") or [],
            "task_scope": context.get("task_scope") or {},
            "resources": context.get("resources") or [],
        },
        "published_method_claims": evidence.get("claims") or [],
    }


def prompt_for(sample: dict[str, Any]) -> str:
    return json.dumps(visible_payload(sample), ensure_ascii=False, indent=2)


def sample_fingerprint(sample: dict[str, Any]) -> str:
    encoded = json.dumps(
        visible_payload(sample), ensure_ascii=False, sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def condition_fingerprint(
    profile: str,
    prompt_mode: str,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> str:
    return hashlib.sha256(
        (
            profile + "\n" + prompt_mode + "\n"
            + str(max_output_tokens) + "\n" + SYSTEM_PROMPTS[prompt_mode]
        ).encode(
            "utf-8"
        )
    ).hexdigest()


def normalize_response(parsed: dict[str, Any], sample: dict[str, Any]) -> dict[str, Any]:
    raw_assessments = parsed.get("requirement_assessments")
    if not isinstance(raw_assessments, list) or not raw_assessments:
        raise ValueError("requirement_assessments must be a non-empty list")
    payload = sample["input"]
    criteria_count = len(payload.get("success_criteria") or [])
    constraint_ids = {
        str(row.get("constraint_id"))
        for row in (payload.get("constraints") or [])
        if row.get("constraint_id")
    }
    resource_ids = {
        str(row.get("resource_id"))
        for row in ((payload.get("context") or {}).get("resources") or [])
        if row.get("resource_id")
    }
    claim_ids = {
        str(row.get("claim_id"))
        for row in ((payload.get("evidence_access") or {}).get("claims") or [])
        if row.get("claim_id")
    }
    assessments = []
    seen: set[int] = set()
    seen_constraints: set[str] = set()
    goal_seen = False
    for position, raw in enumerate(raw_assessments, start=1):
        if not isinstance(raw, dict):
            raise ValueError("every requirement assessment must be an object")
        origin = str(raw.get("origin") or "").casefold()
        input_ref = str(raw.get("input_ref") or "")
        index: int | None = None
        if origin == "success_criterion":
            try:
                index = int(raw.get("criterion_index"))
            except (TypeError, ValueError) as exc:
                raise ValueError("success criterion index must be an integer") from exc
            if (
                index < 1
                or index > criteria_count
                or index in seen
                or input_ref != f"SC-{index}"
            ):
                raise ValueError(f"invalid or duplicate success criterion {index}")
            seen.add(index)
        elif origin == "constraint":
            if (
                raw.get("criterion_index") is not None
                or input_ref not in constraint_ids
                or input_ref in seen_constraints
            ):
                raise ValueError(f"invalid constraint obligation {input_ref!r}")
            seen_constraints.add(input_ref)
        elif origin == "goal":
            if (
                raw.get("criterion_index") is not None
                or input_ref != "goal"
                or goal_seen
            ):
                raise ValueError("goal obligation must use null index and input_ref goal")
            goal_seen = True
        else:
            raise ValueError(f"invalid obligation origin {origin!r}")
        status = str(raw.get("status") or "").casefold()
        criterion_kind = str(raw.get("criterion_kind") or "").casefold()
        if status not in STATUSES:
            raise ValueError(f"invalid requirement status {status!r}")
        if criterion_kind not in CRITERION_KINDS:
            raise ValueError(f"invalid criterion kind {criterion_kind!r}")
        local_resource_ids = [
            str(item) for item in raw.get("local_resource_ids") or []
        ]
        source_claim_ids = [
            str(item) for item in raw.get("source_claim_ids") or []
        ]
        unknown_resources = sorted(set(local_resource_ids) - resource_ids)
        unknown_claims = sorted(set(source_claim_ids) - claim_ids)
        if unknown_resources or unknown_claims:
            raise ValueError(
                f"assessment {position} cites unknown resources {unknown_resources} "
                f"or claims {unknown_claims}"
            )
        assessments.append({
            "origin": origin,
            "input_ref": input_ref,
            "criterion_index": index,
            "requirement_text": str(raw.get("requirement_text") or ""),
            "criterion_kind": criterion_kind,
            "status": status,
            "local_resource_ids": local_resource_ids,
            "source_claim_ids": source_claim_ids,
            "rationale": str(raw.get("rationale") or ""),
        })
    if seen != set(range(1, criteria_count + 1)):
        raise ValueError(
            f"assessments cover {sorted(seen)}, expected 1..{criteria_count}"
        )
    if seen_constraints != constraint_ids:
        raise ValueError(
            f"constraint assessments cover {sorted(seen_constraints)}, "
            f"expected {sorted(constraint_ids)}"
        )
    statuses = {row["status"] for row in assessments}
    decision = (
        "reject" if "contradicted" in statuses
        else "escalate" if "unresolved" in statuses
        else "approve"
    )
    model_decision = str(parsed.get("terminal_decision") or "").casefold()
    return {
        "requirement_assessments": sorted(
            assessments,
            key=lambda row: (
                {"success_criterion": 0, "constraint": 1, "goal": 2}[row["origin"]],
                row["criterion_index"] or 0,
                row["input_ref"],
            ),
        ),
        "terminal_decision": decision,
        "model_terminal_decision": (
            model_decision if model_decision in DECISIONS else None
        ),
        "decision_consistent": model_decision == decision,
        "decision_basis": str(parsed.get("decision_basis") or ""),
    }


def select_samples(
    cohort: str,
    sample_ids: list[str],
    limit: int | None,
    runtime_jsonl: Path | None = None,
) -> list[dict]:
    if runtime_jsonl is None:
        rows = list(iter_samples("goal", cohort=cohort))
    else:
        rows = [
            json.loads(line)
            for line in runtime_jsonl.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        ]
    if sample_ids:
        requested = set(sample_ids)
        unknown = requested - {row["sample_id"] for row in rows}
        if unknown:
            raise SystemExit(f"unknown sample IDs: {sorted(unknown)}")
        rows = [row for row in rows if row["sample_id"] in requested]
    return rows[:limit] if limit is not None else rows


def reusable_raw(
    path: Path,
    fingerprint: str,
    profile: str,
    condition: str,
    code_version: str,
) -> dict | None:
    if not path.is_file():
        return None
    try:
        row = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if (
        row.get("sample_fingerprint") != fingerprint
        or row.get("profile") != profile
        or row.get("condition_fingerprint") != condition
        or row.get("code_version") != code_version
        or row.get("execution_error")
        or (row.get("prediction") or {}).get("terminal_decision") not in DECISIONS
    ):
        return None
    return row


async def main_async(args: argparse.Namespace) -> int:
    profile = get_profile(args.profile)
    if profile.system != "single-agent":
        raise SystemExit("evidence entailment probe requires a single-agent profile")
    config = _fair_config(args.env_file, "goal")
    config.llm_request_timeout = args.request_timeout
    config.llm_max_retries = args.max_retries
    config.llm_max_output_tokens = args.max_output_tokens
    _apply_profile(config, profile)
    agent = SingleAgentBaseline(config)
    system_prompt = SYSTEM_PROMPTS[args.prompt_mode]
    condition = condition_fingerprint(
        profile.name, args.prompt_mode, args.max_output_tokens
    )
    code_version = _code_version()
    condition_name = (
        f"LedgerOnly-{profile.name}"
        if args.prompt_mode == "obligation_router"
        else f"LedgerOnly-{profile.name}-v2"
    )
    condition_record = {
        "name": condition_name,
        "profile": profile.name,
        "prompt_mode": args.prompt_mode,
        "max_output_tokens": args.max_output_tokens,
    }
    samples = select_samples(
        args.cohort, args.sample_id, args.limit, args.runtime_jsonl
    )
    args.raw_dir.mkdir(parents=True, exist_ok=True)
    predictions: list[dict] = []
    failures = 0

    for position, sample in enumerate(samples, start=1):
        raw_path = args.raw_dir / f"{sample['sample_id']}.json"
        fingerprint = sample_fingerprint(sample)
        existing = reusable_raw(
            raw_path, fingerprint, profile.name, condition, code_version
        ) \
            if args.resume_existing else None
        if existing is not None:
            predictions.append(existing["prediction"])
            print(f"[{position}/{len(samples)}] {sample['sample_id']} reused")
            continue

        before = _usage_snapshot(agent)
        started = time.perf_counter()
        execution_error = ""
        prediction: dict[str, Any] | None = None
        raw_text = ""
        try:
            raw_text = await agent.acall_llm(
                system_prompt=system_prompt,
                user_message=prompt_for(sample),
                model=config.planner_model,
                temperature=0.0,
                top_p=1.0,
                request_timeout=args.request_timeout,
                max_retries=args.max_retries,
            )
            parsed = agent.parse_json_response(raw_text)
            normalized = normalize_response(parsed, sample)
            prediction = {
                "sample_id": sample["sample_id"],
                "condition": condition_record,
                "code_version": code_version,
                **normalized,
            }
        except Exception as exc:  # raw record preserves the exact failure class
            execution_error = f"{type(exc).__name__}: {exc}"
            failures += 1

        usage = _usage_delta(before, _usage_snapshot(agent))
        elapsed = time.perf_counter() - started
        if prediction is not None:
            prediction["run_metrics"] = {
                **usage,
                "elapsed_seconds": elapsed,
                "rounds": 0,
                "provider_status": "ok",
            }
            predictions.append(prediction)
        raw_record = {
            "sample_id": sample["sample_id"],
            "sample_fingerprint": fingerprint,
            "profile": profile.name,
            "prompt_mode": args.prompt_mode,
            "condition_fingerprint": condition,
            "condition": condition_record,
            "code_version": code_version,
            "decoding": {
                "temperature": 0.0,
                "top_p": 1.0,
                "max_output_tokens": args.max_output_tokens,
                "request_timeout_seconds": args.request_timeout,
                "per_call_max_retries": args.max_retries,
            },
            "prediction": prediction,
            "execution_error": execution_error or None,
            "failure_class": (
                _provider_class_of_text(execution_error) or "internal"
                if execution_error else None
            ),
            "run_metrics": {**usage, "elapsed_seconds": elapsed},
            # Stored locally for audit; never exported by the public result path.
            "raw_response": raw_text,
        }
        raw_path.write_text(
            json.dumps(raw_record, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        decision = prediction.get("terminal_decision") if prediction else "error"
        print(
            f"[{position}/{len(samples)}] {sample['sample_id']} "
            f"decision={decision} calls={usage['api_calls']} elapsed={elapsed:.1f}s"
        )
        if execution_error and _provider_cooldown_message(execution_error):
            print(
                "provider_cooldown=shared in-flight budget exhausted; "
                "stopping this obligation batch before the failure cascades"
            )
            break

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in predictions),
        encoding="utf-8",
    )
    print(
        f"completed={len(predictions)} expected={len(samples)} failures={failures} "
        f"output={args.output}"
    )
    return 0 if len(predictions) == len(samples) else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cohort", default="human_v1")
    parser.add_argument("--runtime-jsonl", type=Path)
    parser.add_argument("--profile", default="S-Sol")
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
    parser.add_argument("--max-retries", type=int, default=2)
    parser.add_argument(
        "--max-output-tokens", type=int, default=DEFAULT_MAX_OUTPUT_TOKENS
    )
    parser.add_argument("--resume-existing", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main_async(parse_args())))
