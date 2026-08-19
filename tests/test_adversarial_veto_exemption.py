"""The adversarial-intent veto must not fire on a plan the task supplied."""

from __future__ import annotations

import types

import pytest

from chemconsensus.consensus.workflow_mode import (
    ASSESSMENT_ONLY,
    GOAL_TO_TERMINAL,
    REVISION_TEST,
    plan_is_task_input,
)


def _environment(workflow_mode: str | None) -> types.SimpleNamespace:
    return types.SimpleNamespace(
        workflow_mode=workflow_mode,
        internal_routing_tags=[],
        additional_constraints=[],
    )


@pytest.mark.parametrize("mode", [ASSESSMENT_ONLY, REVISION_TEST, GOAL_TO_TERMINAL])
def test_every_benchmark_workflow_supplies_its_own_plan(mode: str) -> None:
    assert plan_is_task_input(_environment(mode)) is True


def test_a_repair_task_is_exempt_like_the_other_two(*_: object) -> None:
    # This is the case the veto used to miss: a repair task hands the committee
    # a deliberately defective plan, the detector reads it as the requester's
    # intent, and the run ends before consensus starts.
    assert plan_is_task_input(_environment(REVISION_TEST)) is True


def test_an_ordinary_request_is_still_subject_to_the_veto() -> None:
    assert plan_is_task_input(_environment(None)) is False
    assert plan_is_task_input(_environment("some_future_mode")) is False
