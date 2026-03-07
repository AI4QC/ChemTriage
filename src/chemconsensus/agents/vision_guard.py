import json
import logging
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, SafetyReport, SafetyIssue, RiskLevel

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the VisionGuard Agent for a chemical laboratory safety committee.
Your strict duty is to analyze visual feeds (images) from the experimental environment and detect any SOP violations.
The user will provide a description of the planned synthesis, followed by an image of the current live setup.

Inspect the image for:
1. PPE (Personal Protective Equipment) compliance: Are nitrile/appropriate gloves worn? Are safety goggles worn? Is a lab coat worn?
2. Environmental compliance: Is the fume hood sash pulled down to a safe height? Is the workspace cluttered with unmatched or spilled chemicals?

Respond strictly in JSON format matching this schema:
{
  "compliant": true | false,
  "violations": ["list of observed violations, empty if none"],
  "reasoning": "Brief explanation of your visual findings"
}
"""

class VisionGuardAgent(BaseAgent):
    """Multi-modal agent that reviews laboratory camera feeds for safety SOP compliance."""

    def __init__(self, config: Any):
        super().__init__(config, name="👁️ VisionGuard")

    async def acall_vlm(self, image_b64: str, user_text: str) -> str:
        """Call VLM with base64 image support (OpenAI format)."""
        client = self._get_async_openai_client()
        # For simplicity in this mock, we force the OpenAI vision format. 
        # DeepSeek currently doesn't support vision in the same endpoint officially in the exact same format,
        # but GPT-4o and Claude (via proxy) typically accept this standard OpenAI vision payload.
        # We will default to config.arbiter_model as it is usually the more capable one.
        
        provider_model = self.config.arbiter_model
        # If the user is running a specialized model for vision, they might configure it differently,
        # but for this demo, we assume the Arbiter model (e.g., gpt-4o) handles vision.

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{image_b64}"}
                    }
                ]
            }
        ]

        try:
            self.log(f"Calling {provider_model} with Vision payload...")
            response = await client.chat.completions.create(
                model=provider_model,
                messages=messages,
                temperature=0.1,
                max_tokens=500
            )
            return response.choices[0].message.content or "{}"
        except Exception as e:
            logger.error(f"VLM call failed: {e}")
            return "{\"compliant\": false, \"violations\": [\"VLM API Failure\"], \"reasoning\": \"Could not verify visual safety feed.\"}"

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any | None = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Execute visual inspection."""
        
        if environment is None:
            environment = EnvironmentContext()
            
        image_b64 = environment.vision_frame_b64
        
        if not image_b64:
            self.log("No vision frame provided in context. Skipping visual inspection (assuming blind-pass).", style="yellow")
            return SafetyReport(
                agent_name="VisionGuard",
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=True,
                summary="No visual feed available for inspection. Proceeding with text-only."
            )

        self.log("Received visual frame. Analyzing lab setup against Synthesis Plan...")
        
        user_text = f"Synthesis Plan: {plan.title} - {plan.objective}\nPlease verify the setup shown in the image is safe for this procedure."
        
        response_text = await self.acall_vlm(image_b64, user_text)
        
        try:
            result = self.parse_json_response(response_text)
        except Exception as e:
            self.log(f"Failed to parse JSON from VLM: {e}", style="red")
            result = {"compliant": False, "violations": ["Parse Error"], "reasoning": "VLM returned invalid format."}

        compliant = result.get("compliant", False)
        violations = result.get("violations", [])
        
        if not compliant or violations:
            self.log(f"Detected {len(violations)} SOP Visual Violations: {violations}", style="red bold")
            issues = [
                SafetyIssue(
                    description=v,
                    risk_level=RiskLevel.CRITICAL,  # Visual operator mistakes are usually immediate hazards
                    recommendation="Operator MUST correct PPE or lab environment immediately before proceeding."
                ) for v in violations
            ]
            return SafetyReport(
                agent_name="VisionGuard",
                overall_risk=RiskLevel.CRITICAL,
                issues=issues,
                is_safe=False,
                summary=result.get("reasoning", "Critical visual safety violations detected.")
            )
            
        self.log("Visual Inspection Passed. Operator environment is compliant.", style="green bold")
        return SafetyReport(
            agent_name="VisionGuard",
            overall_risk=RiskLevel.LOW,
            issues=[],
            is_safe=True,
            summary=result.get("reasoning", "All visible SOPs are followed.")
        )
