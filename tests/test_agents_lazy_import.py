import importlib
import sys


def test_agents_package_lazy_loads_planner_module():
    sys.modules.pop("chemconsensus.agents", None)
    sys.modules.pop("chemconsensus.agents.planner", None)

    agents = importlib.import_module("chemconsensus.agents")

    assert "chemconsensus.agents.planner" not in sys.modules

    planner_cls = agents.PlannerAgent

    assert planner_cls.__name__ == "PlannerAgent"
    assert "chemconsensus.agents.planner" in sys.modules


def test_agents_package_exposes_lazy_submodules_for_patching():
    sys.modules.pop("chemconsensus.agents", None)
    sys.modules.pop("chemconsensus.agents.router", None)

    agents = importlib.import_module("chemconsensus.agents")

    assert "chemconsensus.agents.router" not in sys.modules

    router_module = agents.router

    assert router_module.RouterAgent.__name__ == "RouterAgent"
    assert "chemconsensus.agents.router" in sys.modules
