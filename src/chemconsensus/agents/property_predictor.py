"""Property Predictor Agent - committee expert for ML-based molecular property assessment."""

from __future__ import annotations
import json
import logging
from typing import Any

from chemconsensus.agents.base import AgentError, BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    EnvironmentContext, RiskLevel, SafetyIssue, SafetyReport, SynthesisPlan
)
from chemconsensus.bridge.mlff_bridge import MLFFBridge

logger = logging.getLogger(__name__)

class PropertyPredictorAgent(BaseAgent):
    """Review synthesis plans using ML Fingerprints and MLFF models.
    
    This agent serves as the committee's data scientist, providing 
    surrogate-based property predictions (stability, toxicity proxies) 
    using ChemBERTa and placeholders for MACE/Uni-Mol.
    """

    PROMISED_CAPABILITIES = ["property_prediction", "mlff", "chemberta", "mace", "unimol", "molecular_stability", "surrogate_modeling"]

    def __init__(self, config: Config):
        super().__init__(config, name="🧬 ML-Expert", agent_key="property_predictor", capabilities=self.PROMISED_CAPABILITIES)

    SYSTEM_PROMPT_TEMPLATE = """\
You are a Property Predictor Agent on the Safety Committee.
Your role is to assess molecular safety using neural property predictors and Machine Learning Force Fields (MLFF).
You provide quantitative insights into the 'latent risk' of molecules based on their structural fingerprints.

You will be provided:
1. A synthesis plan.
2. Neural property scores (derived from ChemBERTa, MACE, and Uni-Mol hooks).
   - Scores range from 0.0 (benign) to 1.0 (highly hazardous/unstable).
   - A score > {{ alert_thresh }} should trigger a critical alert.

You MUST return a JSON object with EXACTLY this schema:
{
  "overall_risk": "low" | "medium" | "high" | "critical",
  "is_safe": true | false,
  "summary": "string",
  "issues": [
    {
      "description": "string",
      "risk_level": "low" | "medium" | "high" | "critical",
      "affected_step": null | integer,
      "affected_reagent": "string",
      "recommendation": "string",
      "evidence": "string"
    }
  ]
}
Return ONLY valid JSON.
"""

    def get_system_prompt(self, environment: Any = None) -> str:
        agent_cfg = self.physics_config.get("agent_thresholds", {})
        context = {
            "alert_thresh": agent_cfg.get("ml_hazard_alert_threshold", 0.7)
        }
        return self.render_prompt(self.SYSTEM_PROMPT_TEMPLATE, context)

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Run ML-based property prediction for all reagents in the plan."""
        self.log("Running neural property prediction (ChemBERTa + MLFF Hooks)...")
        
        reagent_scores = {}
        all_hazards = []
        
        for step_idx, step in enumerate(plan.steps, 1):
            for reagent in step.reagents:
                # We use the bridge to get a consensus ML score
                score = await MLFFBridge.get_multi_engine_consensus(reagent.name)
                reagent_scores[reagent.name] = score
                
                if score > self.physics_config.get("agent_thresholds", {}).get("ml_hazard_alert_threshold", 0.7):
                    all_hazards.append({
                        "reagent": reagent.name,
                        "step": step_idx,
                        "score": score
                    })

        # Build message for LLM logic synthesis
        ml_data = json.dumps(reagent_scores, indent=2)
        user_message = f"ML Property Prediction Data (Normalized Hazard Scores):\n{ml_data}\n\nPlan:\n{plan.title}: {plan.objective}"
        
        raw = await self.acall_llm(
            system_prompt=self.get_system_prompt(environment),
            user_message=user_message,
            model=kwargs.get("model") or self.config.safety_model,
            provider=kwargs.get("provider"),
            simulation_trajectory=kwargs.get("simulation_trajectory"),
            experimental_priors=kwargs.get("experimental_priors"),
        )

        try:
            parsed = self.parse_json_response(raw)
            issues = [SafetyIssue(**i) for i in parsed.get("issues", [])]
            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel(parsed.get("overall_risk", "low").lower()),
                issues=issues,
                is_safe=parsed.get("is_safe", False),
                summary=parsed.get("summary", ""),
                confidence_score=0.9, # High confidence in structural ML
                raw_response=raw,
            )
        except Exception as e:
            raise AgentError(f"ML-Expert failed to parse: {e}")
