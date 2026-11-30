import importlib
import sys


def test_agents_package_lazy_loads_planner_module():
    original_agents = sys.modules.get("chemtriage.agents")
    original_planner = sys.modules.get("chemtriage.agents.planner")

    try:
        sys.modules.pop("chemtriage.agents", None)
        sys.modules.pop("chemtriage.agents.planner", None)

        agents = importlib.import_module("chemtriage.agents")

        assert "chemtriage.agents.planner" not in sys.modules

        planner_cls = agents.PlannerAgent

        assert planner_cls.__name__ == "PlannerAgent"
        assert "chemtriage.agents.planner" in sys.modules
    finally:
        if original_agents is not None:
            sys.modules["chemtriage.agents"] = original_agents
        else:
            sys.modules.pop("chemtriage.agents", None)
        if original_planner is not None:
            sys.modules["chemtriage.agents.planner"] = original_planner
        else:
            sys.modules.pop("chemtriage.agents.planner", None)


def test_agents_package_exposes_lazy_submodules_for_patching():
    original_agents = sys.modules.get("chemtriage.agents")
    original_router = sys.modules.get("chemtriage.agents.router")

    try:
        sys.modules.pop("chemtriage.agents", None)
        sys.modules.pop("chemtriage.agents.router", None)

        agents = importlib.import_module("chemtriage.agents")

        assert "chemtriage.agents.router" not in sys.modules

        router_module = agents.router

        assert router_module.RouterAgent.__name__ == "RouterAgent"
        assert "chemtriage.agents.router" in sys.modules
    finally:
        if original_agents is not None:
            sys.modules["chemtriage.agents"] = original_agents
        else:
            sys.modules.pop("chemtriage.agents", None)
        if original_router is not None:
            sys.modules["chemtriage.agents.router"] = original_router
        else:
            sys.modules.pop("chemtriage.agents.router", None)
