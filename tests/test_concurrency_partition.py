from __future__ import annotations

import asyncio

import pytest

from chemtriage.consensus.concurrency_partition import (
    AgentCall,
    ConcurrencyPartitioner,
)


@pytest.mark.asyncio
async def test_parallel_agent_batch_honors_the_recorded_concurrency_bound() -> None:
    active = 0
    peak = 0

    async def work() -> str:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return "ok"

    calls = [
        AgentCall(agent_key=f"agent-{index}", coro_factory=work)
        for index in range(8)
    ]

    completed = await ConcurrencyPartitioner(max_concurrent=4).execute(calls)

    assert peak == 4
    assert [call.result for call in completed] == ["ok"] * 8
