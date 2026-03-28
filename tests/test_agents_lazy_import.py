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
