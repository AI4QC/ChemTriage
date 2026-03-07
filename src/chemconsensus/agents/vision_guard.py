import json
import logging
import os
from typing import Any

from chemconsensus.agents.base import BaseAgent
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext, SafetyReport, SafetyIssue, RiskLevel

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
    """Multi-modal agent that reviews laboratory camera feeds for safety SOP compliance over time."""

    def __init__(self, config: Any):
        super().__init__(config, name="👁️ VisionGuard")

    async def acall_gemini_video(self, video_path: str, user_text: str) -> str:
        """Call Gemini-3.1-Pro (or similar) with a native compressed video file."""
        import time
        try:
            from google import genai
            from google.genai import types
        except ImportError:
            logger.error("google-genai SDK not installed. Please `pip install google-genai`.")
            return '{"compliant": false, "violations": [{"description": "Missing google-genai dependency", "affected_timecode": "00:00"}], "reasoning": "Server misconfigured."}'

        api_key = self.config.google_api_key
        if not api_key:
            return '{"compliant": false, "violations": [{"description": "Missing Google API Key", "affected_timecode": "00:00"}], "reasoning": "Server misconfigured."}'

        # Ensure we default to a standard multimodal gemini model
        provider_model = getattr(self.config, "vision_model", "gemini-2.5-pro") 

        client = genai.Client(api_key=api_key)
        
        self.log(f"Uploading native video to Google Cloud: {os.path.basename(video_path)}...")
        
        try:
            # For purely async environments, google-genai has an async client via client.aio
            # For simulation, we block lightly here or push to a thread:
            uploaded_file = client.files.upload(file=video_path)
            
            # Wait for video processing
            while uploaded_file.state.name == "PROCESSING":
                self.log("Gemini is processing the video file...", style="dim")
                time.sleep(2)
                uploaded_file = client.files.get(name=uploaded_file.name)
            
            if uploaded_file.state.name == "FAILED":
                self.log("Gemini failed to process the video.", style="red")
                return '{"compliant": false, "violations": [{"description": "Video Processing Failed", "affected_timecode": "00:00"}], "reasoning": "API failure."}'

            self.log(f"Native Video processed. Invoking {provider_model} with World Model tracking...")
            
            response = client.models.generate_content(
                model=provider_model,
                contents=[
                    uploaded_file,
                    f"{SYSTEM_PROMPT}\n\n{user_text}"
                ],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    temperature=0.1
                )
            )
            
            return response.text or "{}"
            
        except Exception as e:
            logger.error(f"Gemini Native Video call failed: {e}")
            return f"{{\"compliant\": false, \"violations\": [{{\"description\": \"Gemini API Error: {str(e)[:50]}\", \"affected_timecode\": \"00:00\"}}], \"reasoning\": \"API call failed.\"}}"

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
            
        video_path = environment.vision_video_path
        frames_b64 = environment.vision_video_frames_b64
        
        # Fallback to single frame if legacy format is used
        if not frames_b64 and environment.vision_frame_b64:
            frames_b64 = [environment.vision_frame_b64]
            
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
        
        # Route to Native Video if path provided + provider is Google
        from chemconsensus.config import LLMProvider
        is_google = getattr(self.config, "vision_provider", None) == LLMProvider.GOOGLE
        
        if video_path and is_google:
            self.log(f"Native Video provided. Routing World Model logic to Gemini API...")
            response_text = await self.acall_gemini_video(video_path, user_text)
        elif frames_b64:
            self.log(f"Received {len(frames_b64)} visual frames. Routing to proxy array vision API...")
            response_text = await self.acall_vlm(frames_b64, user_text)
        else:
            # Fallback for mismatched configs
            self.log("Video path provided but Vision Provider is not Google. Cannot process native mp4.", style="red")
            return SafetyReport(
                agent_name="VisionGuard", overall_risk=RiskLevel.CRITICAL, is_safe=False,
                issues=[SafetyIssue(description="Unsupported Video API", risk_level=RiskLevel.CRITICAL)],
                summary="System misconfiguration."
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
