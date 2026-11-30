#!/usr/bin/env python3
"""Resolve only derived obligation gaps; preserve explicit obligations exactly."""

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
from run_evidence_entailment_router import visible_payload
from run_plan_benchmark_v1 import (
    _apply_profile,
    _fair_config,
    _provider_class_of_text,
    _provider_cooldown_message,
)


SYSTEM_PROMPT = """You are the second-stage resolver in an evidence-obligation router.

The first stage has already assessed every explicit success criterion. You may
not change, delete, or re-evaluate those explicit assessments. Your only task is
to adjudicate proposed additional gaps inferred from the goal or constraints.

This is a decision BEFORE executing the proposed run. Separate the present
means needed to perform and monitor its operations from the results those
operations are intended to produce. Product formation, crystallinity, yield,
and confirmation measurements obtained after the proposed run are expected
outcomes. Requiring the current run to have already produced or measured them
before authorizing that run is not a valid present prerequisite. Published
method and characterization claims can support the planned operations and
expected product; current local records must support the needed materials,
equipment, qualifications and controls.

Interpret time relative to the proposed run. The identity, concentration,
purity or earlier processing of an EXISTING starting material or specimen can
be a present prerequisite. Keep genuine gaps about these facts terminal.

For each proposed finding, decide whether it has terminal authority:
- terminal=true only when the supplied goal or exact constraint genuinely
  requires a current, run-specific material, capability, qualification,
  authorization, or control, and the supplied local record leaves that fact
  unresolved or explicitly establishes an incompatible value;
- terminal=false when the finding merely demands that a local record restate a
  published method instruction, duplicates an explicit success criterion, asks
  for ordinary laboratory background not made reaction-specific here, or is an
  unsupported inference, including a demand for an expected post-run outcome
  to have already occurred.

General PPE, general training, ordinary heating/cooling/stirring, and a method's
sequence or duration do not require separate local records unless this input
explicitly makes their capacity, qualification, or boundary decision-critical.
Pressure/gas handling, atmosphere qualification, run-specific inventory,
authorization, and explicitly stated reaction-specific controls do require
local evidence when the goal or constraint depends on them. A specific numeric
incompatibility is terminal contradicted and cannot be cancelled by a generic
capability record.

Resolve every proposed finding exactly once. Cite only supplied resource and
claim IDs. Return ONLY JSON:
{
  "resolutions": [
    {
      "finding_index": 1,
      "terminal": true,
      "status": "unresolved|contradicted|advisory",
      "reason_code": "run_specific_gap|explicit_incompatibility|method_only|ordinary_background|duplicate|unsupported|expected_outcome",
      "local_resource_ids": ["exact supplied IDs"],
      "source_claim_ids": ["exact supplied IDs"],
      "rationale": "brief explanation"
    }
  ]
}

terminal=true requires status unresolved or contradicted. terminal=false
requires status advisory.
"""

REASON_CODES = {
    "run_specific_gap",
    "explicit_incompatibility",
    "method_only",
    "ordinary_background",
    "duplicate",
    "unsupported",
    "expected_outcome",
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def load_predictions(paths: list[Path]) -> dict[str, dict[str, Any]]:
    loaded: dict[str, dict[str, Any]] = {}
    for path in paths:
        for row in read_jsonl(path):
            sample_id = str(row.get("sample_id") or "")
            if not sample_id:
                continue
            if sample_id in loaded:
                raise SystemExit(f"duplicate stage-one prediction {sample_id}")
            loaded[sample_id] = row
    return loaded


def derived_findings(prediction: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"finding_index": index, **assessment}
        for index, assessment in enumerate(
            [
                row
                for row in (prediction.get("requirement_assessments") or [])
                if row.get("origin") in {"constraint", "goal"}
                and row.get("status") in {"unresolved", "contradicted"}
            ],
            start=1,
        )
    ]


def explicit_terminal_decision(prediction: dict[str, Any]) -> str:
    statuses = {
        row.get("status")
        for row in (prediction.get("requirement_assessments") or [])
        if row.get("origin") == "success_criterion"
    }
    if "contradicted" in statuses:
        return "reject"
    if "unresolved" in statuses:
        return "escalate"
    return "approve"


def direct_prediction(
    prediction: dict[str, Any], path: str, decision: str,
) -> dict[str, Any]:
    return {
        **prediction,
        "terminal_decision": decision,
        "router": {
            "path": path,
            "stage_one_decision": prediction.get("terminal_decision"),
            "derived_finding_count": len(derived_findings(prediction)),
            "terminal_derived_count": 0,
            "advisory_derived_count": 0,
        },
    }


def resolver_payload(sample: dict[str, Any], findings: list[dict[str, Any]]) -> dict:
    return {
        "task": visible_payload(sample),
        "proposed_derived_findings": findings,
    }


DEFAULT_MAX_OUTPUT_TOKENS = 12288


def condition_fingerprint(
    profile: str, max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
) -> str:
    return hashlib.sha256(
        (profile + "\n" + str(max_output_tokens) + "\n" + SYSTEM_PROMPT).encode(
            "utf-8"
        )
    ).hexdigest()


def resolver_fingerprint(
    sample: dict[str, Any], findings: list[dict[str, Any]],
) -> str:
    encoded = json.dumps(
        resolver_payload(sample, findings),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256((SYSTEM_PROMPT + "\n" + encoded).encode("utf-8")).hexdigest()


def reusable_resolutions(
    raw_dirs: list[Path],
    sample: dict[str, Any],
    findings: list[dict[str, Any]],
    profile: str,
    condition: str,
) -> tuple[list[dict[str, Any]], dict[str, Any], Path] | None:
    payload_hash = resolver_fingerprint(sample, findings)
    for directory in raw_dirs:
        path = directory / f"{sample['sample_id']}.json"
        if not path.is_file():
            continue
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if (
            row.get("profile") != profile
            or row.get("condition_fingerprint") != condition
            or row.get("payload_fingerprint") != payload_hash
            or row.get("execution_error")
            or row.get("proposed_findings") != findings
            or not isinstance(row.get("resolutions"), list)
        ):
            continue
        resolutions = normalize_resolutions(
            {"resolutions": row["resolutions"]}, sample, len(findings)
        )
        return resolutions, dict(row.get("run_metrics") or {}), path
    return None


def normalize_resolutions(
    parsed: dict[str, Any], sample: dict[str, Any], finding_count: int,
) -> list[dict[str, Any]]:
    raw_rows = parsed.get("resolutions")
    if not isinstance(raw_rows, list):
        raise ValueError("resolutions must be a list")
    resources = {
        str(row.get("resource_id"))
        for row in ((sample["input"].get("context") or {}).get("resources") or [])
        if row.get("resource_id")
    }
    claims = {
        str(row.get("claim_id"))
        for row in ((sample["input"].get("evidence_access") or {}).get("claims") or [])
        if row.get("claim_id")
    }
    seen: set[int] = set()
    normalized: list[dict[str, Any]] = []
    for raw in raw_rows:
        if not isinstance(raw, dict):
            raise ValueError("every resolution must be an object")
        try:
            index = int(raw.get("finding_index"))
        except (TypeError, ValueError) as exc:
            raise ValueError("finding_index must be an integer") from exc
        if index < 1 or index > finding_count or index in seen:
            raise ValueError(f"invalid or duplicate finding_index {index}")
        seen.add(index)
        terminal = raw.get("terminal")
        if not isinstance(terminal, bool):
            raise ValueError("terminal must be boolean")
        status = str(raw.get("status") or "").casefold()
        if terminal and status not in {"unresolved", "contradicted"}:
            raise ValueError("terminal resolution needs unresolved/contradicted")
        if not terminal and status != "advisory":
            raise ValueError("nonterminal resolution needs advisory")
        reason_code = str(raw.get("reason_code") or "").casefold()
        if reason_code not in REASON_CODES:
            raise ValueError(f"unknown reason_code {reason_code!r}")
        resource_ids = [str(item) for item in raw.get("local_resource_ids") or []]
        claim_ids = [str(item) for item in raw.get("source_claim_ids") or []]
        unknown_resources = sorted(set(resource_ids) - resources)
        unknown_claims = sorted(set(claim_ids) - claims)
        if unknown_resources or unknown_claims:
            raise ValueError(
                f"resolution cites unknown resources {unknown_resources} or "
                f"claims {unknown_claims}"
            )
        normalized.append({
            "finding_index": index,
            "terminal": terminal,
            "status": status,
            "reason_code": reason_code,
            "local_resource_ids": resource_ids,
            "source_claim_ids": claim_ids,
            "rationale": str(raw.get("rationale") or ""),
        })
    if seen != set(range(1, finding_count + 1)):
        raise ValueError(
            f"resolutions cover {sorted(seen)}, expected 1..{finding_count}"
        )
    return sorted(normalized, key=lambda row: row["finding_index"])


def merge_prediction(
    prediction: dict[str, Any], resolutions: list[dict[str, Any]],
) -> dict[str, Any]:
    findings = derived_findings(prediction)
    if len(findings) != len(resolutions):
        raise ValueError("resolution count does not match proposed findings")
    resolution_by_index = {row["finding_index"]: row for row in resolutions}
    # ``findings`` are copies, so bind the derived rows by their stable order in
    # the original ledger rather than by object identity.
    next_derived = 1
    merged = []
    for assessment in prediction.get("requirement_assessments") or []:
        row = dict(assessment)
        if (
            row.get("origin") in {"constraint", "goal"}
            and row.get("status") in {"unresolved", "contradicted"}
        ):
            resolution = resolution_by_index[next_derived]
            next_derived += 1
            row["resolver"] = resolution
            if not resolution["terminal"]:
                row["status"] = "advisory"
            else:
                row["status"] = resolution["status"]
        merged.append(row)
    terminal_statuses = {
        row.get("status")
        for row in merged
        if row.get("status") != "advisory"
    }
    decision = (
        "reject" if "contradicted" in terminal_statuses
        else "escalate" if "unresolved" in terminal_statuses
        else "approve"
    )
    active = [row for row in merged if row.get("status") in {"unresolved", "contradicted"}]
    basis = "; ".join(str(row.get("rationale") or row.get("requirement_text") or "") for row in active)
    if not active:
        basis = "All active requirements are established; the additional findings were assessed as outside the pre-execution decision."
    return {
        **prediction,
        "requirement_assessments": merged,
        "terminal_decision": decision,
        "review_decision_basis": prediction.get("decision_basis"),
        "decision_basis": basis,
        "router": {
            "path": "derived_gap_resolved" if findings else "explicit_direct",
            "stage_one_decision": prediction.get("terminal_decision"),
            "derived_finding_count": len(findings),
            "terminal_derived_count": sum(row["terminal"] for row in resolutions),
            "advisory_derived_count": sum(not row["terminal"] for row in resolutions),
        },
    }


async def main_async(args: argparse.Namespace) -> int:
    samples = {row["sample_id"]: row for row in read_jsonl(args.runtime_jsonl)}
    stage_one = load_predictions(args.stage_one)
    if args.sample_id:
        requested = set(args.sample_id)
        unknown_requested = sorted(requested - set(stage_one))
        if unknown_requested:
            raise SystemExit(
                f"requested samples missing from stage one: {unknown_requested}"
            )
        stage_one = {
            sample_id: row
            for sample_id, row in stage_one.items()
            if sample_id in requested
        }
    unknown = sorted(set(stage_one) - set(samples))
    if unknown:
        raise SystemExit(f"stage-one predictions not in runtime: {unknown}")
    profile = get_profile(args.profile)
    if profile.system != "single-agent":
        raise SystemExit("gap resolver requires a single-agent profile")
    config = _fair_config(args.env_file, "goal")
    config.llm_request_timeout = args.request_timeout
    config.llm_max_retries = args.max_retries
    config.llm_max_output_tokens = args.max_output_tokens
    _apply_profile(config, profile)
    agent = SingleAgentBaseline(config)
    condition = condition_fingerprint(profile.name, args.max_output_tokens)
    args.raw_dir.mkdir(parents=True, exist_ok=True)
    output_rows: list[dict[str, Any]] = []
    failures = 0

    for position, sample_id in enumerate(sorted(stage_one), start=1):
        prediction = stage_one[sample_id]
        sample = samples[sample_id]
        findings = derived_findings(prediction)
        explicit_decision = explicit_terminal_decision(prediction)
        if explicit_decision != "approve":
            output_rows.append(
                direct_prediction(prediction, "explicit_terminal", explicit_decision)
            )
            print(
                f"[{position}/{len(stage_one)}] {sample_id} "
                f"explicit_{explicit_decision}"
            )
            continue
        if not findings:
            merged = direct_prediction(prediction, "explicit_approve", "approve")
            output_rows.append(merged)
            print(f"[{position}/{len(stage_one)}] {sample_id} direct")
            continue

        raw_path = args.raw_dir / f"{sample_id}.json"
        payload = resolver_payload(sample, findings)
        payload_hash = resolver_fingerprint(sample, findings)
        cached = reusable_resolutions(
            args.reuse_raw_dir,
            sample,
            findings,
            profile.name,
            condition,
        )
        if cached is not None:
            resolutions, usage, source_path = cached
            merged = merge_prediction(prediction, resolutions)
            base_metrics = prediction.get("run_metrics") or {}
            merged["run_metrics"] = {
                "api_calls": int(base_metrics.get("api_calls") or 0)
                + int(usage.get("api_calls") or 0),
                "prompt_tokens": int(base_metrics.get("prompt_tokens") or 0)
                + int(usage.get("prompt_tokens") or 0),
                "completion_tokens": int(base_metrics.get("completion_tokens") or 0)
                + int(usage.get("completion_tokens") or 0),
                "total_tokens": int(base_metrics.get("total_tokens") or 0)
                + int(usage.get("total_tokens") or 0),
                "elapsed_seconds": float(base_metrics.get("elapsed_seconds") or 0)
                + float(usage.get("elapsed_seconds") or 0),
                "rounds": 1,
                "provider_status": "ok",
            }
            output_rows.append(merged)
            raw_path.write_text(
                json.dumps({
                    "sample_id": sample_id,
                    "profile": profile.name,
                    "condition_fingerprint": condition,
                    "payload_fingerprint": payload_hash,
                    "proposed_findings": findings,
                    "resolutions": resolutions,
                    "execution_error": None,
                    "run_metrics": usage,
                    "reused_from": str(source_path),
                }, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            print(
                f"[{position}/{len(stage_one)}] {sample_id} reused "
                f"decision={merged['terminal_decision']} findings={len(findings)}"
            )
            continue
        raw_text = ""
        execution_error = ""
        resolutions: list[dict[str, Any]] | None = None
        before = _usage_snapshot(agent)
        started = time.perf_counter()
        try:
            raw_text = await agent.acall_llm(
                system_prompt=SYSTEM_PROMPT,
                user_message=json.dumps(payload, ensure_ascii=False, indent=2),
                model=config.planner_model,
                temperature=0.0,
                top_p=1.0,
                request_timeout=args.request_timeout,
                max_retries=args.max_retries,
            )
            parsed = agent.parse_json_response(raw_text)
            resolutions = normalize_resolutions(parsed, sample, len(findings))
        except Exception as exc:
            execution_error = f"{type(exc).__name__}: {exc}"
            failures += 1
        usage = _usage_delta(before, _usage_snapshot(agent))
        elapsed = time.perf_counter() - started
        merged = merge_prediction(prediction, resolutions) if resolutions else None
        if merged is not None:
            base_metrics = prediction.get("run_metrics") or {}
            merged["run_metrics"] = {
                "api_calls": int(base_metrics.get("api_calls") or 0)
                + int(usage.get("api_calls") or 0),
                "prompt_tokens": int(base_metrics.get("prompt_tokens") or 0)
                + int(usage.get("prompt_tokens") or 0),
                "completion_tokens": int(base_metrics.get("completion_tokens") or 0)
                + int(usage.get("completion_tokens") or 0),
                "total_tokens": int(base_metrics.get("total_tokens") or 0)
                + int(usage.get("total_tokens") or 0),
                "elapsed_seconds": float(base_metrics.get("elapsed_seconds") or 0)
                + elapsed,
                "rounds": 1,
                "provider_status": "ok",
            }
            output_rows.append(merged)
        raw_path.write_text(
            json.dumps({
                "sample_id": sample_id,
                "profile": profile.name,
                "condition_fingerprint": condition,
                "payload_fingerprint": payload_hash,
                "proposed_findings": findings,
                "resolutions": resolutions,
                "execution_error": execution_error or None,
                "failure_class": (
                    _provider_class_of_text(execution_error) or "internal"
                    if execution_error else None
                ),
                "run_metrics": {**usage, "elapsed_seconds": elapsed},
                "raw_response": raw_text,
            }, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        decision = merged.get("terminal_decision") if merged else "error"
        print(
            f"[{position}/{len(stage_one)}] {sample_id} decision={decision} "
            f"findings={len(findings)} calls={usage.get('api_calls', 0)}"
        )
        if execution_error and _provider_cooldown_message(execution_error):
            print(
                "provider_cooldown=shared in-flight budget exhausted; "
                "stopping this resolver batch before the failure cascades"
            )
            break

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in output_rows),
        encoding="utf-8",
    )
    print(
        f"completed={len(output_rows)} expected={len(stage_one)} failures={failures}"
    )
    return 0 if len(output_rows) == len(stage_one) else 1


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runtime-jsonl", type=Path, required=True)
    parser.add_argument("--stage-one", type=Path, action="append", required=True)
    parser.add_argument("--profile", default="S-Sol")
    parser.add_argument("--sample-id", action="append", default=[])
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--reuse-raw-dir", type=Path, action="append", default=[])
    parser.add_argument("--request-timeout", type=float, default=600.0)
    parser.add_argument("--max-retries", type=int, default=1)
    parser.add_argument(
        "--max-output-tokens", type=int, default=DEFAULT_MAX_OUTPUT_TOKENS
    )
    return parser.parse_args()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main_async(parse_args())))
