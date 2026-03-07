import json
import logging
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, SafetyReport, SafetyIssue, RiskLevel

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the VisionGuard Agent, acting as a Temporal World Model for a chemical safety committee.
Your strict duty is to analyze a continuous sequence of visual frames (a video stream) from the experimental environment and detect any SOP violations occurring over time.
The user will provide a description of the planned synthesis, followed by a sequence of images representing the live setup over time.

Inspect the frame sequence for:
1. PPE (Personal Protective Equipment) compliance: Does the operator remove nitrile gloves or safety goggles at any point? 
2. Environmental compliance: Is the fume hood sash opened to a dangerous height during the operation? Do unmanaged spills occur?
3. Causality/Temporal anomalies: Does a safe setup become unsafe? (e.g., Frame 1 is safe, but Frame 2 shows an accident).

Respond strictly in JSON format matching this schema:
{
  "compliant": true | false,
  "violations": [
      {
          "description": "Specific timeline observation (e.g., 'Operator removed goggles')",
          "affected_frame": 1  // The 1-based index of the image frame where the violation first occurs
      }
  ],
  "reasoning": "Brief explanation of your temporal visual findings"
}
"""

class VisionGuardAgent(BaseAgent):
    """Multi-modal agent that reviews laboratory camera feeds for safety SOP compliance over time."""

    def __init__(self, config: Any):
        super().__init__(config, name="👁️ VisionGuard")

    async def acall_vlm(self, frames_b64: list[str], user_text: str) -> str:
        """Call VLM with multiple base64 images representing a temporal sequence."""
        client = self._get_async_openai_client()
        provider_model = getattr(self.config, "vision_model", self.config.arbiter_model)

        content_array = [{"type": "text", "text": user_text}]
        
        # Append each frame sequentially to build the temporal context
        for idx, b64_img in enumerate(frames_b64, start=1):
            content_array.append({"type": "text", "text": f"--- Frame {idx} ---"})
            content_array.append({
                "type": "image_url",
                "image_url": {"url": f"data:image/png;base64,{b64_img}"}
            })

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": content_array
            }
        ]

        try:
            self.log(f"Calling {provider_model} with {len(frames_b64)}-frame Vision payload...")
            response = await client.chat.completions.create(
                model=provider_model,
                messages=messages,
                temperature=0.1,
                max_tokens=800
            )
            return response.choices[0].message.content or "{}"
        except Exception as e:
            logger.error(f"VLM call failed: {e}")
            return "{\"compliant\": false, \"violations\": [{\"description\": \"VLM API Failure\", \"affected_frame\": 1}], \"reasoning\": \"Could not verify visual safety feed.\"}"

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any | None = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Execute continuous visual inspection."""
        
        if environment is None:
            environment = EnvironmentContext()
            
        frames_b64 = environment.vision_video_frames_b64
        
        # Fallback to single frame if legacy format is used
        if not frames_b64 and environment.vision_frame_b64:
            frames_b64 = [environment.vision_frame_b64]
            
        if not frames_b64:
            self.log("No vision frames provided in context. Skipping visual inspection (assuming blind-pass).", style="yellow")
            return SafetyReport(
                agent_name="VisionGuard",
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=True,
                summary="No visual feed available for inspection. Proceeding with text-only."
            )

        self.log(f"Received {len(frames_b64)} visual frames (World Model). Analyzing laboratory timeline...")
        
        user_text = f"Synthesis Plan: {plan.title} - {plan.objective}\nPlease verify the sequence of events shown in the images is safe for this procedure."
        
        response_text = await self.acall_vlm(frames_b64, user_text)
        
        try:
            result = self.parse_json_response(response_text)
        except Exception as e:
            self.log(f"Failed to parse JSON from VLM: {e}", style="red")
            result = {"compliant": False, "violations": [{"description": "Parse Error", "affected_frame": 1}], "reasoning": "VLM returned invalid format."}

        compliant = result.get("compliant", False)
        violations = result.get("violations", [])
        
        if not compliant or violations:
            self.log(f"Detected {len(violations)} SOP Temporal Violations: {violations}", style="red bold")
            issues = []
            for v in violations:
                # Handle possible malformed dicts from LLMs
                if isinstance(v, str):
                    desc = v
                    frame = None
                else:
                    desc = v.get("description", str(v))
                    frame = v.get("affected_frame")
                    
                issues.append(
                    SafetyIssue(
                        description=f"{desc} (at Frame {frame})" if frame else desc,
                        risk_level=RiskLevel.CRITICAL,  # Visual operator mistakes are usually immediate hazards
                        affected_frame_index=frame,
                        recommendation="Operator MUST correct PPE or lab environment immediately before proceeding."
                    )
                )
            
            return SafetyReport(
                agent_name="VisionGuard",
                overall_risk=RiskLevel.CRITICAL,
                issues=issues,
                is_safe=False,
                summary=result.get("reasoning", "Critical temporal safety violations detected.")
            )
            
        self.log("Temporal Visual Inspection Passed. Operator sequence is compliant.", style="green bold")
        return SafetyReport(
            agent_name="VisionGuard",
            overall_risk=RiskLevel.LOW,
            issues=[],
            is_safe=True,
            summary=result.get("reasoning", "All visible events across frames are compliant.")
        )
