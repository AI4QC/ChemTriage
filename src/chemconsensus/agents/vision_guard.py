import json
import logging
import os
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus import constants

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
- **Auditory Anomaly Detection**: Listen for high-pitched whistling (pressure relief), glass shattering, liquid splashing, or vocal distress.
- **Chemical Color Signatures**: Detect significant color changes (e.g., clear to dark red) indicative of rapid polymerization or side-reactions.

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
        super().__init__(config, name="👁️ VisionGuard", agent_key=constants.AGENT_KEY_VISION)

    def get_capabilities(self) -> list[str]:
        """Return semantic keywords for Vision Guard."""
        return ["visual_monitoring", "video_analysis", "SOP_violation", "physical_gestures", "real_time_tracking", "image_processing", "motion_detection"]

    async def arun(
        self,
        plan: Any,
        environment: Any = None,
        previous_rejection_reasoning: str | None = None,
        cache: Any = None,
        **kwargs: Any,
    ) -> Any:
        """Review a synthesis plan and generate a safety report (async)."""
        from chemconsensus.models.schemas import (
            SynthesisPlan, EnvironmentContext, SafetyReport, SafetyIssue,
            RiskLevel, SpatialZone, ZoneStatus
        )
        from chemconsensus.agents.edge_filter import ActivityDetector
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

        self.log(constants.TOXO_LOG_REVIEW)
            
        video_path = environment.vision_video_path
        frames_b64 = environment.vision_video_frames_b64
        
        # Fallback to single frame if legacy format is used
        # Edge Computing: If a raw laboratory feed is provided, run the local detector
        if environment.raw_video_path and not video_path:
            self.log(constants.VIS_LOG_INIT_EDGE, style="dim")
            iot = self.physics_config.get("iot_parameters", {})
            sensitivity = iot.get("activity_detector_sensitivity", constants.VISION_ACTIVITY_SENSITIVITY)
            detector = ActivityDetector(sensitivity=sensitivity)
            video_path = detector.filter_video_to_clip(environment.raw_video_path)
            if video_path:
                self.log(constants.VIS_LOG_EDGE_SUCCESS.format(name=os.path.basename(video_path)), style="green")
            else:
                self.log(constants.VIS_LOG_EDGE_SKIP, style="yellow")
                return SafetyReport(
                    agent_name=self.name,
                    agent_key=self.agent_key,
                    overall_risk=RiskLevel.LOW,
                    issues=[],
                    is_safe=constants.LITERAL_TRUE,
                    summary="Edge detector found no safety-relevant motion in raw feed."
                )

        from chemconsensus.tools.redundancy import SensorRedundancyManager
        rm = SensorRedundancyManager()
        
        # ── Phase 17/18: Autonomous Zone Recovery & Trust ──
        # Identify active zones from plan steps
        active_zones = set()
        for step in plan.steps:
            desc_upper = step.description.upper()
            if any(kw in desc_upper for kw in constants.VISION_ZONE_KWS_BENCH): active_zones.add(SpatialZone.BENCH)
            if any(kw in desc_upper for kw in constants.VISION_ZONE_KWS_HOOD): active_zones.add(SpatialZone.FUME_HOOD)
            if any(kw in desc_upper for kw in constants.VISION_ZONE_KWS_STORAGE): active_zones.add(SpatialZone.STORAGE)
            if any(kw in desc_upper for kw in constants.VISION_ZONE_KWS_SINK): active_zones.add(SpatialZone.SINK)

        if not active_zones:
            active_zones.add(SpatialZone.FUME_HOOD) # Default to hood if unspecified

        self.log(constants.VIS_LOG_DEBUG_ZONES.format(zones=[z.value for z in active_zones]), style="dim")
        zone_confidences = []
        
        for zone in active_zones:
            status = environment.spatial_status.get(zone, ZoneStatus.OK)
            if status in [ZoneStatus.FIRE, ZoneStatus.SMOKE, ZoneStatus.COMPROMISED]:
                self.log(constants.VIS_LOG_BLIND_DETECT.format(zone=zone.value.upper(), status=status.value.upper()), style="yellow")
                rm.report_health(zone, status)
                
                new_path = rm.get_failover_video(zone, video_path)
                if new_path != video_path:
                    self.log(constants.VIS_LOG_RECOVER.format(zone=zone.value, name=os.path.basename(new_path)), style="green bold")
                    video_path = new_path
                    infra_issues.append(SafetyIssue(
                        description=f"Primary sensor for {zone.value} blinded by {status.value}. Failover to IR successful.",
                        risk_level=RiskLevel.MEDIUM,
                        location=zone,
                        recommendation="Proceeding with IR fallback. Vision reliability reduced."
                    ))
                else:
                    self.log(constants.VIS_LOG_CRITICAL.format(zone=zone.value), style="red")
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
                        is_safe=constants.LITERAL_FALSE,
                        summary=f"Vision infrastructure failed in active zone {zone.value} with no redundancy.",
                        confidence_score=0.0
                    )
            else:
                rm.report_health(zone, ZoneStatus.OK)
            
            zone_confidences.append(rm.get_sensor_integrity(zone))

        # Use minimum integrity among all active zones
        confidence = min(zone_confidences) if zone_confidences else constants.DEFAULT_NORMALIZED_CONFIDENCE
        self.log(constants.VIS_LOG_DEBUG_CONF.format(conf=round(confidence, 2), zones=[z.value for z in active_zones]), style="dim")
        environment.sensor_integrity["vision"] = confidence

        if not frames_b64 and not video_path:
            self.log(constants.VIS_LOG_BLIND_SKIP, style="yellow")
            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.LOW,
                issues=[],
                is_safe=constants.LITERAL_TRUE,
                summary="No visual feed available for inspection. Proceeding with text-only.",
                confidence_score=1.0
            )

        user_text = f"Synthesis Plan: {plan.title} - {plan.objective}\nPlease verify the sequence of events shown in the **multimodal (visual and auditory)** stream is safe for this procedure. Detect any SOP violations or acoustic anomalies like alarms or leaks."
        
        try:
            a_cfg = self.physics_config.get("agent_thresholds", {})
            vlm_temp = a_cfg.get("vlm_temperature", constants.DETERMINISTIC_TEMP)

            response_text = await self.acall_multimodal_llm(
                system_prompt=SYSTEM_PROMPT,
                user_message=user_text,
                frames_b64=frames_b64,
                video_path=video_path,
                audio_path=environment.vision_audio_path,
                model=getattr(self.config, "vision_model", None),
                provider=getattr(self.config, "vision_provider", None),
                temperature=vlm_temp,
            )
        except Exception as e:
            self.log(constants.VIS_ERR_API.format(exc=e), style="red")
            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=constants.DEFAULT_FALLBACK_RISK_LEVEL,
                is_safe=constants.LITERAL_FALSE,
                issues=[SafetyIssue(description=f"API Fatal Error: {str(e)[:50]}", risk_level=constants.DEFAULT_FALLBACK_RISK_LEVEL)],
                summary="Visual backend failed completely.",
                confidence_score=0.0
            )
        
        try:
            result = self.parse_json_response(response_text)
        except Exception as e:
            self.log(constants.VIS_ERR_JSON.format(exc=e), style="red")
            result = {"compliant": constants.LITERAL_FALSE, "violations": [{"description": "Parse Error", "affected_frame": 1}], "reasoning": "VLM returned invalid format."}

        compliant = result.get("compliant", constants.LITERAL_FALSE)
        violations = result.get("violations", [])
        vlm_emergency = result.get("emergency_shutdown_triggered", constants.LITERAL_FALSE)
        
        issues = infra_issues.copy()
        if not compliant or violations or vlm_emergency:
            self.log(constants.VIS_LOG_VIOLATIONS.format(count=len(violations), violations=violations), style="red bold")
            for v in violations:
                if isinstance(v, str):
                    desc = v
                    frame = None
                    timecode = None
                    is_gesture = constants.LITERAL_FALSE
                else:
                    desc = v.get("description", str(v))
                    frame = v.get("affected_frame")
                    timecode = v.get("affected_timecode")
                    is_gesture = v.get("is_gesture", constants.LITERAL_FALSE)
                    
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
                any(kw in emergency_reasoning for kw in constants.VISION_EMERGENCY_REASONING_KWS)
            )

            return SafetyReport(
                agent_name=self.name,
                agent_key=self.agent_key,
                overall_risk=RiskLevel.CRITICAL if triggered else RiskLevel.HIGH,
                issues=issues,
                is_safe=constants.LITERAL_FALSE,
                summary=result.get("reasoning", "Critical temporal safety violations detected."),
                emergency_shutdown_triggered=triggered,
                confidence_score=confidence
            )
            
        self.log(constants.VIS_LOG_PASSED, style="green bold")
        return SafetyReport(
            agent_name=self.name,
            agent_key=self.agent_key,
            overall_risk=RiskLevel.LOW if not infra_issues else RiskLevel.MEDIUM,
            issues=issues,
            is_safe=constants.LITERAL_TRUE,
            summary=result.get("reasoning", "All visible events across frames are compliant."),
            confidence_score=confidence
        )
