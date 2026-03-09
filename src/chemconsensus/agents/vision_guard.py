import json
import logging
import os
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.agents.edge_filter import ActivityDetector
from chemconsensus.config import Config
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, SafetyReport, SafetyIssue, RiskLevel, SpatialZone, ZoneStatus
from chemconsensus.tools.reagent_cache import ReagentCache

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the VisionGuard Agent, acting as a Temporal World Model for a chemical safety committee.
Your strict duty is to analyze a continuous sequence of visual frames or a native video stream from the experimental environment and detect any SOP violations occurring over time.

### Structured Reasoning (Chain-of-Thought)
Follow these steps for any visual analysis:
1. **Initial Context**: Identify the operator and main equipment in the frame.
2. **PPE Status**: Scan the operator for goggles, gloves, and lab coat at every timestamp.
3. **Temporal Actions**: Track movements of hands and reagents. Look for rapid or uncontrolled motion.
4. **Gesture Detection**: Explicitly look for "Emergency Stop" signals:
   - **Palm Out**: A flat palm facing the camera (like a "stop" sign).
   - **Distress Waving**: Frantic or erratic waving of hands above the head.
5. **Spatial Safety**: Check for "Hazardous Proximity". Humans should not touch active reactions or reach deep into fume hoods without tools.
6. **Synthesis Consistency**: Verify if the operator's actions match the provided synthesis plan.

### Evaluation Criteria
- PPE compliance: Does the operator remove nitrile gloves or safety goggles at any point? 
- Environmental compliance: Is the fume hood sash opened to a dangerous height?
- Emergency Signaling: Detect "STOP" gestures or distress signals.
- Spatial Integrity: Detect hazardous proximity to active chemical sources.

Respond strictly in JSON format matching this schema:
{
  "compliant": true | false,
  "emergency_shutdown_triggered": true | false, // MUST be true if a STOP gesture or fire is detected
  "violations": [
      {
          "description": "Specific observation (e.g., 'Operator removed goggles', 'STOP gesture detected')",
          "affected_frame": 1,
          "affected_timecode": "00:04s",
          "is_gesture": true | false
      }
  ],
  "reasoning": "Detailed explanation of your step-by-step visual findings"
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

    def __init__(self, config: Config):
        super().__init__(config, name="👁️ VisionGuard", agent_key="vision_guard")

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Vision Guard."""
        return ["visual_monitoring", "video_analysis", "SOP_violation", "physical_gestures", "real_time_tracking", "image_processing", "motion_detection"]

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

        # ── Phase 17: Autonomous Zone Recovery ──
        # Instead of failing immediately on blindness, we check if redundancy is available.
        hood_status = environment.spatial_status.get(SpatialZone.FUME_HOOD, ZoneStatus.OK)
        if hood_status in [ZoneStatus.FIRE, ZoneStatus.SMOKE, ZoneStatus.COMPROMISED]:
            self.log(f"  [Blindness Detected] FUME_HOOD is {hood_status.value.upper()}. Checking fallback redundancy...", style="yellow")
            
            from chemconsensus.tools.redundancy import SensorRedundancyManager
            rm = SensorRedundancyManager()
            # Register historical current state
            rm.report_health(SpatialZone.FUME_HOOD, hood_status)
            
            new_path = rm.get_failover_video(SpatialZone.FUME_HOOD, video_path)
            if new_path != video_path:
                self.log(f"  ⚡ AUTO-RECOVERY SUCCESS: Hot-swapping to IR feed: {os.path.basename(new_path)}", style="green bold")
                video_path = new_path
                # We update issues list but allow continuation with the new feed
                infra_issues.append(SafetyIssue(
                    description=f"Primary sensor blinded by {hood_status.value}. Autonomous failover to IR camera successful.",
                    risk_level=RiskLevel.MEDIUM,
                    location=SpatialZone.FUME_HOOD,
                    recommendation="Proceeding with IR fallback. Vision reliability may be reduced."
                ))
            else:
                self.log(f"  [Critical Failure] Vision sensor blinded and no redundancy available.", style="red")
                return SafetyReport(
                    agent_name="VisionGuard",
                    overall_risk=RiskLevel.CRITICAL,
                    issues=[
                        SafetyIssue(
                            description=f"SENSOR BLINDNESS: The laboratory camera located in the FUME_HOOD is currently blinded by {hood_status.value}. No fallback sensor detected.",
                            risk_level=RiskLevel.CRITICAL,
                            location=SpatialZone.FUME_HOOD,
                            recommendation="ABORT operations immediately. Primary and secondary sensing have failed."
                        )
                    ],
                    is_safe=False,
                    summary=f"Vision infrastructure failed due to {hood_status.value} with no redundant failover path."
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
        vlm_emergency = result.get("emergency_shutdown_triggered", False)
        
        if not compliant or violations or vlm_emergency:
            self.log(f"Detected {len(violations)} SOP Temporal Violations: {violations}", style="red bold")
            issues = []
            for v in violations:
                if isinstance(v, str):
                    desc = v
                    frame = None
                    timecode = None
                    is_gesture = False
                else:
                    desc = v.get("description", str(v))
                    frame = v.get("affected_frame")
                    timecode = v.get("affected_timecode")
                    is_gesture = v.get("is_gesture", False)
                    
                context_str = []
                if frame: context_str.append(f"Frame {frame}")
                if timecode: context_str.append(f"Time {timecode}")
                ctx_label = f" (at {'/'.join(context_str)})" if context_str else ""
                
                if is_gesture:
                    desc = f"🚨 USER-INITIATED EMERGENCY STOP: {desc}"

                issues.append(
                    SafetyIssue(
                        description=f"{desc}{ctx_label}",
                        risk_level=RiskLevel.CRITICAL if (is_gesture or vlm_emergency) else RiskLevel.HIGH,
                        affected_frame_index=frame,
                        affected_timecode=timecode,
                        recommendation="ABORT operations. Emergency signal or critical SOP violation detected." if (is_gesture or vlm_emergency) else "Operator MUST correct PPE or lab environment immediately."
                    )
                )
            
            # Final emergency trigger logic
            emergency_reasoning = result.get("reasoning", "").lower()
            triggered = (
                vlm_emergency or 
                any(v.get("is_gesture") for v in violations if isinstance(v, dict)) or
                "fire" in emergency_reasoning or 
                "explosion" in emergency_reasoning or
                "distress" in emergency_reasoning
            )

            return SafetyReport(
                agent_name="VisionGuard",
                overall_risk=RiskLevel.CRITICAL if triggered else RiskLevel.HIGH,
                issues=issues,
                is_safe=False,
                summary=result.get("reasoning", "Critical temporal safety violations detected."),
                emergency_shutdown_triggered=triggered
            )
            
        self.log("Temporal Visual Inspection Passed. Operator sequence is compliant.", style="green bold")
        return SafetyReport(
            agent_name="VisionGuard",
            overall_risk=RiskLevel.LOW,
            issues=[],
            is_safe=True,
            summary=result.get("reasoning", "All visible events across frames are compliant.")
        )
