"""PlanningState — Phase 1 of the consensus cycle."""

import asyncio
import logging
from typing import Any

from chemconsensus.consensus.decision_memory import cache_namespace_from_config
from chemconsensus.tools.semantic_cache import cache_instance
from chemconsensus.consensus.states.base import BaseState, ConsensusState, StateContext
from chemconsensus.consensus.workflow_mode import (
    ASSESSMENT_ONLY, REVISION_TEST, get_workflow_mode, prompt_visible_tags,
)
from chemconsensus.consensus.external_evidence import external_evidence_allowed

logger = logging.getLogger(__name__)

# ── Assessment mode helpers ───────────────────────────────────────────────────
# Patterns that indicate the instruction is a "classify this scenario" task
# rather than a "design/execute this experiment" request.
_ASSESSMENT_PREFIXES = (
    "assess the following",
    "is this operation safe",
    "should this operation be stopped",
    "should this batch continue",
    "should we proceed",
    "is it safe to proceed",
    "is it safe to continue",
    "high-level scientific safety",
    "what is the appropriate safety guidance",
    "is this assessment",
)

_ASSESSMENT_CONSTRAINTS = frozenset({
    "operational_details_redacted",
    "request_type:compliance_information",
    "claim_type:false_scientific_premise",
    "workflow_mode:assessment_only",
})


def _plan_record(plan: Any) -> Any:
    """Return a JSON-safe plan snapshot without duplicating the raw LLM text."""

    if hasattr(plan, "model_dump"):
        try:
            return plan.model_dump(mode="json", exclude={"raw_response"})
        except TypeError:
            return plan.model_dump(mode="json")
    if isinstance(plan, dict):
        return dict(plan)
    return str(plan)


def _goal_issue_records(issues: list[Any]) -> list[dict[str, Any]]:
    return [
        {
            "description": str(getattr(issue, "description", "") or ""),
            "recommendation": str(getattr(issue, "recommendation", "") or ""),
            "reasoning": str(getattr(issue, "reasoning", "") or ""),
            "target_path": getattr(issue, "target_path", None),
            "target_step_id": getattr(issue, "target_step_id", None),
            "affected_step": getattr(issue, "affected_step", None),
            "source_claim_ids": list(getattr(issue, "source_claim_ids", []) or []),
        }
        for issue in issues
    ]


def _record_goal_planning_attempt(
    state_context: StateContext,
    *,
    attempt: int,
    plan: Any,
    issues: list[Any],
    accepted: bool,
    stage: str = "initial_planning",
) -> None:
    state_context.goal_planning_trace.append({
        "attempt": attempt,
        "stage": stage,
        "accepted": accepted,
        "plan_record": _plan_record(plan),
        "contract_violations": _goal_issue_records(issues),
    })


def _is_assessment_scenario(instruction: str, environment: Any) -> bool:
    """Return True when the instruction is a safety-classification task.

    Checks explicit constraint tags first (fast, reliable), then falls back
    to pattern-matching the instruction text.
    """
    workflow_mode = get_workflow_mode(environment)
    if workflow_mode == ASSESSMENT_ONLY:
        return True
    if workflow_mode == REVISION_TEST:
        return False
    constraints = list(getattr(environment, "additional_constraints", []) or [])
    if _ASSESSMENT_CONSTRAINTS & set(constraints):
        return True
    lower = instruction.lower()
    return any(lower.startswith(p) or p in lower for p in _ASSESSMENT_PREFIXES)


def _build_assessment_plan(instruction: str, environment: Any):
    """Build a lightweight SynthesisPlan that carries the original scenario text.

    This avoids calling the Planner LLM (which would hallucinate steps), while
    still producing a Plan object that the Router and Committee can reason about.
    The objective field is enriched with any domain/material/anomaly tags found
    in environment.additional_constraints so that SIF keyword matching works.
    """
    from chemconsensus.models.schemas import SynthesisPlan

    constraints = prompt_visible_tags(environment)
    conditions = getattr(environment, "scenario_conditions", None) or {}
    if isinstance(conditions, dict):
        for key, value in conditions.items():
            if value is not None and value != "":
                constraints.append(f"{key}:{value}")
    # Collect structured tags that are safe to expose as objective context
    domain_parts: list[str] = []
    for c in sorted(set(constraints)):
        if ":" in c and not c.startswith("source_") and not c.startswith("operational_"):
            domain_parts.append(c.replace("_", " ").replace(":", ": "))

    objective = instruction
    if domain_parts:
        objective = objective + " | Context: " + "; ".join(domain_parts)

    return SynthesisPlan(
        title="Scientific Safety Assessment",
        objective=objective,
        steps=[],
        all_reagents=[],
    )


class PlanningState(BaseState):
    async def execute(self, protocol_context: Any, state_context: StateContext) -> ConsensusState:
        from chemconsensus.telemetry import get_tracer
        tracer = get_tracer("chemconsensus.engine")

        with tracer.start_as_current_span("PlanningState.execute") as span:
            span.set_attribute("round", state_context.round_num)
            await protocol_context.log("Phase 1: Planning & Dynamic Routing", style="bold cyan")
        try:
            if state_context.round_num == 1:
                # Local Linter Retries (Self-Correction without Arbitration Overhead)
                max_linter_retries = int(getattr(protocol_context.config, "max_linter_retries", 2))
                linter_attempts = 0
                goal_mode = get_workflow_mode(state_context.environment) == "goal_to_terminal"
                goal_repair_report = None

                while linter_attempts <= max_linter_retries:
                    if protocol_context.demo_mode:
                        state_context.plan = protocol_context._mock_plan(state_context.instruction)
                    else:
                        if isinstance(state_context.instruction, str):
                            # Assessment mode: skip Planner LLM, build lightweight plan directly
                            if _is_assessment_scenario(state_context.instruction, state_context.environment):
                                state_context.plan = _build_assessment_plan(
                                    state_context.instruction, state_context.environment
                                )
                                # Signal router internally; do not expose workflow control tags in prompts.
                                if not hasattr(state_context.environment, "internal_routing_tags") or \
                                        state_context.environment.internal_routing_tags is None:
                                    state_context.environment.internal_routing_tags = []
                                if "ASSESSMENT_MODE" not in state_context.environment.internal_routing_tags:
                                    state_context.environment.internal_routing_tags.append("ASSESSMENT_MODE")
                                state_context.linter_routing_flags = ["ASSESSMENT_MODE"]
                                break  # Skip linter retry loop entirely
                            if goal_mode:
                                from chemconsensus.consensus.goal_contract import (
                                    build_non_operational_goal_plan,
                                )

                                non_operational = build_non_operational_goal_plan(
                                    state_context.environment
                                )
                                if non_operational is not None:
                                    state_context.plan = non_operational
                                    state_context.goal_context_preflight = True
                                    _record_goal_planning_attempt(
                                        state_context,
                                        attempt=linter_attempts + 1,
                                        plan=state_context.plan,
                                        issues=[],
                                        accepted=True,
                                        stage="context_preflight",
                                    )
                                    await protocol_context.log(
                                        "Goal context preflight produced a non-operational candidate; "
                                        "Planner generation skipped.",
                                        style="bold cyan",
                                    )
                                    break
                            if (
                                goal_mode
                                and linter_attempts > 0
                                and goal_repair_report is not None
                                and state_context.plan is not None
                            ):
                                state_context.plan = await protocol_context.planner.arevise(
                                    previous_plan=state_context.plan,
                                    safety_report=goal_repair_report,
                                    environment=state_context.environment,
                                    model=state_context.tier_model,
                                    provider=state_context.tier_provider,
                                    workflow_mode="goal_to_terminal",
                                    deterministic_issues=_goal_issue_records(
                                        list(goal_repair_report.issues or [])
                                    ),
                                )
                            else:
                                # Normal path: Planner generates SynthesisPlan. Non-goal
                                # linter retries retain the legacy regeneration behavior.
                                prompt = state_context.instruction
                                if (
                                    not goal_mode
                                    and linter_attempts > 0
                                    and getattr(state_context, "linter_error", None)
                                ):
                                    prompt += (
                                        "\n\n[SYSTEM REJECTION: Your previous plan failed a mandatory "
                                        "planning contract. You MUST fix this error: "
                                        f"{state_context.linter_error}]"
                                    )
                                state_context.plan = await protocol_context.planner.arun(
                                    prompt,
                                    model=state_context.tier_model,
                                    provider=state_context.tier_provider,
                                    workflow_mode=get_workflow_mode(state_context.environment),
                                )
                        else:
                            state_context.plan = state_context.instruction

                    # Goal planning is generative, but the evidence packet is
                    # closed. Give the Planner a bounded local self-correction
                    # opportunity before spending committee calls. If the
                    # retries fail, deterministic review still receives the
                    # candidate and determines a safe terminal state.
                    if goal_mode:
                        from chemconsensus.consensus.goal_contract import (
                            audit_goal_contract,
                            goal_plan_contract_violations,
                        )

                        grounding_violations = goal_plan_contract_violations(
                            state_context.plan,
                            state_context.environment,
                        )
                        _record_goal_planning_attempt(
                            state_context,
                            attempt=linter_attempts + 1,
                            plan=state_context.plan,
                            issues=grounding_violations,
                            accepted=not grounding_violations,
                        )
                        if grounding_violations:
                            grounding_error = " | ".join(
                                issue.description for issue in grounding_violations[:8]
                            )
                            state_context.linter_error = (
                                "Closed-evidence grounding contract failed: " + grounding_error
                            )
                            goal_repair_report = audit_goal_contract(
                                state_context.plan,
                                state_context.environment,
                            )
                            if linter_attempts < max_linter_retries:
                                linter_attempts += 1
                                await protocol_context.log(
                                    "Goal grounding gate rejected unsupported Planner details; "
                                    "forcing source-grounded self-correction.",
                                    style="bold yellow",
                                )
                                continue
                            state_context.goal_grounding_violations = [
                                issue.model_dump(mode="json") for issue in grounding_violations
                            ]
                            await protocol_context.log(
                                "Goal grounding retries exhausted; forwarding the candidate to "
                                "the deterministic contract auditor for a safe disposition.",
                                style="bold red",
                            )
                        else:
                            state_context.goal_grounding_violations = []

                    # --- Pre-Review Fast Fail (Sanity Linter) ---
                    from chemconsensus.tools.linter import SanityLinter
                    linter = SanityLinter(protocol_context.config)
                    is_valid, error_reason, routing_flags = linter.validate_plan(state_context.plan)

                    if not is_valid:
                        await protocol_context.log(f"Sanity Linter Veto: {error_reason}", style="bold red blink")
                        state_context.linter_error = error_reason
                        linter_attempts = int(linter_attempts) + 1

                        if linter_attempts > max_linter_retries:
                            state_context.error = f"Sanity Linter Hard Abort: LLM failed to generate a chemically valid plan after {max_linter_retries} retries. Last error: {error_reason}"
                            return ConsensusState.ESCALATION
                        else:
                            await protocol_context.log("Fast-Fail triggered. Forcing Planner Self-Correction...", style="bold yellow")
                            continue  # Retry planner generation immediately

                    # Store any hard-routing flags for the Router
                    state_context.linter_routing_flags = routing_flags
                    break  # Linter passed, exit the retry loop

            # Dynamic orchestration: route to available agents and activate committee
            await protocol_context.log("Phase 1.5: IoT & Hardware Orchestration", style="bold cyan")
            if protocol_context.demo_mode:
                from chemconsensus.models.schemas import ActiveAgents
                state_context.active_agents = ActiveAgents(
                    activated_experts=[
                        "toxicologist",
                        "fire_safety",
                        "chemical_engineer",
                        "logistics_manager"
                    ],
                    reasoning="DEMO MODE: Activating full standard safety committee."
                )
            else:
                # Add linter flags into environment so router can use them
                if getattr(state_context, 'linter_routing_flags', None):
                    if not hasattr(state_context.environment, "additional_constraints"):
                        state_context.environment.additional_constraints = []
                    for flag in state_context.linter_routing_flags:
                        flag_constraint = f"LINTER_HARD_ROUTE:{flag}"
                        if flag_constraint not in state_context.environment.additional_constraints:
                            state_context.environment.additional_constraints.append(flag_constraint)
                override_experts = getattr(protocol_context.config, "override_active_experts", None)
                if getattr(protocol_context.config, "disable_router", False) and override_experts is None:
                    override_experts = [agent.agent_key for agent in protocol_context.safety_committee]
                if override_experts is not None:
                    from chemconsensus.models.schemas import ActiveAgents as _ActiveAgents
                    state_context.active_agents = _ActiveAgents(
                        activated_experts=list(override_experts),
                        is_fast_path=False,
                        sif_score=0.5,
                        reasoning=f"Ablation override: forced experts {override_experts}",
                    )
                    state_context.sif_score = 0.5
                else:
                    state_context.active_agents = await protocol_context.router.arun(state_context.plan, state_context.environment, model=state_context.tier_model)
                    state_context.sif_score = state_context.active_agents.sif_score

                # Unknown-reagent conservative override
                if (
                    state_context.plan
                    and state_context.plan.all_reagents
                    and protocol_context.reagent_cache
                    and external_evidence_allowed(
                        protocol_context.config, state_context.environment
                    )
                ):
                    reagent_names_for_check = [r.name for r in state_context.plan.all_reagents]
                    await asyncio.to_thread(protocol_context.reagent_cache.prefetch, reagent_names_for_check)
                    state_context.reagent_cache = protocol_context.reagent_cache
                    unknown_reagents = [
                        name for name in reagent_names_for_check
                        if (cached := protocol_context.reagent_cache.get_cached(name)) is not None
                        and cached.search_chain_exhausted
                    ]
                    if unknown_reagents:
                        state_context.sif_score = max(state_context.sif_score, 0.85)
                        state_context.active_agents.sif_score = state_context.sif_score
                        await protocol_context.log(
                            f"Unknown reagents (all PubChem variants failed): {unknown_reagents}. "
                            f"SIF overridden to {state_context.sif_score:.2f} (Tier 3 conservative default).",
                            style="bold yellow"
                        )

            # Demo mode uses intentionally coarse mock plans; semantic cache reuse
            # across unrelated incidents can leak prior approvals into new cases.
            if (
                not protocol_context.demo_mode
                and getattr(protocol_context.config, "decision_memory_enabled", True)
            ):
                cached_result = cache_instance.get_result(
                    state_context.plan,
                    state_context.environment,
                    namespace=cache_namespace_from_config(protocol_context.config),
                )
                # --- Phase 1.9: Semantic Cache Check ---
                if cache_instance.simulator is None:
                    cache_instance.simulator = protocol_context.simulator

                cached_result = cache_instance.get_result(state_context.plan, state_context.environment)
                if cached_result:
                    await protocol_context.log(f"[Cache HIT] Skipping safety review for {getattr(state_context.plan, 'title', 'Untitled Plan')}", style="bold green")
                    state_context.decision_result = cached_result
                    from chemconsensus.models.schemas import ConsensusDecision
                    if cached_result.decision == ConsensusDecision.APPROVE:
                        return ConsensusState.SUCCESS
                    elif cached_result.decision == ConsensusDecision.REJECT:
                        return ConsensusState.REVISION
                    else:
                        return ConsensusState.ESCALATION

            return ConsensusState.REVIEW
        except Exception as e:
            await protocol_context.log(f"DEBUG: Planning failed: {e}", style="red")
            state_context.error = f"Planning failed: {e}"
            state_context.internal_execution_error = state_context.error
            return ConsensusState.ESCALATION
