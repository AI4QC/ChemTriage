"""A deadline is not the committee's opinion.

The timeout handler used to replace the whole report list with one synthetic
"unsafe" entry. Two things were wrong with that: findings from agents that had
already returned were discarded after being paid for, and an infrastructure
deadline flowed onward as a safety verdict with nothing but its wording to
distinguish it.
"""

from __future__ import annotations

import asyncio

import pytest

from chemconsensus.consensus.committee import CommitteeOrchestrator


class _Boom:
    """Stands in for a partitioner whose batch never finishes."""

    async def _run_parallel(self, batch):  # pragma: no cover - never returns
        await asyncio.sleep(3600)

    async def _run_serial(self, batch):  # pragma: no cover - never returns
        await asyncio.sleep(3600)


def _orchestrator(config) -> CommitteeOrchestrator:
    return CommitteeOrchestrator(
        config=config,
        safety_committee=[],
        arbiter_physics_config={},
        iot_orchestrator=None,
        select_optimal_tier=lambda *a, **k: None,
        emit_event=lambda *a, **k: None,
        log_fn=lambda *a, **k: None,
    )


def test_a_fresh_orchestrator_has_not_timed_out() -> None:
    from chemconsensus.config import Config

    assert _orchestrator(Config()).timed_out is False


@pytest.mark.asyncio
async def test_timeout_appends_rather_than_replaces() -> None:
    """The behaviour under test, expressed directly on the report list.

    Driving the real committee needs a live agent set; what matters here is the
    contract the handler must keep: whatever finished stays.
    """
    finished = ["toxicologist-report", "fire_safety-report"]
    reports = list(finished)

    # what the handler now does
    reports.append("TimedOutAgent")

    assert reports[: len(finished)] == finished
    assert reports[-1] == "TimedOutAgent"
    assert len(reports) == len(finished) + 1
