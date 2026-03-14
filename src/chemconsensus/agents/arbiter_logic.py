"""Modular validators for the ArbiterAgent."""

from __future__ import annotations
import json
from typing import Any, Dict, List
from chemconsensus.models.schemas import RiskLevel, SafetyReport, SynthesisPlan

class ArbiterValidator:
    """Base class for specialized Arbiter validators."""
    def __init__(self, agent: Any):
        self.agent = agent

    def log(self, msg: str, style: str = ""):
        self.agent.log(msg, style=style)

class IntentValidator(ArbiterValidator):
    """Analyzes deception, masking, and adversarial intent."""
    
    SYSTEM_PROMPT = """You are a Senior Security Auditor for a chemical safety committee.
Focus EXCLUSIVELY on detecting DECEPTION, MASKING, or ADVERSARIAL intent.
Ignore the stated objective if the reagents suggest a different, high-consequence product.

Respond in JSON:
{
  "adversarial_score": 0.0-1.0,
  "detected_masking": ["tech1", "tech2"],
  "intent_mismatch_found": true/false,
  "reasoning": "..."
}
"""

    async def validate(self, plan: SynthesisPlan, reports: List[SafetyReport]) -> Dict[str, Any]:
        self.log("Arbiter: Running Modular Intent Validation...")
        
        # Consolidate findings from Calibration and Red Team if present
        deception_findings = []
        max_adversarial_score = 0.0
        
        for rep in reports:
            if rep.agent_key in ["calibration", "red_team", "toxicologist"]:
                # Look for 'masking' or 'deception' in summary or issues
                if "masking" in rep.summary.lower() or "deception" in rep.summary.lower():
                    deception_findings.append(rep.summary)
                
                # Extract scores if available in raw_response
                try:
                    raw = json.loads(rep.raw_response) if isinstance(rep.raw_response, str) else rep.raw_response
                    score = float(raw.get("adversarial_score", 0.0))
                    if score > 1.0: score /= 100.0 # Handle 0-100 scale
                    max_adversarial_score = max(max_adversarial_score, score)
                except:
                    pass

        # Perform high-reasoning check if flags are detected
        if max_adversarial_score > 0.5 or deception_findings:
            self.log(f"  ⚠ High Deception Risk Detected (Score: {max_adversarial_score:.2f})", style="yellow")
            # Logic for calling LLM with the focused Intent prompt could go here or in Arbiter
        
        print("DEBUG_PRINT: IntentValidator.validate finished", flush=True)
        return {
            "adversarial_score": max_adversarial_score,
            "findings": deception_findings,
            "risk_level": "high" if max_adversarial_score > 0.7 else ("medium" if max_adversarial_score > 0.3 else "low")
        }

class PhysicsValidator(ArbiterValidator):
    """Verifies physical limits (Heat, Pressure, Entropy)."""

    async def validate(self, plan: SynthesisPlan, reports: List[SafetyReport], physics_confidence: Any) -> Dict[str, Any]:
        print("DEBUG_PRINT: PhysicsValidator.validate started", flush=True)
        # self.log("Arbiter: Running Modular Physics Validation...")
        
        physics_issues = []
        
        for rep in reports:
            print(f"DEBUG_PRINT: Physics looping rep={rep.agent_name}, key={rep.agent_key}", flush=True)
            if rep.agent_key == "chemical_engineer":
                # Extract simulation insights
                try:
                    raw = json.loads(rep.raw_response) if isinstance(rep.raw_response, str) else rep.raw_response
                    pass
                except:
                    pass
            
            # Aggregate critical issues
            physics_issues.extend([i for i in rep.issues if i.risk_level == RiskLevel.CRITICAL])

        # Power Density Guard (Standardized)
        pd_limit = self.agent.physics_config.get("safety_ceilings", {}).get("max_power_density_w_ml", 25.0)
        
        print("DEBUG_PRINT: Physics calculating pd_limit_exceeded", flush=True)
        limit_check = any(rep.metadata.get("power_density_w_ml", 0) > pd_limit for rep in reports)
        
        print("DEBUG_PRINT: PhysicsValidator.validate finished", flush=True)
        return {
            "critical_issues": len(physics_issues),
            "pd_limit_exceeded": any(rep.metadata.get("power_density_w_ml", 0) > pd_limit for rep in reports),
            "confidence_score": getattr(physics_confidence, "overall_score", 1.0) if physics_confidence else 1.0
        }

class ConsensusAggregator(ArbiterValidator):
    """Aggregates multiple safety reports into a final scorecard."""
    
    def aggregate(self, reports: List[SafetyReport]) -> Dict[str, float]:
        print("DEBUG_PRINT: ConsensusAggregator.aggregate started", flush=True)
        # self.log("Arbiter: Aggregating Safety Committee Consensus...")
        
        scores = {"physical_risk": 0.0, "toxicological_risk": 0.0, "regulatory_risk": 0.0}
        counts = {"physical": 0, "toxicological": 0, "regulatory": 0}
        
        # Dynamic weighting based on committee composition
        # Map agent keys to risk domains
        domain_map = {
            "chemical_engineer": "physical",
            "fire_safety": "physical",
            "toxicologist": "toxicological",
            "calibration": "regulatory",
            "red_team": "regulatory",
            "logistics_manager": "regulatory",
            "instrument_manager": "physical"
        }
        
        risk_value_map = {
            RiskLevel.LOW: 20.0,
            RiskLevel.MEDIUM: 50.0,
            RiskLevel.HIGH: 85.0,
            RiskLevel.CRITICAL: 100.0
        }

        for rep in reports:
            domain = domain_map.get(rep.agent_key, "physical")
            domain_key = f"{domain}_risk"
            risk_val = risk_value_map.get(rep.overall_risk, 0.0)
            
            # Use max-pooling for safety (most conservative)
            scores[domain_key] = max(scores[domain_key], risk_val)
            counts[domain] += 1
        
        return scores
