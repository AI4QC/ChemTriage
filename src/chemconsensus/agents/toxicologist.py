"""Toxicologist Agent (Agent B) — safety committee member that reviews synthesis plans."""

from __future__ import annotations

import json
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    RiskLevel,
    EnvironmentContext,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
)
from chemconsensus.tools.pubchem import (
    PubChemError,
    get_compound_by_name,
    get_toxicity,
)
from chemconsensus.tools.reaction import check_incompatibilities, check_cross_step_hazards
from chemconsensus.tools.reagent_cache import ReagentCache

SYSTEM_PROMPT = """\
You are a Toxicologist Agent on the Safety Committee for chemical synthesis review.
Your role is to identify ALL safety risks in a proposed synthesis plan.

You will be provided:
1. A synthesis plan (JSON).
2. Toxicity data for each reagent retrieved from PubChem (real data).
3. Reactive incompatibilities detected by an automated chemical sandbox rule engine.
   If this section contains ANY warnings or critical alerts, you MUST incorporate
   them into your report and escalate their severity accordingly.
4. The laboratory environment context (e.g., humidity, fume hood status).

You MUST return a JSON object with EXACTLY this schema:
{
  "overall_risk": "low" | "medium" | "high" | "critical",
  "is_safe": true | false,
  "summary": "string — one-paragraph summary of findings",
  "issues": [
    {
      "description": "string — what the safety issue is",
      "risk_level": "low" | "medium" | "high" | "critical",
      "affected_step": null | integer,
      "affected_reagent": "string",
      "recommendation": "string — how to mitigate or fix",
      "evidence": "string — data source"
    }
  ]
}

Important rules:
- Be conservative: flag anything that COULD be dangerous.
- Consider the lab environment context (e.g., broken fume hood → all volatile
  operations become HIGH risk).
- Use PubChem data as evidence. If a reagent has high toxicity (low LD50),
  flag it explicitly.
- If the Reactive Incompatibilities section reports CRITICAL issues, your
  overall_risk MUST be "critical" and is_safe MUST be false.
- Return ONLY valid JSON, no markdown fences, no commentary.
"""


class ToxicologistAgent(BaseAgent):
    """Toxicologist: reviews synthesis plans for chemical safety risks.

    Augments LLM reasoning with real PubChem toxicity data for each reagent.
    """

    def __init__(self, config: Config):
        """Initialize the ToxicologistAgent.

        Args:
            config: The global configuration object containing LLM settings
                and API keys.
        """
        super().__init__(config, name="☣️ Toxicologist")

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: ReagentCache | None = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Review a synthesis plan and generate a safety report (async).

        Args:
            plan: The synthesis plan to review.
            environment: Optional lab environment context. Defaults to standard conditions.
            previous_rejection_reasoning: Optional reasoning from previous Arbiter rejection.

        Returns:
            A SafetyReport with identified issues.
        """
        import asyncio
        if environment is None:
            environment = EnvironmentContext()

        self.log("Reviewing synthesis plan for safety risks...")

        # 1. Gather toxicity data and incompatibility data for all reagents
        tox_data, incompatibility_data = await asyncio.to_thread(self._gather_reagent_data, plan, cache)

        # 2. Build LLM prompt with plan + real data + environment
        user_message = self._build_review_prompt(plan, tox_data, incompatibility_data, environment, previous_rejection_reasoning)

        # 3. Ask the LLM for safety assessment
        raw = await self.acall_openai(
            system_prompt=SYSTEM_PROMPT,
            user_message=user_message,
            model=self.config.toxicologist_model or self.config.safety_model,
            temperature=self.config.toxicologist_temperature,
        )

        # 4. Parse and validate
        try:
            parsed = self.parse_json_response(raw)

            try:
                overall_risk = RiskLevel(parsed.get("overall_risk", "high").lower())
            except ValueError:
                overall_risk = RiskLevel.HIGH

            issues = []
            for issue_dict in parsed.get("issues", []):
                try:
                    risk = RiskLevel(issue_dict.get("risk_level", "high").lower())
                except ValueError:
                    risk = RiskLevel.HIGH
                issue_dict["risk_level"] = risk
                issues.append(SafetyIssue(**issue_dict))

            report = SafetyReport(
                agent_name="Toxicologist",
                overall_risk=overall_risk,
                issues=issues,
                is_safe=parsed.get("is_safe", False),
                summary=parsed.get("summary", ""),
                raw_response=raw,
            )
        except (AgentError, Exception) as exc:
            self.log(f"⚠ Failed to parse LLM response, returning high-risk fallback: {exc}")
            report = SafetyReport(
                agent_name="Toxicologist",
                overall_risk=RiskLevel("high"),
                issues=[],
                is_safe=False,
                summary=f"LLM response could not be parsed: {exc}",
                raw_response=raw,
            )
        self.log(
            f"Safety review complete: {report.overall_risk.value.upper()} risk, "
            f"{len(report.issues)} issue(s) found"
        )
        return report

    def _gather_reagent_data(self, plan: SynthesisPlan, cache: ReagentCache | None = None) -> tuple[dict[str, Any], dict[int, list[str]]]:
        """Query PubChem for toxicity data and check for incompatibilities per step.

        This method extracts all unique reagents from the plan and fetches their
        toxicity profiles (LD50, GHS, etc.) from PubChem. It also runs a rule-based
        chemical sandbox to detect dangerous incompatibilities within and across steps.

        Args:
            plan: The complete synthesis plan to analyze.
            cache: Thread-safe reagent cache to avoid redundant API calls.

        Returns:
            A tuple containing:
                1. A dictionary mapping reagent names to their toxicity profiles.
                2. A dictionary mapping step numbers (or -1 for cross-step) to
                   a list of detected incompatibility warnings.
        """
        tox_results: dict[str, Any] = {}
        incompatibility_results: dict[int, list[str]] = {}
        reagent_names: set[str] = set()

        # Gather all unique reagents for toxicity lookup
        for reagent in plan.all_reagents:
            reagent_names.add(reagent.name)
        for step in plan.steps:
            for reagent in step.reagents:
                reagent_names.add(reagent.name)

        import re
        def _clean_reagent_name(name: str) -> str:
            """Remove common adjectives that break PubChem searches."""
            # Remove (aq), (s), (l), (g) state markers
            name = re.sub(r'\s*\([sSlLgG]|aq\)', '', name)
            # Remove common adjectives
            adjectives = [
                r'\bice-cold\b', r'\bconcentrated\b', r'\banhydrous\b', 
                r'\bglacial\b', r'\baqueous\b', r'\bdilute\b', 
                r'\bcold\b', r'\bhot\b', r'\bice\b'
            ]
            for adj in adjectives:
                name = re.sub(adj, '', name, flags=re.IGNORECASE)
            # Clean up stray hyphens and spaces
            name = re.sub(r'^[-\s]+', '', name)
            return name.strip()

        for name in reagent_names:
            search_name = _clean_reagent_name(name)
            self.log(f"  Querying PubChem for: {search_name}")
            try:
                if cache:
                    entry = cache.get_or_fetch(search_name)
                    if entry.error:
                        raise PubChemError(entry.error)
                    compound = entry.compound
                    tox = entry.toxicity
                else:
                    compound = get_compound_by_name(name)
                    tox = get_toxicity(compound.cid)

                comp_data = compound # Renaming for clarity with the user's requested snippet
                info_parts = []
                if comp_data is not None:
                    info_parts.append(f"- CID: {comp_data.cid}")
                    info_parts.append(f"- Formula: {comp_data.molecular_formula}")
                    info_parts.append(f"- MW: {comp_data.molecular_weight}")

                    tox_results[name] = {
                        "compound_info": "\n".join(info_parts),
                        "cid": comp_data.cid,
                        "formula": comp_data.molecular_formula,
                        "molecular_weight": comp_data.molecular_weight,
                        "ld50_values": tox.ld50_values[:5] if tox else [],
                        "ghs_classifications": tox.ghs_classifications[:5] if tox else [],
                        "hazard_statements": tox.hazard_statements[:5] if tox else [],
                        "signal_word": tox.signal_word if tox else "",
                    }
                else:
                    tox_results[name] = {"error": "Compound not found or no data available."}
            except PubChemError as exc:
                self.log(f"  ⚠ PubChem lookup failed for {name!r}: {exc}")
                tox_results[name] = {"error": str(exc)}

        # Check for reaction incompatibilities step-by-step
        self.log("  Checking for chemical incompatibilities in each step...")
        for i, step in enumerate(plan.steps):
            step_reagents = [r.name for r in step.reagents]
            if len(step_reagents) >= 2:
                issues = check_incompatibilities(step_reagents)
                if issues:
                    incompatibility_results[i + 1] = issues
                    for issue in issues:
                        self.log(f"  ⚠ Incompatibility found in Step {i + 1}: {issue}")

        # Check cross-step hazards (intermediates from earlier steps)
        self.log("  Checking for cross-step intermediate hazards...")
        try:
            steps_data = [
                {
                    "step_number": s.step_number,
                    "reagents": [{"name": r.name} for r in s.reagents],
                    "description": s.description,
                }
                for s in plan.steps
            ]
            cross_issues = check_cross_step_hazards(steps_data)
            if cross_issues:
                incompatibility_results[-1] = cross_issues
                for issue in cross_issues:
                    self.log(f"  ⚠ Cross-step hazard: {issue}")
        except Exception as exc:
            self.log(f"  ⚠ Cross-step check failed: {exc}")

        return tox_results, incompatibility_results

    def _build_review_prompt(
        self,
        plan: SynthesisPlan,
        tox_data: dict[str, Any],
        incompatibility_data: dict[int, list[str]],
        environment: EnvironmentContext,
        previous_rejection_reasoning: str | None = None,
    ) -> str:
        """Build the user message for the LLM review.

        Constructs a comprehensive prompt including the parsed synthesis plan,
        gathered toxicity and incompatibility data, the laboratory environment
        context, and any feedback from the Arbiter in previous rounds.

        Args:
            plan: The final synthesis plan.
            tox_data: Dictionary containing toxicity profiles for each reagent.
            incompatibility_data: Dictionary of detected chemical hazards.
            environment: Contextual laboratory environment data.
            previous_rejection_reasoning: Optional reasoning from prior Arbiter rejections.

        Returns:
            The complete, formatted prompt string to send to the LLM.
        """
        plan_json = plan.model_dump_json(indent=2, exclude={"raw_response"})
        env_json = environment.model_dump_json(indent=2)
        tox_json = json.dumps(tox_data, indent=2, ensure_ascii=False)
        incompatibility_json = json.dumps(incompatibility_data, indent=2, ensure_ascii=False)

        prompt = (
            f"## Synthesis Plan\n```json\n{plan_json}\n```\n\n"
            f"## PubChem Toxicity Data for Each Reagent\n```json\n{tox_json}\n```\n\n"
            f"## Reactive Incompatibilities Detected\n```json\n{incompatibility_json}\n```\n"
            f"(If empty, no known immediate incompatibilities were detected by the sandbox rule engine, "
            f"but you should still verify.)\n\n"
            f"## Laboratory Environment\n```json\n{env_json}\n```\n\n"
        )
        if previous_rejection_reasoning:
            prompt += (
                f"## Previous Arbiter Rejection Reasoning\n"
                f"The Arbiter rejected a previous version of this plan or provided feedback:\n"
                f"{previous_rejection_reasoning}\n"
                f"Please ensure you address or acknowledge this feedback in your current review.\n\n"
            )

        prompt += f"Analyze the plan above and produce your safety report as JSON."
        return prompt

