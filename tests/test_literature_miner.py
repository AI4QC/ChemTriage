import pytest
import asyncio
from unittest.mock import MagicMock, patch
from chemconsensus.tools.literature_miner import LiteratureMiner
from chemconsensus.tools.rag import COLLECTION_THERMO, COLLECTION_ACCIDENTS

@pytest.mark.asyncio
async def test_traceable_extraction():
    miner = LiteratureMiner()
    
    # Mock RAG snippets with different sources
    thermo_snippet = "[thermo_manual_v1.pdf] The enthalpy of reaction dH = -150.0 kJ/mol was measured."
    accident_snippet = "[accident_report_2024.txt] High exotherm detected. dH := -200.0 kJ/mol estimated from temperature rise."
    
    # We'll test the internal extraction first
    results_thermo = miner.extract_from_snippet(thermo_snippet, collection_hint=COLLECTION_THERMO)
    results_accident = miner.extract_from_snippet(accident_snippet, collection_hint=COLLECTION_ACCIDENTS)
    
    assert len(results_thermo) == 1
    assert results_thermo[0]["parameter"] == "enthalpy_kj_mol"
    assert results_thermo[0]["value"] == -150.0
    assert results_thermo[0]["confidence"] == 0.95
    assert results_thermo[0]["source"] == "thermo_manual_v1.pdf"
    
    assert len(results_accident) == 1
    assert results_accident[0]["parameter"] == "enthalpy_kj_mol"
    assert results_accident[0]["value"] == -200.0
    assert results_accident[0]["confidence"] == 0.70

@pytest.mark.asyncio
async def test_evidence_consolidation():
    miner = LiteratureMiner()
    
    # Mock return values for RAG and search
    thermo_snippets = ["[thermo_db.pdf] dH = -50.0 kJ/mol"]
    accident_snippets = ["[safety_log.txt] dH = -60.0 kJ/mol"]
    lit_text = "Relevant Literature:\n[1] Paper A\n    URL: http://doi.org/123\n    Measured Enthalpy: -55.0 kJ/mol\n\n"

    with patch("chemconsensus.tools.literature_miner.search_synthesis_literature", return_value=lit_text):
        with patch("chemconsensus.tools.literature_miner.search_manuals") as mock_rag:
            # Side effect to return different snippets for different collections
            def rag_side_effect(query, top_k=None, collection_name=None, rag_config=None):
                if collection_name == COLLECTION_THERMO:
                    return thermo_snippets
                if collection_name == COLLECTION_ACCIDENTS:
                    return accident_snippets
                return []
            
            mock_rag.side_effect = rag_side_effect
            
            priors = await miner.get_reaction_priors("Test Reaction")
            
            # Conservative Consensus: Should pick the minimum (most negative/exothermic) value
            # Accident snippet provides -60.0, Thermo provides -50.0. Min is -60.0.
            assert priors["priors"]["enthalpy_kj_mol"] == -60.0
            assert priors["found_count"] == 1 
            
            # Check traceability - should point to accident_report (source of -60.0)
            ev = priors["evidence"][0]
            assert ev["parameter"] == "enthalpy_kj_mol"
            assert ev["value"] == -60.0
            # Source of -60.0 is 'Accident Report' (mocked source logic in literature_miner)
            # Actually search_manuals snippet for COLLECTION_ACCIDENTS was "[safety_log.txt] dH = -60.0 kJ/mol"
            assert ev["source"] == "safety_log.txt"
            assert ev["confidence"] == 0.70
            assert ev["alternatives_count"] == 2 
            assert priors["fidelity"] == "medium" 
