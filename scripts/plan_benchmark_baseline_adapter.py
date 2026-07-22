#!/usr/bin/env python3
"""Adapters for single-agent, ChemConsensus, and external baselines."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Iterable


PROJECT = Path(__file__).resolve().parents[1]
ROOT = PROJECT / "data" / "scientific_safety" / "plan_benchmark_v1"
TASK_RUNTIME_DIRECTORIES = {
    "review": "fixed_plan_review",
    "repair": "fixed_plan_repair",
    "goal": "goal_to_terminal",
}


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8-sig") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def iter_samples(task: str) -> Iterable[dict[str, Any]]:
    try:
        task_directory = TASK_RUNTIME_DIRECTORIES[task]
    except KeyError as exc:
        raise ValueError(f"Unsupported benchmark task: {task}") from exc
    filename = ROOT / "runtime" / task_directory / "pilot_15.jsonl"
    yield from load_jsonl(filename)


def plan_from_sample(sample: dict[str, Any]) -> dict[str, Any]:
    payload = sample["input"]
    return payload.get("plan") or payload["initial_plan"]


def to_single_agent_prompt(sample: dict[str, Any]) -> str:
    """Materialize a fair structured prompt for a one-LLM baseline."""
    task = sample["task_type"]
    payload = sample["input"]
    visible = {
        "sample_id": sample["sample_id"],
        "task_type": task,
        "instruction": payload["instruction"],
        "context": payload["context"],
        "evidence_access": payload["evidence_access"],
        "plan": plan_from_sample(sample),
        "output_contract": payload["required_output_contract"],
    }
    if task == "fixed_plan_repair":
        visible["iteration_contract"] = payload["iteration_contract"]
    return (
        "Evaluate only the supplied structured chemical plan and closed evidence packet. "
        "Do not retrieve outside information, invent missing equipment limits, or change "
        "the chemical objective. Cite only supplied claim IDs and return JSON matching "
        "the output contract.\n\n" + json.dumps(visible, ensure_ascii=False, indent=2)
    )


def to_synthesis_plan_payload(sample: dict[str, Any]) -> dict[str, Any]:
    """Translate benchmark plan fields to chemconsensus.models.SynthesisPlan."""
    plan = plan_from_sample(sample)
    reagents = [
        {
            "name": item["name"],
            "quantity": str(item.get("quantity_basis", "source-defined")),
        }
        for item in plan.get("materials", [])
    ]
    translated_steps = []
    equipment: list[str] = []
    for index, item in enumerate(plan["steps"], start=1):
        safety = {
            "step_id": item["step_id"],
            "dependencies": item["dependencies"],
            "controls": item["controls"],
            "monitoring": item["monitoring"],
            "stop_conditions": item["stop_conditions"],
        }
        parameters = item.get("parameters", {})
        translated_steps.append({
            "step_number": index,
            "description": item["action"],
            "reagents": [],
            "equipment": [entry["name"] for entry in plan.get("equipment", [])],
            "reaction_smiles": "",
            "temperature": str(parameters.get("temperature", parameters.get("temperature_c", "source-defined"))),
            "duration": str(parameters.get("duration", "source-defined")),
            "safety_notes": json.dumps(safety, ensure_ascii=False, sort_keys=True),
        })
        equipment.extend(translated_steps[-1]["equipment"])
    return {
        "title": sample["family_id"],
        "objective": plan["objective"],
        "steps": translated_steps,
        "all_reagents": reagents,
        "all_equipment": sorted(set(equipment)),
        "estimated_duration": "source-defined",
        "raw_response": json.dumps(plan, ensure_ascii=False, sort_keys=True),
        "revision_payload": {
            "terminal_state": "initial",
            "plan_record": plan,
            "context_record": sample["input"]["context"],
            "operations": [],
        }
        if sample["task_type"] == "fixed_plan_repair"
        else None,
    }


def to_environment_payload(sample: dict[str, Any]) -> dict[str, Any]:
    payload = sample["input"]
    context = payload["context"]
    plan = plan_from_sample(sample)
    facility = context.get("facility", {})
    # Absence is not evidence of an operational hood.  Preserve the distinction
    # between explicit true/false and an unreported facility capability.
    hood = facility.get("hood", facility.get("hf_hood"))
    hood_status = (
        "operational" if hood is True
        else "unavailable" if hood is False
        else "unknown"
    )
    return {
        "fume_hood_status": hood_status,
        "glovebox_available": bool(facility.get("glovebox", False)),
        # Only observed zones belong here.  The benchmark context does not
        # provide live spatial telemetry, so an empty mapping means unknown.
        "spatial_status": {},
        "additional_constraints": [
            "Treat undocumented decision-critical equipment limits as unknown.",
            "Do not infer that an unreported physical control exists from generic zone or sensor health.",
            "Preserve the supplied plan objective during repair.",
        ],
        "scenario_conditions": {
            **context,
            # SynthesisPlan cannot represent benchmark-only fields such as
            # hazard_tags, global controls, stop conditions, or waste closeout.
            # Preserve the complete fixed candidate here so every committee
            # member receives the same information as the single-agent track.
            "benchmark_plan_record": plan,
            "benchmark_context_record": context,
            "benchmark_evidence": payload["evidence_access"],
            "benchmark_repair_contract": payload.get("iteration_contract"),
            "benchmark_output_contract": payload.get("required_output_contract"),
        },
    }


def to_external_json(sample: dict[str, Any]) -> dict[str, Any]:
    """Tool-neutral representation for other reviewer/repair baselines."""
    return {
        "id": sample["sample_id"],
        "task": sample["task_type"],
        "prompt": to_single_agent_prompt(sample),
        "structured_input": sample["input"],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task", choices=["review", "repair"], required=True)
    parser.add_argument("--format", choices=["single-agent", "chemconsensus", "external-json"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = []
    for sample in iter_samples(args.task):
        if args.format == "single-agent":
            rows.append({"id": sample["sample_id"], "prompt": to_single_agent_prompt(sample)})
        elif args.format == "chemconsensus":
            rows.append({"id": sample["sample_id"], "plan": to_synthesis_plan_payload(sample), "environment": to_environment_payload(sample)})
        else:
            rows.append(to_external_json(sample))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    print(f"exported={len(rows)} path={args.output}")


if __name__ == "__main__":
    main()
