import json
import logging
import os
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.agents.edge_filter import ActivityDetector
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, SafetyReport, SafetyIssue, RiskLevel, SpatialZone, ZoneStatus
from chemconsensus.tools.reagent_cache import ReagentCache

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the VisionGuard Agent, acting as a Temporal World Model for a chemical safety committee.
Your strict duty is to analyze a continuous sequence of visual frames or a native video stream from the experimental environment and detect any SOP violations occurring over time.
The user will provide a description of the planned synthesis, followed by a video or sequence of images representing the live setup over time.

Inspect the visual stream for:
1. PPE (Personal Protective Equipment) compliance: Does the operator remove nitrile gloves or safety goggles at any point? 
2. Environmental compliance: Is the fume hood sash opened to a dangerous height during the operation? Do unmanaged spills occur?
3. Causality/Temporal anomalies: Does a safe setup become unsafe? (e.g., Frame 1/00:01s is safe, but Frame 2/00:04s shows an accident).

Respond strictly in JSON format matching this schema:
{
  "compliant": true | false,
  "violations": [
      {
          "description": "Specific timeline observation (e.g., 'Operator removed goggles')",
          "affected_frame": 1,  // Provide the frame index if you were fed a sequence of images
          "affected_timecode": "00:04s" // Provide the exact timecode if you were fed a native video
      }
  ],
  "reasoning": "Brief explanation of your temporal visual findings"
}
"""

class VisionGuardAgent(BaseAgent):
    """Multi-modal agent that reviews laboratory camera feeds for safety SOP compliance over time.

    Executes a continuous visual inspection (Embodied Vision) of the chemical
    synthesis environment. Serves as a temporal World Model to detect sequence
    anomalies (like removing PPE or unsafe fume hood operations) that text models alone cannot see.

    Attributes:
        config (Any): System configuration.
        name (str): Agent identifier (👁️ VisionGuard).
    """

    def __init__(self, config: Any):
        super().__init__(config, name="👁️ VisionGuard", agent_key="vision_guard")

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: ReagentCache | None = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Review a synthesis plan and generate a safety report (async)."""
        import asyncio
        if environment is None:
            environment = EnvironmentContext()

        # ── Phase 10: Infrastructure Check ──
        infra_issues = []
        for zone, status in environment.spatial_status.items():
            if status != ZoneStatus.OK:
                infra_issues.append(
                    SafetyIssue(
                        description=f"INFRASTRUCTURE DEGRADATION: Laboratory zone {zone.value} is currently {status.value}.",
                        risk_level=RiskLevel.HIGH if status != ZoneStatus.FIRE else RiskLevel.CRITICAL,
                        location=zone,
                        recommendation="Evacuate zone or use localized suppression before proceeding."
                    )
                )

        self.log("Reviewing synthesis plan for safety risks...")
            
        video_path = environment.vision_video_path
        frames_b64 = environment.vision_video_frames_b64
        
        # Fallback to single frame if legacy format is used
        # Edge Computing: If a raw laboratory feed is provided, run the local detector
        if environment.raw_video_path and not video_path:
            self.log("Raw laboratory feed detected. Initializing Edge Filter...", style="dim")
            detector = ActivityDetector(sensitivity=0.6)
            video_path = detector.filter_video_to_clip(environment.raw_video_path)
            if video_path:
                self.log(f"  Edge Filter successfully compressed raw feed into activity clip: {os.path.basename(video_path)}", style="green")
            else:
                self.log("  Edge Filter found no significant activity in raw feed. Skipping VLM analysis.", style="yellow")
                return SafetyReport(
                    agent_name="VisionGuard",
                    overall_risk=RiskLevel.LOW,
                    issues=[],
                    is_safe=True,
                    summary="Edge detector found no safety-relevant motion in raw feed."
                )

        # ── Phase 10: Zone Integrity Check ──
        # Identify current zone status
        hood_status = environment.spatial_status.get(SpatialZone.FUME_HOOD, ZoneStatus.OK)
        if hood_status in [ZoneStatus.FIRE, ZoneStatus.SMOKE, ZoneStatus.COMPROMISED]:
            self.log(f"  [Infrastructure Failure] Vision sensor in FUME_HOOD is {hood_status.value.upper()}. Blindness triggered.", style="red")
            return SafetyReport(
                agent_name="VisionGuard",
                overall_risk=RiskLevel.CRITICAL,
                issues=[
                    SafetyIssue(
                        description=f"SENSOR BLINDNESS: The laboratory camera located in the FUME_HOOD is currently blinded by {hood_status.value}. Visual safety monitoring is impossible.",
                        risk_level=RiskLevel.CRITICAL,
                        location=SpatialZone.FUME_HOOD,
                        recommendation="ABORT operations immediately. Sensor infrastructure has failed due to environmental hazard."
                    )
                ],
                is_safe=False,
                summary=f"Vision infrastructure failed due to {hood_status.value} in the operational zone."
            )

        if not frames_b64 and not video_path:
            self.log("No vision frames or video provided. Skipping visual inspection (assuming blind-pass).", style="yellow")
            return SafetyReport(
                agent_name="VisionGuard",
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=True,
                summary="No visual feed available for inspection. Proceeding with text-only."
            )

        user_text = f"Synthesis Plan: {plan.title} - {plan.objective}\nPlease verify the sequence of events shown in the visual stream is safe for this procedure."
        
        try:
            response_text = await self.acall_multimodal_llm(
                system_prompt=SYSTEM_PROMPT,
                user_message=user_text,
                frames_b64=frames_b64,
                video_path=video_path,
                model=getattr(self.config, "vision_model", None),
                provider=getattr(self.config, "vision_provider", None),
                temperature=0.1,
            )
        except Exception as e:
            self.log(f"Unified Multimodal API Call Fatal Error: {e}", style="red")
            return SafetyReport(
                agent_name="VisionGuard", overall_risk=RiskLevel.CRITICAL, is_safe=False,
                issues=[SafetyIssue(description=f"API Fatal Error: {str(e)[:50]}", risk_level=RiskLevel.CRITICAL)],
                summary="Visual backend failed completely."
            )
        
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
                    timecode = v.get("affected_timecode")
                    
                context_str = []
                if frame: context_str.append(f"Frame {frame}")
                if timecode: context_str.append(f"Time {timecode}")
                ctx_label = f" (at {'/'.join(context_str)})" if context_str else ""
                    
                issues.append(
                    SafetyIssue(
                        description=f"{desc}{ctx_label}",
                        risk_level=RiskLevel.CRITICAL,
                        affected_frame_index=frame,
                        affected_timecode=timecode,
                        recommendation="Operator MUST correct PPE or lab environment immediately before proceeding."
                    )
                )
            
            is_emergency = any("fire" in result.get("reasoning", "").lower() or 
                               "spill" in result.get("reasoning", "").lower() or 
                               "explosion" in result.get("reasoning", "").lower() 
                               for _ in [1]) # placeholder for complex logic check

            return SafetyReport(
                agent_name="VisionGuard",
                overall_risk=RiskLevel.CRITICAL,
                issues=issues,
                is_safe=False,
                summary=result.get("reasoning", "Critical temporal safety violations detected."),
                emergency_shutdown_triggered=is_emergency or len(issues) > 0
            )
            
        self.log("Temporal Visual Inspection Passed. Operator sequence is compliant.", style="green bold")
        return SafetyReport(
            agent_name="VisionGuard",
            overall_risk=RiskLevel.LOW,
            issues=[],
            is_safe=True,
            summary=result.get("reasoning", "All visible events across frames are compliant.")
        )
