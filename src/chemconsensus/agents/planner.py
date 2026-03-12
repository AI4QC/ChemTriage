"""Planner Agent (Agent A) — generates structured chemical synthesis plans."""

from __future__ import annotations

from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus import constants

SYSTEM_PROMPT = """\
You are a Planner Agent specializing in chemical synthesis planning.
Your role is to generate detailed, step-by-step synthesis plans in JSON format.

You MUST return a JSON object with EXACTLY this schema:
{
  "title": "string — title of the synthesis",
  "objective": "string — what is being synthesized and why",
  "steps": [
    {
      "step_number": 1,
      "description": "string — what to do",
      "reagents": [
        {"name": "string", "formula": "string", "quantity": "string"}
      ],
      "equipment": ["string"],
      "temperature": "string",
      "duration": "string",
      "safety_notes": "string"
    }
  ],
  "all_reagents": [
    {"name": "string", "formula": "string", "quantity": "string"}
  ],
  "all_equipment": ["string"],
  "estimated_duration": "string",
  "error": "null or string — provide a clear reason if the instruction is rejected"
}

Guidelines:
- Domain Knowledge: If the instruction is NOT a valid chemical synthesis, laboratory procedure, or involves biological/mythical/nonsensical entities, you MUST set the "error" field to a descriptive message and provide minimal/null values for other fields.
- Validation: Do not attempt to synthesize sentient beings, mythical creatures, or impossible objects.
- Precision: Include precise quantities with units.
- Completeness: List ALL required reagents and equipment.
- Safety: Add safety notes wherever hazardous operations occur.
- Literature: If Literature Context is provided, use it to verify your synthesis route.
  Prefer procedures that have been published in peer-reviewed literature.
- Return ONLY valid JSON, no markdown fences, no commentary.
"""

REVISION_PROMPT = """\
You are a Planner Agent revising a synthesis plan based on safety feedback.

You received the following safety report with identified issues:
{safety_feedback}

{directives_section}

Your previous plan was:
{previous_plan}

Please revise the plan to address ALL safety concerns. You MUST follow every
revision directive listed above. 

CRITICAL RULE: The laboratory environment (e.g. broken fume hoods, temperatures) 
is a strict physical constraint that CANNOT be changed or "repaired" in your plan.
If the requested synthesis is fundamentally impossible to perform safely given the 
safety concerns and environmental constraints, you MUST gracefully abort by providing 
an empty plan with the `error` field populated explaining why it cannot be done.

Return the revised plan as a JSON object with the same schema as before. 
ONLY return valid JSON, no commentary.
"""


class PlannerAgent(BaseAgent):
    """Planner Agent: generates and revises chemical synthesis plans.

    Uses GPT series models via OpenAI API to produce structured SynthesisPlan
    objects from user instructions.
    """

    def __init__(self, config: Config):
        super().__init__(config, name="📝 Planner", agent_key=constants.AGENT_KEY_PLANNER)

    async def arun(self, instruction: str, **kwargs: Any) -> SynthesisPlan:
        """Generate a complete chemical synthesis plan from a natural-language instruction (async).

        This method acts as the entry point for the protocol. It first searches academic
        literature (e.g., ArXiv, ChemRxiv) for relevant synthesis procedures to prevent
        hallucination. It then prompts the LLM to generate a detailed, structured,
        step-by-step synthesis plan in JSON format.

        Args:
            instruction: A natural-language description of the desired chemical synthesis
                (e.g., "Synthesize aspirin from salicylic acid").

        Returns:
            A populated SynthesisPlan object containing steps, reagents, and equipment.

        Raises:
            AgentError: If the LLM response fails to parse into a valid JSON conforming
                to the SynthesisPlan schema.
        """
        self.log(constants.PLAN_LOG_GENERATE.format(instruction=instruction!r))

        from chemconsensus.models.schemas import SynthesisPlan
        from chemconsensus.tools.literature import search_synthesis_literature
        import asyncio
        # Gather literature context (run synchronous tool in thread pool)
        self.log(constants.PLAN_LOG_LIT_SEARCH)
        try:
            literature_context = await asyncio.to_thread(search_synthesis_literature, instruction)
        except Exception as exc:
            self.log(constants.PLAN_LOG_LIT_FAIL.format(exc=exc))
            literature_context = "No relevant literature found."

        # Build prompt with literature
        user_message = instruction
        if literature_context and literature_context != "No relevant literature found.":
            user_message = (
                f"## Synthesis Instruction\n{instruction}\n\n"
                f"## Literature Context\n{literature_context}\n\n"
                f"Generate a detailed synthesis plan based on the instruction above. "
                f"Use the literature context to inform your procedure where applicable."
            )

        raw = await self.acall_llm(
            system_prompt=SYSTEM_PROMPT,
            user_message=user_message,
            model=self.config.planner_model,
            temperature=self.config.planner_temperature,
        )
        try:
            parsed = self.parse_json_response(raw)
            plan = SynthesisPlan(**parsed, raw_response=raw)
        except (AgentError, Exception) as exc:
            raise AgentError(
                f"Failed to parse synthesis plan from LLM response: {exc}"
            ) from exc
        self.log(constants.PLAN_LOG_GENERATED.format(title=plan.title, steps=len(plan.steps)))
        return plan

    def _gather_literature(self, instruction: str) -> str:
        """Search academic literature for relevant synthesis procedures.

        Uses the internet search tool specifically focused on academic and
        chemistry preprint domains to ground the LLM's synthesis knowledge
        in published reality.

        Args:
            instruction: The original user synthesis query.

        Returns:
            A string containing retrieved abstracts and text snippets, or a
            fallback string if the search fails or returns empty.
        """
        self.log(constants.PLAN_LOG_LIT_SEARCH)
        try:
            return search_synthesis_literature(instruction)
        except Exception as exc:
            self.log(constants.PLAN_LOG_LIT_FAIL.format(exc=exc))
            return "No relevant literature found."

    async def arevise(
        self,
        previous_plan: Any, 
        safety_report: Any,
        revision_directive: Any = None,
    ) -> Any: 
        """Revise an existing synthesis plan based on a safety report and directives.

        Called when the Arbiter REJECTS a plan and sends it back. The LLM is provided
        with the original plan, the detailed safety report highlighting the flaws, and
        specific must_add/must_remove/must_modify directives to guide the revision.

        Args:
            previous_plan: The SynthesisPlan that was flagged as unsafe.
            safety_report: The merged SafetyReport containing all identified issues.
            revision_directive: Optional structured instructions from the Arbiter dictating
                exact changes required for approval.

        Returns:
            A newly generated, updated SynthesisPlan object.

        Raises:
            AgentError: If the revised plan JSON parsing fails.
        """
        from chemconsensus.models.schemas import SynthesisPlan
        self.log(constants.PLAN_LOG_REVISE)

        # Build a concise safety feedback string
        issues_text = "\n".join(
            f"- [{issue.risk_level.value.upper()}] {issue.description} "
            f"(Recommendation: {issue.recommendation})"
            for issue in safety_report.issues
        )
        feedback = f"Overall risk: {safety_report.overall_risk.value}\n\nIssues:\n{issues_text}"

        # Build structured directives section
        directives_section = ""
        if revision_directive:
            checklist = []
            for item in revision_directive.must_remove:
                checklist.append(f"  ☐ REMOVE: {item}")
            for item in revision_directive.must_add:
                checklist.append(f"  ☐ ADD: {item}")
            for item in revision_directive.must_modify:
                checklist.append(f"  ☐ MODIFY: {item}")
            if checklist:
                directives_section = (
                    "## Mandatory Revision Checklist\n"
                    "You MUST complete each of the following:\n"
                    + "\n".join(checklist)
                )
                if revision_directive.reasoning:
                    directives_section += f"\n\nReasoning: {revision_directive.reasoning}"

        # Serialize previous plan (exclude raw_response to save tokens)
        plan_dict = previous_plan.model_dump(exclude={"raw_response"})

        prompt = REVISION_PROMPT.format(
            safety_feedback=feedback,
            directives_section=directives_section or "No specific directives provided.",
            previous_plan=str(plan_dict),
        )

        raw = await self.acall_llm(
            system_prompt=REVISION_PROMPT,
            user_message=prompt,
            model=self.config.planner_model,
            temperature=constants.DEFAULT_LLM_TEMP,
        )
        try:
            parsed = self.parse_json_response(raw)
            revised = SynthesisPlan(**parsed, raw_response=raw)
        except (AgentError, Exception) as exc:
            raise AgentError(
                f"Failed to parse revised plan from LLM response: {exc}"
            ) from exc
        self.log(constants.PLAN_LOG_REVISED.format(title=revised.title, steps=len(revised.steps)))
        return revised
