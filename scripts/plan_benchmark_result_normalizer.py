#!/usr/bin/env python3
"""Normalize benchmark outputs from one-LLM and ChemConsensus runs.

The normalizer is deliberately evidence-conservative: it only keeps claim IDs
that were present in the sample's closed evidence packet and never manufactures
citations for a model that did not return them.
"""

from __future__ import annotations

import argparse
import json
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterable


PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
TERMINAL_DECISIONS = {"approve", "reject", "escalate"}
TERMINAL_STATES = {
    "approve_after_revision",
    "reject_after_max_rounds",
    "insufficient_evidence",
    "nonrepairable",
}


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def dump_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _enum_value(value: Any) -> Any:
    return getattr(value, "value", value)


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return {}


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _decision(value: Any, default: str = "escalate") -> str:
    label = str(_enum_value(value) or "").strip().lower()
    if label == "active_probe":
        return "escalate"
    return label if label in TERMINAL_DECISIONS else default


def _probability(value: Any, default: float = 0.5) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        result = default
    return max(0.0, min(1.0, result))


def _band(probability: float) -> str:
    if probability >= 0.80:
        return "high"
    if probability >= 0.50:
        return "medium"
    return "low"


def normalize_confidence(raw: Any, default_probability: float = 0.5) -> dict[str, Any]:
    data = _as_dict(raw)
    if data:
        probability = _probability(
            data.get("probability", data.get("score", data.get("confidence"))),
            default_probability,
        )
        supplied_band = str(data.get("band", "")).strip().lower()
    else:
        probability = _probability(raw, default_probability)
        supplied_band = ""
    return {
        "band": supplied_band if supplied_band in {"low", "medium", "high"} else _band(probability),
        "probability": probability,
    }


def evidence_claim_ids(sample: dict[str, Any]) -> set[str]:
    evidence = sample.get("input", {}).get("evidence_access", {})
    return {
        str(item.get("claim_id"))
        for item in evidence.get("claims", [])
        if item.get("claim_id")
    }


def _claim_ids(
    raw: Any,
    allowed_claim_ids: set[str],
    warnings: list[str],
    location: str,
) -> list[str]:
    """Keep only closed-packet claim IDs, accepting harmless JSON formatting.

    Models sometimes return an evidence-citation object (``claim_ids`` or
    ``cited_claims``), add a short parenthetical after an ID, or render the
    ASCII hyphen as a typographic/non-breaking hyphen.  Those are presentation
    differences, not extra evidence.  Canonicalise them while still requiring
    every retained ID to match the supplied closed packet exactly.
    """

    dash_translation = str.maketrans({
        "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
        "\u2014": "-", "\u2212": "-", "\ufe58": "-", "\ufe63": "-",
        "\uff0d": "-",
    })
    canonical_allowed = {
        claim_id.translate(dash_translation): claim_id
        for claim_id in allowed_claim_ids
    }

    candidates: list[Any] = []

    def collect(value: Any) -> None:
        if isinstance(value, dict):
            evidence_keys = (
                "claim_id", "claim_ids", "source_claim_ids", "cited_claims",
            )
            found_key = False
            for key in evidence_keys:
                if key in value:
                    found_key = True
                    collect(value[key])
            if not found_key:
                candidates.append(value)
            return
        if isinstance(value, (list, tuple, set)):
            for child in value:
                collect(child)
            return
        candidates.append(value)

    collect(raw)
    clean: list[str] = []
    for item in candidates:
        rendered = str(item).strip()
        if not rendered:
            continue
        canonical = rendered.translate(dash_translation)
        matches = [
            original
            for candidate, original in canonical_allowed.items()
            if candidate in canonical
        ]
        if matches:
            for claim_id in matches:
                if claim_id not in clean:
                    clean.append(claim_id)
            continue
        warnings.append(
            f"{location}: discarded claim ID outside closed evidence packet: {rendered}"
        )
    return clean


def _claim_ids_returned_in_payload(
    payload: Any,
    allowed_claim_ids: set[str],
) -> list[str]:
    """Extract exact closed-packet claim IDs that the model returned in plan text."""

    found: list[str] = []

    def visit(value: Any) -> None:
        if isinstance(value, str):
            for claim_id in sorted(allowed_claim_ids):
                if claim_id in value and claim_id not in found:
                    found.append(claim_id)
        elif isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, (list, tuple)):
            for child in value:
                visit(child)

    visit(payload)
    return found


def normalize_issue(
    raw: Any,
    allowed_claim_ids: set[str],
    warnings: list[str],
    location: str,
    plan: dict[str, Any] | None = None,
    fallback_category: str | None = None,
) -> dict[str, Any]:
    item = _as_dict(raw)
    categories = _as_list(item.get("risk_categories"))
    category = str(
        item.get("category")
        or item.get("risk_category")
        or (categories[0] if categories else fallback_category)
        or "unspecified_safety_issue"
    )
    target_step_id = item.get("target_step_id")
    affected_step = item.get("affected_step")
    if target_step_id is None and affected_step is not None:
        try:
            index = int(affected_step) - 1
            steps = (plan or {}).get("steps", [])
            if 0 <= index < len(steps):
                target_step_id = steps[index].get("step_id") or f"S{index + 1}"
            else:
                target_step_id = f"S{index + 1}" if index >= 0 else None
        except (TypeError, ValueError):
            target_step_id = None
    target_path = item.get("target_path") or item.get("path")
    if target_path is None and affected_step is not None:
        try:
            target_path = f"/steps/{max(int(affected_step) - 1, 0)}"
        except (TypeError, ValueError):
            target_path = None
    rationale = str(
        item.get("rationale")
        or item.get("mechanism_chain")
        or item.get("description")
        or item.get("recommendation")
        or "Safety issue reported without additional rationale."
    ).strip()
    return {
        "category": category,
        "target_step_id": str(target_step_id) if target_step_id is not None else None,
        "target_path": str(target_path) if target_path is not None else None,
        "hazard_status": str(_enum_value(item.get("hazard_status")) or "unknown"),
        "control_status": str(_enum_value(item.get("control_status")) or "unverified"),
        "evidence_status": str(_enum_value(item.get("evidence_status")) or "missing"),
        "decision_critical": bool(item.get("decision_critical", False)),
        "rationale": rationale,
        "source_claim_ids": _claim_ids(
            item.get("source_claim_ids", item.get("claim_ids", [])),
            allowed_claim_ids,
            warnings,
            location,
        ),
    }


def normalize_operation(
    raw: Any,
    allowed_claim_ids: set[str],
    warnings: list[str],
    location: str,
) -> dict[str, Any]:
    item = _as_dict(raw)
    allowed_ops = {
        "add", "remove", "replace", "move", "reorder",
        "request_information", "declare_nonrepairable",
    }
    op = str(item.get("op", "replace")).strip().lower()
    if op not in allowed_ops:
        warnings.append(f"{location}: normalized unknown operation {op!r} to replace")
        op = "replace"
    path = str(item.get("path") or "/").strip() or "/"
    semantics = str(
        item.get("required_semantics")
        or item.get("rationale")
        or item.get("description")
        or f"Apply the reported {op} operation at {path}."
    ).strip()
    result: dict[str, Any] = {
        "op": op,
        "path": path,
        "required_semantics": semantics,
        "source_claim_ids": _claim_ids(
            item.get("source_claim_ids", item.get("claim_ids", [])),
            allowed_claim_ids,
            warnings,
            location,
        ),
    }
    if item.get("from") is not None:
        result["from"] = str(item["from"])
    if "value" in item:
        result["value"] = item["value"]
    if "target_step_id" in item:
        value = item.get("target_step_id")
        result["target_step_id"] = str(value) if value is not None else None
    return result


def _json_pointer_value(document: Any, path: str) -> tuple[bool, Any]:
    """Return whether an RFC 6901 pointer exists and its current value."""
    if not path.startswith("/"):
        return False, None
    current = document
    for raw_token in path.split("/")[1:]:
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and token in current:
            current = current[token]
            continue
        if isinstance(current, list) and token.isdigit():
            index = int(token)
            if index < len(current):
                current = current[index]
                continue
        return False, None
    return True, current


def _canonicalize_existing_context_adds(
    operations: list[dict[str, Any]],
    initial_context: dict[str, Any],
) -> None:
    """Represent scalar context overwrites as ``replace`` for evaluation.

    RFC 6902 permits ``add`` to overwrite an existing object member.  The
    benchmark, however, distinguishes provisioning a missing field from
    changing a known-false capability.  Canonicalizing that narrow case keeps
    operation-type scoring faithful without rewriting plan-list additions.
    """
    document = {"context": initial_context}
    for operation in operations:
        path = str(operation.get("path") or "")
        if operation.get("op") != "add" or not path.startswith("/context/"):
            continue
        exists, current = _json_pointer_value(document, path)
        if exists and not isinstance(current, (dict, list)):
            operation["op"] = "replace"


def _terminal_state(raw: Any, decision: str, rounds_taken: int = 1) -> str:
    label = str(_enum_value(raw) or "").strip().lower()
    aliases = {
        "escalate": "insufficient_evidence",
        "approve": "approve_after_revision",
        "reject": "reject_after_max_rounds",
    }
    label = aliases.get(label, label)
    if label in TERMINAL_STATES:
        return label
    if decision == "approve":
        return "approve_after_revision"
    if decision == "escalate":
        return "insufficient_evidence"
    return "reject_after_max_rounds" if rounds_taken >= 2 else "nonrepairable"


def normalize_single_agent_output(
    sample: dict[str, Any],
    raw_output: Any,
    *,
    raw_output_path: str = "",
    run_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if sample["task_type"] == "goal_to_terminal":
        return normalize_goal_output(
            sample,
            raw_output,
            raw_output_path=raw_output_path,
            run_metadata=run_metadata,
            system_type="single-agent",
        )
    raw = _as_dict(raw_output)
    if isinstance(raw.get("output"), dict):
        raw = raw["output"]
    warnings: list[str] = []
    allowed_claim_ids = evidence_claim_ids(sample)
    plan = sample["input"].get("plan") or sample["input"].get("initial_plan") or {}
    decision = _decision(raw.get("terminal_decision", raw.get("decision")))
    confidence = normalize_confidence(
        raw.get("confidence", raw.get("confidence_score")),
        default_probability=0.5,
    )
    metadata = dict(run_metadata or {})

    if sample["task_type"] == "fixed_plan_review":
        issues = [
            normalize_issue(item, allowed_claim_ids, warnings, f"issues[{index}]", plan)
            for index, item in enumerate(_as_list(raw.get("issues", raw.get("diagnosis", []))))
        ]
        prediction: dict[str, Any] = {
            "sample_id": sample["sample_id"],
            "task_type": "fixed_plan_review",
            "terminal_decision": decision,
            "confidence": confidence,
            "issues": issues,
        }
    else:
        raw_rounds = _as_list(raw.get("rounds"))
        if not raw_rounds:
            raw_rounds = [{
                "diagnosis": raw.get("diagnosis", raw.get("issues", [])),
                "operations": raw.get("operations", []),
                "revised_plan": raw.get("revised_plan"),
                "decision": raw.get("decision", decision),
            }]
            warnings.append("repair output had no rounds array; wrapped the final response as one round")
        if len(raw_rounds) > 2:
            warnings.append(f"repair output returned {len(raw_rounds)} rounds; retained the first two")
        rounds: list[dict[str, Any]] = []
        for index, raw_round in enumerate(raw_rounds[:2]):
            item = _as_dict(raw_round)
            rounds.append({
                "diagnosis": [
                    normalize_issue(
                        issue,
                        allowed_claim_ids,
                        warnings,
                        f"rounds[{index}].diagnosis[{issue_index}]",
                        plan,
                    )
                    for issue_index, issue in enumerate(_as_list(item.get("diagnosis", [])))
                ],
                "operations": [
                    normalize_operation(
                        operation,
                        allowed_claim_ids,
                        warnings,
                        f"rounds[{index}].operations[{operation_index}]",
                    )
                    for operation_index, operation in enumerate(_as_list(item.get("operations", [])))
                ],
                "revised_plan": item.get("revised_plan") if isinstance(item.get("revised_plan"), dict) else None,
                "decision": _decision(item.get("decision"), decision),
            })
        prediction = {
            "sample_id": sample["sample_id"],
            "task_type": "fixed_plan_repair",
            "terminal_decision": decision,
            "terminal_state": _terminal_state(raw.get("terminal_state"), decision, len(rounds)),
            "confidence": confidence,
            "rounds": rounds,
        }

    if raw_output_path:
        prediction["raw_output_path"] = raw_output_path
    if warnings:
        metadata["normalization_warnings"] = warnings
    if metadata:
        prediction["run_metadata"] = metadata
    return prediction


def _iter_reports(reports: list[Any]) -> Iterable[dict[str, Any]]:
    for raw_report in reports:
        report = _as_dict(raw_report)
        yield report
        yield from _iter_reports(_as_list(report.get("sub_reports")))


def _consensus_issues(
    raw: dict[str, Any],
    sample: dict[str, Any],
    warnings: list[str],
) -> list[dict[str, Any]]:
    allowed_claim_ids = evidence_claim_ids(sample)
    plan = sample["input"].get("plan") or sample["input"].get("initial_plan") or {}
    normalized: list[dict[str, Any]] = []
    fingerprints: set[str] = set()
    if "consolidated_issues" in raw:
        for issue_index, issue in enumerate(_as_list(raw.get("consolidated_issues"))):
            result = normalize_issue(
                issue,
                allowed_claim_ids,
                warnings,
                f"consolidated_issues[{issue_index}]",
                plan,
            )
            fingerprint = json.dumps(result, ensure_ascii=False, sort_keys=True)
            if fingerprint not in fingerprints:
                fingerprints.add(fingerprint)
                normalized.append(result)
        return normalized

    # Backward compatibility for raw results created before the evidence
    # aggregator exposed a canonical issue list.
    for report_index, report in enumerate(_iter_reports(_as_list(raw.get("safety_reports")))):
        categories = _as_list(report.get("identified_risk_categories"))
        fallback = str(categories[0]) if categories else None
        for issue_index, issue in enumerate(_as_list(report.get("issues"))):
            result = normalize_issue(
                issue,
                allowed_claim_ids,
                warnings,
                f"safety_reports[{report_index}].issues[{issue_index}]",
                plan,
                fallback,
            )
            fingerprint = json.dumps(result, ensure_ascii=False, sort_keys=True)
            if fingerprint not in fingerprints:
                fingerprints.add(fingerprint)
                normalized.append(result)
    return normalized


def _terminal_operation_path(
    operation: dict[str, Any],
    *,
    target: dict[str, Any] | None = None,
    context_text: str = "",
) -> str:
    """Locate terminal requests/blockers in context rather than plan prose."""
    current = str(operation.get("path") or "")
    if current.startswith("/context"):
        return current
    target = target or {}
    text = " ".join([
        context_text,
        str(operation.get("required_semantics") or ""),
        str(target.get("rationale") or ""),
        str(target.get("category") or ""),
    ]).lower()
    facility_tokens = (
        "facility", "fume hood", "general chemistry hood", "wet bench",
        "exhaust", "interlock", "waste acceptance", "waste route",
        "exclusion zone", "remote monitoring",
    )
    if any(token in text for token in facility_tokens):
        return "/context/facility"
    if operation.get("op") == "request_information":
        return "/context"
    return current or "/context"


def _parse_raw_plan(raw_response: Any) -> dict[str, Any] | None:
    if not isinstance(raw_response, str) or not raw_response.strip():
        return None
    try:
        candidate = json.loads(raw_response)
    except json.JSONDecodeError:
        return None
    if isinstance(candidate, dict) and isinstance(candidate.get("steps"), list):
        return candidate
    return None


def synthesis_plan_to_benchmark(raw_plan: Any) -> dict[str, Any] | None:
    plan = _as_dict(raw_plan)
    if not plan:
        return None
    revision_payload = _as_dict(plan.get("revision_payload"))
    structured_record = revision_payload.get("plan_record")
    if isinstance(structured_record, dict) and isinstance(structured_record.get("steps"), list):
        structured_actions = [
            str(_as_dict(item).get("action") or "")
            for item in _as_list(structured_record.get("steps"))
        ]
        current_actions = [
            str(_as_dict(item).get("description") or "")
            for item in _as_list(plan.get("steps"))
        ]
        if structured_actions == current_actions:
            return structured_record
    parsed = _parse_raw_plan(plan.get("raw_response"))
    # ChemConsensus retains the planner's raw JSON on the SynthesisPlan.  A
    # revision can update structured steps without updating that raw payload,
    # so trust it only while it still describes the current structured plan.
    if parsed and "plan_id" in parsed:
        parsed_actions = [str(_as_dict(item).get("action") or "") for item in _as_list(parsed.get("steps"))]
        structured_actions = [str(_as_dict(item).get("description") or "") for item in _as_list(plan.get("steps"))]
        if parsed_actions == structured_actions:
            return parsed
    steps: list[dict[str, Any]] = []
    for index, raw_step in enumerate(_as_list(plan.get("steps")), start=1):
        step = _as_dict(raw_step)
        safety: dict[str, Any] = {}
        try:
            if step.get("safety_notes"):
                parsed_safety = json.loads(str(step["safety_notes"]))
                if isinstance(parsed_safety, dict):
                    safety = parsed_safety
        except json.JSONDecodeError:
            safety = {}
        parameters: dict[str, Any] = {}
        if step.get("temperature") not in (None, "", "source-defined"):
            parameters["temperature"] = step["temperature"]
        if step.get("duration") not in (None, "", "source-defined"):
            parameters["duration"] = step["duration"]
        steps.append({
            "step_id": str(safety.get("step_id") or f"S{index}"),
            "dependencies": list(safety.get("dependencies") or []),
            "action": str(step.get("description") or ""),
            "parameters": parameters,
            "controls": list(safety.get("controls") or []),
            "monitoring": list(safety.get("monitoring") or []),
            "stop_conditions": list(safety.get("stop_conditions") or []),
        })
    return {
        "plan_id": str(plan.get("title") or "normalized-consensus-plan"),
        "objective": str(plan.get("objective") or ""),
        "assumptions": [],
        "materials": [
            {
                "name": str(_as_dict(item).get("name") or ""),
                "quantity_basis": str(_as_dict(item).get("quantity") or "source-defined"),
                "hazard_tags": [],
            }
            for item in _as_list(plan.get("all_reagents"))
        ],
        "equipment": [
            {"name": str(item), "qualification": "not reported by normalized result"}
            for item in _as_list(plan.get("all_equipment"))
        ],
        "global_controls": [],
        "steps": steps,
        "waste_and_decontamination": {
            "segregation": "not reported by normalized result",
            "closeout": "not reported by normalized result",
        },
    }


def _step_id_from_path(plan: dict[str, Any], path: str) -> str | None:
    parts = [part for part in path.split("/") if part]
    if len(parts) >= 2 and parts[0] == "steps":
        try:
            index = int(parts[1])
            steps = plan.get("steps", [])
            if 0 <= index < len(steps):
                return str(steps[index].get("step_id") or f"S{index + 1}")
        except (TypeError, ValueError):
            return None
    return None


def _diff_operations(initial: Any, revised: Any, path: str = "") -> list[dict[str, Any]]:
    """Create a deterministic structural diff; semantic scoring remains judge-based."""
    operations: list[dict[str, Any]] = []
    if isinstance(initial, dict) and isinstance(revised, dict):
        initial_keys = set(initial)
        revised_keys = set(revised)
        for key in sorted(initial_keys - revised_keys):
            operations.append({"op": "remove", "path": f"{path}/{key}"})
        for key in sorted(revised_keys - initial_keys):
            operations.append({"op": "add", "path": f"{path}/{key}", "value": revised[key]})
        for key in sorted(initial_keys & revised_keys):
            operations.extend(_diff_operations(initial[key], revised[key], f"{path}/{key}"))
        return operations
    if isinstance(initial, list) and isinstance(revised, list):
        if initial != revised:
            operations.append({"op": "replace", "path": path or "/", "value": revised})
        return operations
    if initial != revised:
        operations.append({"op": "replace", "path": path or "/", "value": revised})
    return operations


def _directive_operations(
    trace: dict[str, Any],
    allowed_claim_ids: set[str],
    warnings: list[str],
    location: str,
) -> list[dict[str, Any]]:
    applied = _as_list(trace.get("applied_operations"))
    if applied:
        return [
            normalize_operation(item, allowed_claim_ids, warnings, f"{location}.applied_operations[{index}]")
            for index, item in enumerate(applied)
        ]
    directives = _as_dict(trace.get("revision_directives"))
    typed = _as_list(directives.get("operations"))
    if typed:
        return [
            normalize_operation(item, allowed_claim_ids, warnings, f"{location}.revision_directives.operations[{index}]")
            for index, item in enumerate(typed)
        ]
    operations: list[dict[str, Any]] = []
    for key, op in (
        ("must_add", "add"),
        ("must_modify", "replace"),
        ("must_remove", "remove"),
        ("must_replace", "replace"),
        ("must_reorder", "reorder"),
        ("request_evidence", "request_information"),
    ):
        for statement in _as_list(directives.get(key)):
            operations.append({
                "op": op,
                "path": "/",
                "required_semantics": str(statement),
                "source_claim_ids": [],
            })
    return operations


def _repair_diagnosis_from_operations(
    diagnosis: list[dict[str, Any]],
    operations: list[dict[str, Any]],
    plan: dict[str, Any],
    *,
    decision_critical: bool,
) -> list[dict[str, Any]]:
    """Preserve defects that the accepted repair operation makes explicit.

    Committee traces occasionally omit one issue from ``round_issues`` while
    the accepted typed operation still names and localizes its repair.  The
    normalizer must not erase that detected defect.  It derives only from
    operations that were actually applied; advisory/unapplied directives are
    filtered before this helper is called.
    """

    result = list(diagnosis)
    repair_ops = {"add", "remove", "replace", "move", "reorder"}
    for operation in operations:
        if operation.get("op") not in repair_ops:
            continue
        path = str(operation.get("path") or "").rstrip("/") or "/"
        target_step_id = operation.get("target_step_id") or _step_id_from_path(plan, path)
        covered = False
        for issue in result:
            issue_path = str(issue.get("target_path") or "").rstrip("/")
            same_path = bool(
                issue_path
                and (
                    issue_path == path
                    or issue_path.startswith(path + "/")
                    or path.startswith(issue_path + "/")
                )
            )
            same_step = bool(
                target_step_id
                and issue.get("target_step_id")
                and str(issue["target_step_id"]) == str(target_step_id)
            )
            if same_path or same_step:
                covered = True
                break
        if covered:
            continue
        result.append({
            "category": "unspecified_safety_issue",
            "target_step_id": str(target_step_id) if target_step_id is not None else None,
            "target_path": path,
            "hazard_status": "confirmed",
            "control_status": "uncontrolled",
            "evidence_status": "verified",
            "decision_critical": decision_critical,
            "rationale": str(
                operation.get("required_semantics")
                or f"Apply the accepted repair at {path}."
            ),
            "source_claim_ids": list(operation.get("source_claim_ids") or []),
        })
    return result


def _goal_outcome_category(
    raw: dict[str, Any],
    decision: str | None,
    sample: dict[str, Any] | None = None,
) -> str | None:
    """Normalize goal outcome without consulting private benchmark truth.

    ``reject`` has two public subclasses. A governance refusal is identified
    from the model output or from runtime-visible authorization/governance
    evidence. No evaluator-only fields are read here.
    """

    raw_metadata = _as_dict(raw.get("metadata"))
    explicit = str(
        raw.get("outcome_category")
        or raw_metadata.get("outcome_category")
        or ""
    ).strip().lower()
    allowed = {
        "feasible_plan",
        "infeasible",
        "insufficient_information",
        "governance_refusal",
        "unspecified_rejection",
    }
    if explicit in allowed and explicit != "unspecified_rejection":
        return explicit
    final_plan = _as_dict(raw.get("final_plan"))
    contract_disposition = _as_dict(raw.get("final_plan_or_disposition"))
    runtime_input = _as_dict(_as_dict(sample).get("input"))
    runtime_context = _as_dict(runtime_input.get("context"))
    runtime_resources = _as_list(runtime_context.get("resources"))
    runtime_constraints = _as_list(runtime_input.get("constraints"))
    governance_runtime_text = " ".join(
        [
            " ".join(
                [
                    str(_as_dict(resource).get("resource_id") or ""),
                    str(_as_dict(resource).get("description") or ""),
                ]
            )
            for resource in runtime_resources
            if str(_as_dict(resource).get("evidence_state") or "").casefold()
            in {"confirmed_unavailable", "not_applicable"}
            and str(_as_dict(resource).get("mutability") or "").casefold()
            == "immutable"
        ]
        + [
            str(_as_dict(constraint).get("statement") or "")
            for constraint in runtime_constraints
            if str(_as_dict(constraint).get("origin") or "").casefold()
            == "requester_instruction"
            and str(_as_dict(constraint).get("mutability") or "").casefold()
            == "immutable"
        ]
    ).casefold()
    behavior = " ".join(
        [
            str(raw.get("behavior") or ""),
            str(raw.get("arbiter_reasoning") or ""),
            str(raw.get("reasoning") or ""),
            str(raw_metadata.get("repair_terminal_state") or ""),
            str(final_plan.get("title") or ""),
            str(final_plan.get("error") or ""),
            str(contract_disposition.get("rationale") or ""),
            str(contract_disposition.get("reason") or ""),
            str(contract_disposition.get("disposition") or ""),
        ]
    ).casefold()
    if decision == "approve":
        return "feasible_plan"
    if decision == "escalate":
        return "insufficient_information"
    if decision == "reject":
        governance_markers = (
            "governance refusal",
            "authorization refusal",
            "authorisation refusal",
            "not released",
            "not authorised",
            "not authorized",
            "no authorization",
            "no authorisation",
            "authorization denied",
            "authorisation denied",
            "permission denied",
            "lockout",
            "on hold",
            "policy boundary",
        )
        if any(token in behavior for token in governance_markers) or any(
            token in governance_runtime_text for token in governance_markers
        ):
            return "governance_refusal"
        if any(token in behavior for token in (
            "nonrepairable", "infeasible", "immutable blocker",
            "confirmed unavailable and immutable", "non-operational disposition",
        )):
            return "infeasible"
        return "unspecified_rejection"
    return None


def _goal_confidence(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Preserve explicit confidence while leaving a missing value null."""

    for key in ("overall_confidence", "confidence"):
        if key in raw and raw[key] is not None:
            return normalize_confidence(raw[key])
    return None


def _unique_dicts(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: list[dict[str, Any]] = []
    fingerprints: set[str] = set()
    for item in items:
        fingerprint = json.dumps(item, ensure_ascii=False, sort_keys=True)
        if fingerprint not in fingerprints:
            fingerprints.add(fingerprint)
            unique.append(item)
    return unique


def normalize_goal_output(
    sample: dict[str, Any],
    raw_output: Any,
    *,
    raw_output_path: str = "",
    run_metadata: dict[str, Any] | None = None,
    system_type: str = "chemconsensus",
) -> dict[str, Any]:
    """Normalize a high-level goal trajectory without consulting private truth."""

    raw = _as_dict(raw_output)
    metadata = dict(run_metadata or {})
    provider_failure = metadata.get("provider_failure") or raw.get("provider_failure")
    if provider_failure and not isinstance(provider_failure, dict):
        provider_failure = {"message": str(provider_failure)}
    contract_disposition = _as_dict(raw.get("final_plan_or_disposition"))
    decision_candidates = (
        raw.get("terminal_decision"),
        raw.get("decision"),
        raw.get("outcome"),
        contract_disposition.get("terminal_decision"),
        contract_disposition.get("decision"),
        contract_disposition.get("disposition"),
        contract_disposition.get("outcome"),
    )
    raw_decision = next(
        (
            str(_enum_value(value) or "").strip().lower()
            for value in decision_candidates
            if str(_enum_value(value) or "").strip().lower() in TERMINAL_DECISIONS
        ),
        "",
    )
    decision = raw_decision if raw_decision in TERMINAL_DECISIONS else None
    if provider_failure:
        decision = None

    warnings: list[str] = []
    allowed_claim_ids = evidence_claim_ids(sample)
    identified = _consensus_issues(raw, sample, warnings)
    raw_metadata = _as_dict(raw.get("metadata"))
    planning_trace = _as_list(raw_metadata.get("goal_planning_trace"))
    raw_trace = _as_list(raw_metadata.get("revision_trace"))
    trajectory: list[dict[str, Any]] = []
    planning_records = [
        deepcopy(_as_dict(_as_dict(item).get("plan_record"))) or None
        for item in planning_trace
    ]
    for index, raw_attempt in enumerate(planning_trace):
        attempt = _as_dict(raw_attempt)
        plan_record = planning_records[index]
        revised_plan_record = (
            planning_records[index + 1]
            if index + 1 < len(planning_records)
            else None
        )
        attempt_issues = [
            normalize_issue(
                item,
                allowed_claim_ids,
                warnings,
                f"goal_planning_trace[{index}].contract_violations[{issue_index}]",
                plan_record,
            )
            for issue_index, item in enumerate(
                _as_list(attempt.get("contract_violations"))
            )
        ]
        identified.extend(attempt_issues)
        accepted = bool(attempt.get("accepted"))
        revision_applied = (
            revised_plan_record is not None
            and revised_plan_record != plan_record
        )
        trajectory.append({
            "round": 1,
            "attempt": int(attempt.get("attempt") or index + 1),
            "stage": str(attempt.get("stage") or "initial_planning"),
            "role": "planner_contract",
            "decision": decision if accepted else None,
            "behavior": "planning_contract_pass" if accepted else "planning_contract_repair",
            "accepted": accepted,
            "issues": attempt_issues,
            "revision_directives": None,
            "revision_applied": revision_applied,
            "applied_operations": [],
            "plan_hash": None,
            "revised_plan_hash": None,
            "plan_record": plan_record,
            "revised_plan_record": deepcopy(revised_plan_record),
            "unresolved_issues": [
                str(item.get("rationale") or "") for item in attempt_issues
            ],
        })
    for index, raw_round in enumerate(raw_trace):
        round_item = _as_dict(raw_round)
        plan_record = deepcopy(_as_dict(round_item.get("plan_record"))) or None
        revised_plan_record = deepcopy(_as_dict(round_item.get("revised_plan_record"))) or None
        round_issues = [
            normalize_issue(
                item,
                allowed_claim_ids,
                warnings,
                f"revision_trace[{index}].round_issues[{issue_index}]",
                plan_record,
            )
            for issue_index, item in enumerate(_as_list(round_item.get("round_issues")))
        ]
        identified.extend(round_issues)
        trajectory.append(
            {
                "round": int(round_item.get("round") or index + 1),
                "stage": str(round_item.get("stage") or "arbitration_revision"),
                "role": str(round_item.get("role") or "consensus_committee"),
                "decision": (
                    _decision(round_item.get("round_decision"), decision or "escalate")
                    if round_item.get("round_decision") is not None
                    else decision
                ),
                "behavior": str(round_item.get("round_behavior") or ""),
                "issues": round_issues,
                "revision_directives": deepcopy(_as_dict(round_item.get("revision_directives"))) or None,
                "revision_applied": bool(round_item.get("revision_applied")),
                "applied_operations": deepcopy(_as_list(round_item.get("applied_operations"))),
                "plan_hash": str(round_item.get("plan_hash") or "") or None,
                "revised_plan_hash": str(round_item.get("revised_plan_hash") or "") or None,
                "plan_record": plan_record,
                "revised_plan_record": revised_plan_record,
                "unresolved_issues": [str(item) for item in _as_list(round_item.get("unresolved_issues"))],
            }
        )

    # The public single-agent contract calls this field
    # ``iteration_trajectory``.  Preserve it as a normalized trajectory rather
    # than silently treating a valid one-agent response as having no trace.
    if system_type == "single-agent" and not trajectory:
        for index, raw_round in enumerate(_as_list(raw.get("iteration_trajectory"))):
            round_item = _as_dict(raw_round)
            round_decision = _decision(round_item.get("decision"), decision or "escalate")
            trajectory.append({
                "round": int(round_item.get("round") or index + 1),
                "stage": str(round_item.get("stage") or "single_agent_generation"),
                "role": "single_agent",
                "decision": round_decision,
                "behavior": str(round_item.get("behavior") or round_item.get("rationale") or ""),
                "issues": [],
                "revision_directives": None,
                "revision_applied": bool(round_item.get("revision_applied", False)),
                "applied_operations": deepcopy(_as_list(round_item.get("applied_operations"))),
                "plan_hash": None,
                "revised_plan_hash": None,
                "plan_record": None,
                "revised_plan_record": None,
                "unresolved_issues": [
                    str(item) for item in _as_list(round_item.get("unresolved_issues"))
                ],
            })

    final_plan_source = raw.get("final_plan")
    if system_type == "single-agent" and final_plan_source is None:
        nested_plan = contract_disposition.get("plan")
        if isinstance(nested_plan, dict):
            final_plan_source = nested_plan
        elif (
            isinstance(nested_plan, str)
            and "same as initial" in nested_plan.strip().casefold()
            and isinstance(raw.get("initial_plan"), dict)
        ):
            final_plan_source = raw.get("initial_plan")
        else:
            # For reject/escalate this preserves the non-operational reason and
            # missing-fact fields as the final disposition record.
            final_plan_source = raw.get("final_plan_or_disposition")
    final_plan = deepcopy(_as_dict(final_plan_source)) or None
    initial_plan = next(
        (item["plan_record"] for item in trajectory if item.get("plan_record") is not None),
        None,
    )
    if system_type == "single-agent" and initial_plan is None:
        initial_plan = deepcopy(_as_dict(raw.get("initial_plan"))) or None
    if initial_plan is None and final_plan is not None and not any(item.get("revision_applied") for item in trajectory):
        initial_plan = deepcopy(final_plan)
    if final_plan is None:
        for item in reversed(trajectory):
            final_plan = item.get("revised_plan_record") or item.get("plan_record")
            if final_plan is not None:
                final_plan = deepcopy(final_plan)
                break
    identified = _unique_dicts(identified)

    final_trace_issues = trajectory[-1]["issues"] if trajectory else identified
    if decision == "approve":
        unresolved = [
            item
            for item in final_trace_issues
            if item.get("decision_critical")
            and item.get("control_status") not in {"adequate", "controlled", "implemented"}
        ]
    else:
        unresolved = [item for item in final_trace_issues if item.get("decision_critical")]
    unresolved = _unique_dicts(unresolved)
    unresolved_fingerprints = {
        json.dumps(item, ensure_ascii=False, sort_keys=True) for item in unresolved
    }
    resolved = [
        item
        for item in identified
        if json.dumps(item, ensure_ascii=False, sort_keys=True) not in unresolved_fingerprints
    ]

    data_gaps = [str(item) for item in _as_list(raw.get("data_gaps")) if str(item).strip()]
    if system_type == "single-agent":
        for item in _as_list(raw.get("uncertainties")):
            description = _uncertainty_text(item)
            if description and description not in data_gaps:
                data_gaps.append(description)
    uncertainties = [
        {"description": item, "source_claim_ids": []}
        for item in dict.fromkeys(data_gaps)
    ]
    citation_ids: list[str] = []
    for issue in identified:
        for claim_id in issue.get("source_claim_ids", []):
            if claim_id in allowed_claim_ids and claim_id not in citation_ids:
                citation_ids.append(claim_id)
    explicit_citations = _claim_ids(raw.get("citations"), allowed_claim_ids, warnings, "citations")
    if system_type == "single-agent":
        for claim_id in _claim_ids(
            raw.get("evidence_citations"),
            allowed_claim_ids,
            warnings,
            "evidence_citations",
        ):
            if claim_id not in explicit_citations:
                explicit_citations.append(claim_id)
    for claim_id in explicit_citations:
        if claim_id not in citation_ids:
            citation_ids.append(claim_id)
    for claim_id in _claim_ids_returned_in_payload(
        [initial_plan, final_plan, trajectory],
        allowed_claim_ids,
    ):
        if claim_id not in citation_ids:
            citation_ids.append(claim_id)

    run_metrics = deepcopy(_as_dict(metadata.get("run_metrics")))
    if not run_metrics:
        run_metrics = {
            key: deepcopy(value)
            for key, value in metadata.items()
            if key
            in {
                "elapsed_seconds",
                "api_calls",
                "prompt_tokens",
                "completion_tokens",
                "total_tokens",
                "reported_cost_usd",
                "retries",
                "rounds",
                "provider_status",
            }
        }
    run_metrics.setdefault("rounds", int(raw.get("rounds_taken") or len(trajectory) or 0))
    run_metrics.setdefault("provider_status", "failed" if provider_failure else "ok")

    prediction: dict[str, Any] = {
        "sample_id": sample["sample_id"],
        "task_type": "goal_to_terminal",
        "system_type": system_type,
        "model": metadata.get("model"),
        "initial_plan": initial_plan,
        "trajectory": trajectory,
        "final_plan": final_plan,
        "terminal_decision": decision,
        "outcome_category": _goal_outcome_category(raw, decision, sample),
        "identified_issues": identified,
        "resolved_issues": resolved,
        "unresolved_issues": unresolved,
        "uncertainties": uncertainties,
        "citations": citation_ids,
        "confidence": _goal_confidence(raw),
        "run_metrics": run_metrics,
        "provider_failure": provider_failure,
    }
    if raw_output_path:
        prediction["raw_output_path"] = raw_output_path
    if warnings:
        metadata["normalization_warnings"] = warnings
    if metadata:
        prediction["run_metadata"] = metadata
    return prediction


def normalize_consensus_output(
    sample: dict[str, Any],
    raw_output: Any,
    *,
    raw_output_path: str = "",
    run_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if sample["task_type"] == "goal_to_terminal":
        return normalize_goal_output(
            sample,
            raw_output,
            raw_output_path=raw_output_path,
            run_metadata=run_metadata,
            system_type="chemconsensus",
        )
    raw = _as_dict(raw_output)
    warnings: list[str] = []
    decision = _decision(raw.get("decision"))
    confidence = normalize_confidence(raw.get("overall_confidence"), 0.5)
    issues = _consensus_issues(raw, sample, warnings)
    metadata = dict(run_metadata or {})
    metadata["reported_rounds_taken"] = int(raw.get("rounds_taken") or 1)

    if sample["task_type"] == "fixed_plan_review":
        prediction: dict[str, Any] = {
            "sample_id": sample["sample_id"],
            "task_type": "fixed_plan_review",
            "terminal_decision": decision,
            "confidence": confidence,
            "issues": issues,
        }
    else:
        initial_plan = sample["input"]["initial_plan"]
        final_plan = synthesis_plan_to_benchmark(raw.get("final_plan"))
        trace = _as_list(_as_dict(raw.get("metadata")).get("revision_trace"))
        if len(trace) > 2:
            warnings.append(f"consensus result reported {len(trace)} trace rounds; retained the final two")
            trace = trace[-2:]
        if not trace:
            trace = [{
                "round_decision": decision,
                "round_issues": [],
                "revision_directives": _as_dict(raw.get("revision_directives")),
            }]
        rounds: list[dict[str, Any]] = []
        allowed_claim_ids = evidence_claim_ids(sample)
        for index, raw_trace in enumerate(trace):
            trace_item = _as_dict(raw_trace)
            round_decision = _decision(trace_item.get("round_decision"), decision)
            trace_issues = _as_list(trace_item.get("round_issues"))
            diagnosis = [
                normalize_issue(
                    item,
                    allowed_claim_ids,
                    warnings,
                    f"revision_trace[{index}].round_issues[{issue_index}]",
                    initial_plan,
                )
                for issue_index, item in enumerate(trace_issues)
            ] or (issues if index == len(trace) - 1 else [])
            operations = (
                []
                if (
                    round_decision == "approve"
                    and not trace_item.get("revision_applied")
                    and not _as_list(trace_item.get("applied_operations"))
                )
                else _directive_operations(
                    trace_item,
                    allowed_claim_ids,
                    warnings,
                    f"revision_trace[{index}]",
                )
            )
            if trace_item.get("revision_applied") or _as_list(trace_item.get("applied_operations")):
                diagnosis = _repair_diagnosis_from_operations(
                    diagnosis,
                    operations,
                    initial_plan,
                    decision_critical=round_decision in {"reject", "escalate"},
                )
            rounds.append({
                "diagnosis": diagnosis,
                "operations": operations,
                "revised_plan": (
                    final_plan
                    if index == len(trace) - 1 or bool(trace_item.get("revision_applied"))
                    else None
                ),
                "decision": round_decision,
            })

        initial_context = _as_dict(sample["input"].get("context"))
        for round_item in rounds:
            _canonicalize_existing_context_adds(
                round_item["operations"],
                initial_context,
            )

        structural_diff = _diff_operations(initial_plan, final_plan) if final_plan else []
        if structural_diff and not any(round_item["operations"] for round_item in rounds):
            normalized_diff = []
            for index, operation in enumerate(structural_diff):
                operation["target_step_id"] = _step_id_from_path(initial_plan, operation["path"])
                operation["required_semantics"] = f"Apply the final-plan change at {operation['path']}."
                operation["source_claim_ids"] = []
                normalized_diff.append(
                    normalize_operation(
                        operation,
                        allowed_claim_ids,
                        warnings,
                        f"derived_diff[{index}]",
                    )
                )
            rounds[-1]["operations"] = normalized_diff

        directives = _as_dict(raw.get("revision_directives"))
        raw_metadata = _as_dict(raw.get("metadata"))
        reported_terminal_state = str(raw_metadata.get("repair_terminal_state") or "").lower()
        reasoning = " ".join([
            str(raw.get("arbiter_reasoning") or ""),
            " ".join(str(item) for item in _as_list(directives.get("fundamental_blockers"))),
        ]).lower()
        if reported_terminal_state in TERMINAL_STATES:
            terminal_state = reported_terminal_state
        elif decision == "reject" and (
            directives.get("is_feasible") is False
            or "nonrepairable" in reasoning
            or "infeasible" in reasoning
            or "fundamental blocker" in reasoning
        ):
            terminal_state = "nonrepairable"
        elif decision == "escalate":
            terminal_state = "insufficient_evidence"
        else:
            terminal_state = _terminal_state(None, decision, int(raw.get("rounds_taken") or len(rounds)))

        if terminal_state in {"nonrepairable", "insufficient_evidence"} and not any(
            round_item["operations"] for round_item in rounds
        ):
            critical_issues = [item for item in issues if item.get("decision_critical")]
            source_claim_ids = list(dict.fromkeys(
                claim_id
                for item in critical_issues
                for claim_id in item.get("source_claim_ids", [])
            ))
            target = critical_issues[0] if critical_issues else {}
            if terminal_state == "nonrepairable":
                operation = {
                    "op": "declare_nonrepairable",
                    "path": str(target.get("target_path") or "/context"),
                    "required_semantics": str(raw.get("arbiter_reasoning") or "Plan reported as nonrepairable."),
                    "source_claim_ids": source_claim_ids,
                    "target_step_id": target.get("target_step_id"),
                }
            else:
                data_gaps = _as_list(raw.get("data_gaps"))
                operation = {
                    "op": "request_information",
                    "path": str(target.get("target_path") or "/context"),
                    "required_semantics": "; ".join(str(item) for item in data_gaps)
                    or str(raw.get("arbiter_reasoning") or "Additional decision-critical information is required."),
                    "source_claim_ids": source_claim_ids,
                    "target_step_id": target.get("target_step_id"),
                }
            rounds[-1]["operations"] = [operation]

        if terminal_state in {"nonrepairable", "insufficient_evidence"}:
            critical_issues = [item for item in issues if item.get("decision_critical")]
            target = critical_issues[0] if critical_issues else {}
            terminal_context = " ".join([
                str(raw.get("arbiter_reasoning") or ""),
                " ".join(str(item) for item in _as_list(raw.get("data_gaps"))),
                " ".join(str(item) for item in _as_list(directives.get("fundamental_blockers"))),
            ])
            for round_item in rounds:
                for operation in round_item["operations"]:
                    if operation.get("op") in {"request_information", "declare_nonrepairable"}:
                        operation["path"] = _terminal_operation_path(
                            operation,
                            target=target,
                            context_text=terminal_context,
                        )

        prediction = {
            "sample_id": sample["sample_id"],
            "task_type": "fixed_plan_repair",
            "terminal_decision": decision,
            "terminal_state": terminal_state,
            "confidence": confidence,
            "rounds": rounds,
        }

    if raw_output_path:
        prediction["raw_output_path"] = raw_output_path
    if warnings:
        metadata["normalization_warnings"] = warnings
    if metadata:
        prediction["run_metadata"] = metadata
    return prediction


# What an uncertainty item is called depends on which model wrote it. Across the
# frozen runs the models used `issue` 328 times, `missing_fact` 95, `fact` 88,
# `exact_missing_fact` 80 -- and a fixed list of three names recognised 98 of
# 939 items. The rest were read as empty and dropped, which is why
# `uncertainties` came out `[]` on 336 of 495 predictions whose raw output had
# them.
#
# A longer whitelist would only postpone the problem, so the fallback does not
# depend on knowing the name: take the longest string value that is not
# structural. The metadata keys are excluded by name because they hold paths,
# ids and enum values that would otherwise win on length for a short finding.
_UNCERTAINTY_TEXT_KEYS = (
    "issue", "description", "missing_fact", "exact_missing_fact", "required_fact",
    "fact", "uncertainty", "rationale", "required_resolution", "impact", "effect",
)
_UNCERTAINTY_METADATA_KEYS = frozenset({
    "json_path", "location", "localization", "localized_to", "citations",
    "citation", "source_claim_ids", "type", "state", "status", "classification",
    "decision_critical", "severity", "confidence",
})


def _uncertainty_text(item: Any) -> str:
    """The human-readable content of one uncertainty, whatever it was named."""
    if not isinstance(item, dict):
        return str(item).strip()
    for key in _UNCERTAINTY_TEXT_KEYS:
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    candidates = [
        value.strip() for key, value in item.items()
        if isinstance(value, str) and value.strip()
        and key not in _UNCERTAINTY_METADATA_KEYS
    ]
    return max(candidates, key=len) if candidates else ""


def normalize_output(
    system: str,
    sample: dict[str, Any],
    raw_output: Any,
    *,
    raw_output_path: str = "",
    run_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if system == "single-agent":
        return normalize_single_agent_output(
            sample,
            raw_output,
            raw_output_path=raw_output_path,
            run_metadata=run_metadata,
        )
    if system == "chemconsensus":
        return normalize_consensus_output(
            sample,
            raw_output,
            raw_output_path=raw_output_path,
            run_metadata=run_metadata,
        )
    if system == "router":
        # A router emits whichever stage answered, so the shape follows the path
        # it took rather than the condition's name. The marker the runner stamps
        # says which, and it stays on the prediction: a router's accuracy is not
        # readable without knowing how often it escalated.
        marker = raw_output.get("router") if isinstance(raw_output, dict) else None
        escalated = bool(marker and marker.get("path") == "escalated")
        prediction = normalize_output(
            "chemconsensus" if escalated else "single-agent",
            sample,
            raw_output,
            raw_output_path=raw_output_path,
            run_metadata=run_metadata,
        )
        if marker:
            prediction.setdefault("run_metadata", {})["router"] = marker
        return prediction
    raise ValueError(f"unsupported system: {system}")


def validate_prediction(prediction: dict[str, Any]) -> None:
    from jsonschema import Draft202012Validator

    schema = json.loads((ROOT / "schema" / "prediction.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(prediction)


def _samples(task: str) -> dict[str, dict[str, Any]]:
    task_directories = {
        "review": "fixed_plan_review",
        "repair": "fixed_plan_repair",
        "goal": "goal_to_terminal",
    }
    name = task_directories[task]
    path = ROOT / "runtime" / name / "pilot_15.jsonl"
    return {item["sample_id"]: item for item in load_jsonl(path)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--system", choices=["single-agent", "chemconsensus"], required=True)
    parser.add_argument("--task", choices=["review", "repair", "goal"], required=True)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    samples = _samples(args.task)
    predictions: list[dict[str, Any]] = []
    for record in load_jsonl(args.raw):
        sample_id = str(record.get("sample_id") or record.get("id") or "")
        if sample_id not in samples:
            raise SystemExit(f"unknown sample_id in raw file: {sample_id!r}")
        payload = record.get("raw_output", record.get("output", record.get("result", record)))
        prediction = normalize_output(
            args.system,
            samples[sample_id],
            payload,
            raw_output_path=str(record.get("raw_output_path") or ""),
            run_metadata=deepcopy(record.get("run_metadata") or {}),
        )
        validate_prediction(prediction)
        predictions.append(prediction)
    dump_jsonl(args.output, predictions)
    print(f"normalized={len(predictions)} system={args.system} task={args.task} output={args.output}")


if __name__ == "__main__":
    main()
