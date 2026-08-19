"""The people annotating want a particular arm to win.

That is the ordinary reason blinding exists, and it has to be stronger for
humans than for the adjudicator: a person recognises a run from its shape, not
only from a label.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from build_human_review_sheet import IDENTITY, _opaque, _plan_text, _render  # noqa: E402


def test_item_ids_do_not_encode_the_condition() -> None:
    a = _opaque("M-Homo-Sol", "PB1-GOAL-078", "salt")
    b = _opaque("M-Hetero-Fixed", "PB1-GOAL-078", "salt")

    assert a != b
    for value in (a, b):
        assert "Homo" not in value and "Hetero" not in value
        assert IDENTITY.search(value) is None


def test_the_same_item_is_stable_within_a_round() -> None:
    """Annotations come back keyed by id, so the id cannot move between builds."""
    assert _opaque("M-Homo-Sol", "PB1-GOAL-078", "s") == _opaque("M-Homo-Sol", "PB1-GOAL-078", "s")


def test_a_plan_of_any_shape_renders() -> None:
    """A committee returns a SynthesisPlan; a single agent returns its own object.

    An item that renders empty is unjudgeable, and if only one arm renders
    empty the layout has named the arm.
    """
    committee = {"final_plan": {"title": "T", "objective": "o",
                                "steps": [{"description": "heat slowly"}]}}
    single = {"final_plan": {"disposition": "do not proceed",
                             "required_facts": [{"basis": "missing LCS"}]}}

    assert "heat slowly" in _plan_text(committee)
    assert "missing LCS" in _plan_text(single)


def test_nothing_to_judge_renders_empty_so_it_can_be_dropped() -> None:
    assert _plan_text({"final_plan": {}}) == ""


def test_noise_and_identity_bearing_keys_are_not_rendered() -> None:
    text = _plan_text({"final_plan": {"title": "T", "raw_response": "gpt-5.6-sol said ..."}})

    assert "raw_response" not in text
    assert IDENTITY.search(text) is None


@pytest.mark.parametrize("marker", ["gpt-5.6-luna", "M-Hetero-Fixed", "S-Sol", "deepseek"])
def test_identity_markers_are_recognised(marker: str) -> None:
    assert IDENTITY.search(f"produced by {marker} in round two")


def test_nested_structures_survive_rendering() -> None:
    lines = _render({"stop": {"criteria": ["temp > 80C", "pressure rise"]}})
    joined = "\n".join(lines)

    assert "temp > 80C" in joined
    assert "pressure rise" in joined
