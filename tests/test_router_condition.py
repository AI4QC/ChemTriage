"""A router is other conditions in an order, and must stay tied to them."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from benchmark_profiles import PROFILES, BenchmarkProfile  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "normalizer", SCRIPTS / "plan_benchmark_result_normalizer.py")
normalizer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(normalizer)


def test_the_router_names_conditions_that_actually_exist() -> None:
    """Naming the stages rather than restating their models is the point: a
    router that drifted away from the arms it is compared against would be
    measuring something else."""
    router = PROFILES["R-Disagree"]
    router.validate()
    assert router.system == "router"
    for stage in router.router_stages:
        assert stage in PROFILES, stage
    assert PROFILES[router.router_stages[-1]].system == "chemtriage"
    assert all(PROFILES[s].system == "single-agent"
               for s in router.router_stages[:-1])


def test_the_stages_are_part_of_the_condition_fingerprint() -> None:
    """Otherwise a resume would happily reuse raw records produced by a router
    that escalated somewhere else."""
    assert PROFILES["R-Disagree"].fingerprint()["router_stages"] == [
        "S-Luna", "S-Terra", "M-Hetero-Fixed"]


def test_a_router_cannot_also_pin_models() -> None:
    with pytest.raises(ValueError):
        BenchmarkProfile(name="bad", system="router", description="",
                         router_stages=("S-Luna", "S-Terra", "M-Hetero-Fixed"),
                         single_agent_model="openai/gpt-5.6-luna").validate()


def test_a_router_needs_something_to_escalate_to() -> None:
    with pytest.raises(ValueError):
        BenchmarkProfile(name="bad", system="router", description="",
                         router_stages=("S-Luna",)).validate()


def test_the_normalizer_follows_the_path_the_router_took() -> None:
    """The shape of a router's output is whichever stage answered, so the marker
    decides. It is kept on the prediction because a router's accuracy cannot be
    read without knowing how often it escalated."""
    from plan_benchmark_baseline_adapter import load_jsonl
    runtime = (SCRIPTS.parent / "data/scientific_safety/plan_benchmark_v1/source_bound/"
               "h3_publication/runtime/goal_to_terminal/h3_publication_source_bound.jsonl")
    sample = load_jsonl(runtime)[0]
    agreed = {"terminal_decision": "approve", "reasoning": "cheap models agreed",
              "router": {"path": "agreed", "consulted": ["S-Luna", "S-Terra"]}}
    prediction = normalizer.normalize_output("router", sample, agreed,
                                             run_metadata={})
    assert prediction["run_metadata"]["router"]["path"] == "agreed"
    assert prediction["terminal_decision"] == "approve"
