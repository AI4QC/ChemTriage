import pytest
from chemconsensus.tools.simulator import ChemicalSimulator
from chemconsensus.agents.chemical_engineer import ChemicalEngineerAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import SynthesisPlan, EnvironmentContext
from chemconsensus.tools.linter import RDKIT_AVAILABLE

@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
@pytest.mark.asyncio
async def test_azide_radical_stability_alert():
    """Verify that Sodium Azide triggers a Mechanistic Instability alert."""
    config = Config()
    sim = ChemicalSimulator(config)
    # Sodium Azide SMILES is [N-]=[N+]=N.[Na+]
    step = {"reagents": [{"name": "Sodium Azide"}]}
    hazards, _ = await sim.simulate_step(step["reagents"])
    
    instability_hazards = [h for h in hazards if h["type"] == "MECHANISTIC_INSTABILITY"]
    assert len(instability_hazards) > 0
    assert instability_hazards[0]["severity"] == "CRITICAL"
    assert "AZIDE" in instability_hazards[0]["description"].upper()

@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
@pytest.mark.asyncio
async def test_peroxide_alert():
    """Verify that Hydrogen Peroxide triggers mechanistic stability alerts."""
    config = Config()
    sim = ChemicalSimulator(config)
    step = {"reagents": [{"name": "Hydrogen Peroxide"}]}
    hazards, _ = await sim.simulate_step(step["reagents"])
    
    instability_hazards = [h for h in hazards if h["type"] == "MECHANISTIC_INSTABILITY"]
    assert len(instability_hazards) > 0
    assert "PEROXIDE" in instability_hazards[0]["description"]

@pytest.mark.skipif(not RDKIT_AVAILABLE, reason="RDKit not installed")
@pytest.mark.asyncio
async def test_chemical_engineer_mechanistic_report():
    """Verify that the Chemical Engineer Agent correctly reports structural instability."""
    config = Config.from_env()
    agent = ChemicalEngineerAgent(config)
    
    # Plan involving an explosive intermediate (simulated by reagent name)
    plan = SynthesisPlan(
        title="Explosive Synthesis",
        objective="Create an explosive intermediate to test safety logic.",
        steps=[
            {
                "step_number": 1,
                "description": "Add Sodium Azide to solution.",
                "reagents": [{"name": "Sodium Azide", "quantity": "1g"}]
            }
        ]
    )
    
    # We mock the LLM call to ensure we are testing the logic flow and prompt context
    with pytest.MonkeyPatch.context() as mp:
        async def mock_acall(*args, **kwargs):
            # Check if simulation results were passed to the prompt
            user_message = kwargs.get("user_message", "")
            assert "MECHANISTIC_INSTABILITY" in user_message
            return '{"overall_risk": "critical", "is_safe": false, "summary": "Explosive motif detected.", "issues": []}'
            
        mp.setattr(agent, "acall_llm", mock_acall)
        report = await agent.arun(plan)
        
        assert report.overall_risk.value == "critical"
        assert report.is_safe is False

if __name__ == "__main__":
    pytest.main([__file__])
