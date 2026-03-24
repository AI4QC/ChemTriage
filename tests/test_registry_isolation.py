import pytest
from chemconsensus.agents.registry import AgentRegistry

def test_registry_singleton():
    r1 = AgentRegistry()
    r2 = AgentRegistry()
    assert r1 is r2
    assert id(r1._experts) == id(r2._experts)

def test_registry_reset_isolation():
    r1 = AgentRegistry()
    r1._experts["test_agent"] = "TestValue"
    
    AgentRegistry.reset()
    
    r2 = AgentRegistry()
    assert r1 is not r2
    assert "test_agent" not in r2._experts
    assert r2._experts # Default experts should be re-registered
