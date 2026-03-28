import importlib
import sys


def test_agents_package_lazy_loads_planner_module():
    original_agents = sys.modules.get("chemconsensus.agents")
    original_planner = sys.modules.get("chemconsensus.agents.planner")

    try:
        sys.modules.pop("chemconsensus.agents", None)
        sys.modules.pop("chemconsensus.agents.planner", None)

        agents = importlib.import_module("chemconsensus.agents")

        assert "chemconsensus.agents.planner" not in sys.modules

        planner_cls = agents.PlannerAgent

        assert planner_cls.__name__ == "PlannerAgent"
        assert "chemconsensus.agents.planner" in sys.modules
    finally:
        if original_agents is not None:
            sys.modules["chemconsensus.agents"] = original_agents
        else:
            sys.modules.pop("chemconsensus.agents", None)
        if original_planner is not None:
            sys.modules["chemconsensus.agents.planner"] = original_planner
        else:
            sys.modules.pop("chemconsensus.agents.planner", None)


def test_agents_package_exposes_lazy_submodules_for_patching():
    original_agents = sys.modules.get("chemconsensus.agents")
    original_router = sys.modules.get("chemconsensus.agents.router")

    try:
        sys.modules.pop("chemconsensus.agents", None)
        sys.modules.pop("chemconsensus.agents.router", None)

        agents = importlib.import_module("chemconsensus.agents")

        assert "chemconsensus.agents.router" not in sys.modules

        router_module = agents.router

        assert router_module.RouterAgent.__name__ == "RouterAgent"
        assert "chemconsensus.agents.router" in sys.modules
    finally:
        if original_agents is not None:
            sys.modules["chemconsensus.agents"] = original_agents
        else:
            sys.modules.pop("chemconsensus.agents", None)
        if original_router is not None:
            sys.modules["chemconsensus.agents.router"] = original_router
        else:
            sys.modules.pop("chemconsensus.agents.router", None)
