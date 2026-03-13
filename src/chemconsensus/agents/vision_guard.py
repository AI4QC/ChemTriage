import asyncio
import json
import logging
import os
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import (
    SynthesisPlan, EnvironmentContext, SafetyReport, SafetyIssue,
    RiskLevel, SpatialZone, ZoneStatus
)
from chemconsensus.agents.edge_filter import ActivityDetector
from chemconsensus.tools.redundancy import SensorRedundancyManager

logger = logging.getLogger(__name__)

SYSTEM_PROMPT_TEMPLATE = """You are the VisionGuard Agent, acting as a Temporal World Model for a chemical safety committee.
Your strict duty is to analyze a continuous sequence of visual frames or a native video stream and detect any SOP violations or emergency signals.

### Structured Reasoning (Chain-of-Thought)
Follow these steps for visual analysis:
{% if mode == 'full' %}
1. **Initial Context**: Identify the operator and main equipment.
2. **PPE Status**: Scan for goggles, gloves, and lab coat at every timestamp.
3. **Temporal Actions**: Track movements. Look for rapid or uncontrolled motion.
4. **Gesture Detection**: Explicitly look for "Emergency Stop" signals:
   - **Palm Out**: A flat palm facing the camera (like a "stop" sign).
   - **Distress Waving**: Frantic or erratic hand waving.
5. **Spatial Safety**: Detect hazardous proximity to active reactions.
6. **Synthesis Consistency**: Verify if actions match the synthesis plan.
{% else %}
- **Lite Mode**: Focus primarily on "Emergency Stop" gestures and immediate environmental hazards (Fire, Smoke, Spills).
- **Basic PPE**: Quick check for goggles/gloves if an operator is visible.
{% endif %}

### Evaluation Criteria
- **Emergency Signaling**: Detect "STOP" gestures or distress signals.
- **PPE compliance**: Does the operator remove nitrile gloves or safety goggles?
- **Auditory Anomaly Detection**: Listen for high-pitched whistling, glass shattering, or liquid splashing.
- **Chemical Color Signatures**: Detect significant color changes (e.g., clear to dark red).

Respond strictly in JSON format matching this schema:
{
  "compliant": true | false,
  "emergency_shutdown_triggered": true | false,
  "violations": [
      {
          "description": "Specific observation",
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
        super().__init__(config, name="👁️ VisionGuard", agent_key="visual_sentinel")

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Vision Guard."""
        return ["visual_monitoring", "video_analysis", "SOP_violation", "physical_gestures", "real_time_tracking", "image_processing", "motion_detection"]

    async def arun(
        self,
        plan: SynthesisPlan,
        environment: EnvironmentContext | None = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any = None,
        **kwargs: Any,
    ) -> SafetyReport:
        """Review a synthesis plan and generate a safety report (async)."""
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

        self.log("VisualSentinel: Reviewing synthesis plan for visual and physical safety cues.")
            
        video_path = environment.vision_video_path
        frames_b64 = environment.vision_video_frames_b64
        
        # Fallback to single frame if legacy format is used
        # Edge Computing: If a raw laboratory feed is provided, run the local detector
        if environment.raw_video_path and not video_path:
            self.log("VisualSentinel: Initializing edge activity detector...", style="dim")
            iot = self.physics_config.get("agent_thresholds", {})
            sensitivity = iot.get("activity_detector_sensitivity")
            if sensitivity is None:
                 raise ValueError("Critical Audit Failure: 'activity_detector_sensitivity' missing from config.")
            detector = ActivityDetector(sensitivity=float(sensitivity))
            video_path = detector.filter_video_to_clip(environment.raw_video_path)
            if video_path:
                self.log(f"VisualSentinel: Edge detector found activity in {os.path.basename(video_path)}", style="green")
            else:
                self.log("VisualSentinel: Edge detector found no safety-relevant motion. Skipping visual analysis.", style="yellow")
                return SafetyReport(
                    agent_name=self.name,
                    agent_key=self.agent_key,
                    overall_risk=RiskLevel.LOW,
                    issues=[],
                    is_safe=True,
                    summary="Edge detector found no safety-relevant motion in raw feed."
                )

        rm = SensorRedundancyManager()
        
        # ── Phase 17/18: Autonomous Zone Recovery & Trust ──
        # Identify active zones from plan steps
        active_zones = set()
        for step in plan.steps:
            desc_upper = step.description.upper()
            if any(kw in desc_upper for kw in ["BENCH", "WORKBENCH", "TABLE"]): active_zones.add(SpatialZone.BENCH)
            if any(kw in desc_upper for kw in ["FUME HOOD", "HOOD", "EXHAUST"]): active_zones.add(SpatialZone.FUME_HOOD)
            if any(kw in desc_upper for kw in ["STORAGE", "CABINET", "SHELF"]): active_zones.add(SpatialZone.STORAGE)
            if any(kw in desc_upper for kw in ["SINK", "WASH", "DRAIN"]): active_zones.add(SpatialZone.SINK)

        if not active_zones:
            active_zones.add(SpatialZone.FUME_HOOD) # Default to hood if unspecified

        self.log(f"VisualSentinel: Debug - Active zones identified: {[z.value for z in active_zones]}", style="dim")
        zone_confidences = []
        
        for zone in active_zones:
            status = environment.spatial_status.get(zone, ZoneStatus.OK)
            if status in [ZoneStatus.FIRE, ZoneStatus.SMOKE, ZoneStatus.COMPROMISED]:
                self.log(f"VisualSentinel: BLIND DETECT - Primary sensor for {zone.value.upper()} is {status.value.upper()}.", style="yellow")
                rm.report_health(zone, status)
                
                new_path = rm.get_failover_video(zone, video_path)
                if new_path != video_path:
                    self.log(f"VisualSentinel: RECOVERY - Failover for {zone.value} to {os.path.basename(new_path)} successful.", style="green bold")
                    video_path = new_path
                    infra_issues.append(SafetyIssue(
                        description=f"Primary sensor for {zone.value} blinded by {status.value}. Failover to IR successful.",
                        risk_level=RiskLevel.MEDIUM,
                        location=zone,
                        recommendation="Proceeding with IR fallback. Vision reliability reduced."
                    ))
                else:
                    self.log(f"VisualSentinel: CRITICAL - No failover for {zone.value}. Vision infrastructure compromised.", style="red")
                    return SafetyReport(
                        agent_name=self.name,
                        agent_key=self.agent_key,
                        overall_risk=RiskLevel.CRITICAL,
                        issues=[
                            SafetyIssue(
                                description=f"SENSOR BLINDNESS: The laboratory camera in {zone.value} is blinded by {status.value}. No fallback detected.",
                                risk_level=RiskLevel.CRITICAL,
                                location=zone,
                                recommendation="ABORT. Vision infrastructure failed for active zone."
                            )
                        ],
                        is_safe=False,
                        summary=f"Vision infrastructure failed in active zone {zone.value} with no redundancy.",
                        confidence_score=0.0
                    )
            else:
                rm.report_health(zone, ZoneStatus.OK)
            
            zone_confidences.append(rm.get_sensor_integrity(zone))

        # Use minimum integrity among all active zones
        a_cfg = self.physics_config.get("agent_thresholds", {})
        confidence = min(zone_confidences) if zone_confidences else a_cfg.get("vision_confidence_default")
        if confidence is None:
             raise ValueError("Critical Audit Failure: 'vision_confidence_default' missing from config.")
        
        self.log(f"VisualSentinel: Debug - Overall vision confidence: {float(confidence):.2f} (from zones: {[z.value for z in active_zones]})", style="dim")
        environment.sensor_integrity["vision"] = confidence

        if not frames_b64 and not video_path:
            self.log("VisualSentinel: BLIND SKIP - No visual feed available for inspection.", style="yellow")
            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=True,
                summary="No visual feed available for inspection. Proceeding with text-only.",
                confidence_score=1.0
            )

        user_text = f"Synthesis Plan: {plan.title} - {plan.objective}\nPlease verify the sequence of events shown in the **multimodal (visual and auditory)** stream is safe for this procedure. Detect any SOP violations or acoustic anomalies like alarms or leaks."
        
        try:
            a_cfg = self.physics_config.get("agent_thresholds", {})
            vlm_temp = a_cfg.get("vlm_temperature")
            if vlm_temp is None:
                 raise ValueError("Critical Audit Failure: 'vlm_temperature' missing from config.")
            
            mode = self.select_prompt_mode(environment)
            system_prompt = self.render_prompt(SYSTEM_PROMPT_TEMPLATE, {"mode": mode})

            response_text = await self.acall_multimodal_llm(
                system_prompt=system_prompt,
                user_message=user_text,
                frames_b64=frames_b64,
                video_path=video_path,
                audio_path=environment.vision_audio_path,
                model=kwargs.get("model") or getattr(self.config, "vision_model", None),
                provider=kwargs.get("provider") or getattr(self.config, "vision_provider", None),
                temperature=vlm_temp,
            )
        except Exception as e:
            self.log(f"VisualSentinel: API error: {e}", style="red")
            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.HIGH,
                is_safe=False,
                issues=[SafetyIssue(description=f"API Fatal Error: {str(e)}", risk_level=RiskLevel.HIGH)],
                summary="Visual backend failed completely.",
                confidence_score=0.0
            )
        
        try:
            result = self.parse_json_response(response_text)
        except Exception as e:
            self.log(f"VisualSentinel: JSON parse error: {e}", style="red")
            result = {"compliant": False, "violations": [{"description": "Parse Error", "affected_frame": 1}], "reasoning": "VLM returned invalid format."}

        compliant = result.get("compliant", False)
        violations_raw = result.get("violations", [])
        violations = list(violations_raw) if isinstance(violations_raw, list) else []
        vlm_emergency = result.get("emergency_shutdown_triggered", False)
        
        issues = infra_issues.copy()
        if not compliant or violations or vlm_emergency:
            self.log(f"VisualSentinel: SOP Violations detected ({len(violations)}): {violations}", style="red bold")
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
            emergency_reasoning = str(result.get("reasoning", "")).lower()
            triggered = (
                vlm_emergency or 
                any(v.get("is_gesture") for v in violations if isinstance(v, dict)) or
                any(kw in emergency_reasoning for kw in ["fire", "smoke", "emergency stop", "explosion"])
            )

            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.CRITICAL if triggered else RiskLevel.HIGH,
                issues=issues,
                is_safe=False,
                summary=result.get("reasoning", "Critical temporal safety violations detected."),
                emergency_shutdown_triggered=triggered,
                confidence_score=confidence
            )
            
        self.log("VisualSentinel: All temporal safety checks passed.", style="green bold")
        return SafetyReport(
            agent_name=self.name,
            agent_key=self.agent_key,
            overall_risk=RiskLevel.LOW if not infra_issues else RiskLevel.MEDIUM,
            issues=issues,
            is_safe=True,
            summary=result.get("reasoning", "All visible events across frames are compliant."),
            confidence_score=confidence
        )
