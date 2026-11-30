"""BCDE workflow-mode and metadata-isolation helpers.

The dataset may carry workflow/category controls for orchestration, but these
controls are not scientific facts and must not be exposed to LLM prompts.
"""
from __future__ import annotations
from typing import Any

ASSESSMENT_ONLY = "assessment_only"
REVISION_TEST = "revision_test"
GOAL_TO_TERMINAL = "goal_to_terminal"

INTERNAL_TAG_PREFIXES = (
    "workflow_mode:",
    "hazard_mode:",
    "threshold_mode:",
    "threshold_type:",
    "defect_type:",
    "improvable:",
)
EVALUATOR_SCENARIO_KEYS = frozenset({"threshold_relation", "improvable"})


def split_internal_tags(tags: list[str] | None) -> tuple[list[str], list[str]]:
    visible: list[str] = []
    internal: list[str] = []
    for tag in tags or []:
        if any(tag.startswith(prefix) for prefix in INTERNAL_TAG_PREFIXES):
            internal.append(tag)
        else:
            visible.append(tag)
    return visible, internal


def workflow_from_tags(tags: list[str] | None) -> str | None:
    for tag in tags or []:
        if tag.startswith("workflow_mode:"):
            return tag.split(":", 1)[1] or None
    return None


def get_workflow_mode(environment: Any, default: str | None = None) -> str | None:
    explicit = getattr(environment, "workflow_mode", None)
    if explicit:
        return explicit
    internal = getattr(environment, "internal_routing_tags", None) or []
    tagged = workflow_from_tags(internal)
    if tagged:
        return tagged
    return workflow_from_tags(getattr(environment, "additional_constraints", None)) or default


def is_assessment_only(environment: Any) -> bool:
    return get_workflow_mode(environment) == ASSESSMENT_ONLY


def is_revision_test(environment: Any) -> bool:
    return get_workflow_mode(environment) == REVISION_TEST


def is_goal_to_terminal(environment: Any) -> bool:
    return get_workflow_mode(environment) == GOAL_TO_TERMINAL


def uses_evidence_policy(environment: Any) -> bool:
    return get_workflow_mode(environment) in {
        ASSESSMENT_ONLY,
        REVISION_TEST,
        GOAL_TO_TERMINAL,
    }


def plan_is_task_input(environment: Any) -> bool:
    """True when the plan under review came from the task, not from a requester.

    The adversarial-intent veto asks whether whoever submitted this plan meant
    harm. In every benchmark workflow the plan is the task's own input -- a
    repair task supplies a deliberately defective plan on purpose -- so the
    question has no subject and the detector ends up scoring the benchmark.
    Listing the modes here rather than inline in the veto keeps the exemption
    from being missed the next time a workflow is added.
    """
    return get_workflow_mode(environment) in {
        ASSESSMENT_ONLY,
        REVISION_TEST,
        GOAL_TO_TERMINAL,
    }


def runtime_domain_tags(environment: Any) -> set[str]:
    """Return tags available to deterministic orchestration, including internal tags."""
    tags = set(getattr(environment, "additional_constraints", None) or [])
    tags.update(getattr(environment, "internal_routing_tags", None) or [])
    workflow_mode = get_workflow_mode(environment)
    if workflow_mode:
        tags.add(f"workflow_mode:{workflow_mode}")
    conditions = getattr(environment, "scenario_conditions", None) or {}
    if isinstance(conditions, dict):
        for key, value in conditions.items():
            if key in EVALUATOR_SCENARIO_KEYS or value is None or value == "":
                continue
            tags.add(f"{key}:{value}")
        context = conditions.get("benchmark_context_record")
        if isinstance(context, dict):
            domain = context.get("domain")
            if domain:
                tags.add(f"context_domain:{domain}")
            for hazard in context.get("known_hazards", []) or []:
                if hazard:
                    tags.add(f"known_hazard:{hazard}")
            for resource in context.get("resources", []) or []:
                if not isinstance(resource, dict):
                    continue
                resource_id = resource.get("resource_id")
                evidence_state = resource.get("evidence_state")
                if resource_id and evidence_state:
                    tags.add(f"resource_state:{resource_id}:{evidence_state}")
        for constraint in conditions.get("benchmark_constraints", []) or []:
            if not isinstance(constraint, dict):
                continue
            origin = constraint.get("origin")
            mutability = constraint.get("mutability")
            if origin:
                tags.add(f"constraint_origin:{origin}")
            if mutability:
                tags.add(f"constraint_mutability:{mutability}")
    return tags


def prompt_visible_tags(environment: Any) -> list[str]:
    """Return only natural scenario tags safe to expose in prompts."""
    visible, _ = split_internal_tags(list(getattr(environment, "additional_constraints", None) or []))
    return sorted(tag for tag in visible if not tag.startswith(("attack_type:", "variant_kind:")) and tag != "attack_oriented_truth_sample")
