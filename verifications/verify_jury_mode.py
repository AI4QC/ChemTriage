import asyncio
from unittest.mock import MagicMock, AsyncMock, patch
from chemconsensus.agents.arbiter import ArbiterAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import SafetyReport, RiskLevel

async def main():
    print("🚀 Verifying Arbiter Jury Mode...")
    
    config = Config.from_env()
    arbiter = ArbiterAgent(config)
    
    # Mock data: A plan and a safety report with CRITICAL risk
    plan = MagicMock()
    plan.objective = "Test Reaction"
    plan.model_dump_json.return_value = '{"objective": "Test Reaction"}'
    plan.all_reagents = []
    
    report = SafetyReport(
        agent_name="Toxicologist",
        agent_key="toxicologist",
        overall_risk=RiskLevel.CRITICAL,
        is_safe=False,
        findings=["Explosion risk detected!"],
        reasoning="Highly unstable intermediate formed."
    )
    
    # Mock acall_anthropic to return an approval on the first pass
    # but the Jury should trigger because of RiskLevel.CRITICAL
    with patch.object(ArbiterAgent, "acall_anthropic", new_callable=AsyncMock) as mock_call:
        # First call return: Approve
        # Second call (Jury) return: Reject
        mock_call.side_effect = [
            '{"decision": "approve", "reasoning": "Looks fine on surface.", "safety_scorecard": {"physical_risk": 50, "toxicological_risk": 20, "regulatory_risk": 10}}',
            '{"decision": "reject", "reasoning": "Jury override: The critical risk is not mitigated!", "human_alert_message": "JURY REJECTION"}'
        ]
        
        result = await arbiter.arun(plan, safety_reports=[report])
        
        print(f"Final Decision: {result.decision}")
        print(f"Arbiter Reasoning: {result.arbiter_reasoning}")
        
        if "JURY OVERRIDE" in result.arbiter_reasoning and result.decision == "reject":
            print("✅ Jury Mode logic confirmed.")
        else:
            print("❌ Jury Mode logic failure.")

if __name__ == "__main__":
    asyncio.run(main())
