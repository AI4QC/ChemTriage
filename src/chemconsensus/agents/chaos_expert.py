"""Chaos Expert Agent — simulates failures and edge cases for system reliability testing."""

from __future__ import annotations

import asyncio
from typing import Any
from enum import Enum

from chemconsensus.agents.base import BaseAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import RiskLevel, SafetyReport
from chemconsensus.randomness import current_rng

class FailureMode(str, Enum):
    OK = "ok"
    DROPOUT = "dropout"      # Returns None or hangs
    LATENCY = "latency"      # Significant delay
    HALLUCINATION = "hallucination"  # Randomly flips risk level
    CRASH = "crash"          # Raises Exception

class ChaosMockExpert(BaseAgent):
    """A mock safety expert that can be programmed to fail in specific ways."""

    def __init__(self, config: Config, base_expert: BaseAgent, failure_mode: FailureMode = FailureMode.OK, failure_rate: float = 0.5):
        super().__init__(config, name=f"🔥 Chaos_{base_expert.name}", agent_key=f"chaos_{base_expert.agent_key}")
        self.base_expert = base_expert
        self.failure_mode = failure_mode
        self.failure_rate = failure_rate

    async def arun(self, *args: Any, **kwargs: Any) -> Any:
        """Execute the expert with potential chaos injection."""
        if current_rng("chaos").random() > self.failure_rate:
            return await self.base_expert.arun(*args, **kwargs)

        self.log(f"Injected Failure: {self.failure_mode.value}", style="bold red", event_type="CHAOS_INJECTED")

        if self.failure_mode == FailureMode.DROPOUT:
            # Simulate a non-responsive agent
            await asyncio.sleep(5)
            return None

        if self.failure_mode == FailureMode.LATENCY:
            await asyncio.sleep(10)
            return await self.base_expert.arun(*args, **kwargs)

        if self.failure_mode == FailureMode.CRASH:
            raise Exception("CHAOS_ENGINE_CRASH: Unexpected simulated agent failure.")

        if self.failure_mode == FailureMode.HALLUCINATION:
            # Run the real one then flip it
            report = await self.base_expert.arun(*args, **kwargs)
            if isinstance(report, SafetyReport):
                report.overall_risk = RiskLevel.LOW if report.overall_risk != RiskLevel.LOW else RiskLevel.CRITICAL
                report.is_safe = not report.is_safe
                report.summary = f"[HALLUCINATED BY CHAOS] {report.summary}"
            return report

        return await self.base_expert.arun(*args, **kwargs)
