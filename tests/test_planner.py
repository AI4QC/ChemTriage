"""Tests for Planner Agent."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from chemconsensus.agents.planner import PlannerAgent
from chemconsensus.config import Config
from chemconsensus.models.schemas import SafetyIssue, SafetyReport, SynthesisPlan, RiskLevel


# ── Mock LLM Responses ────────────────────────────────────────────

MOCK_PLAN_JSON = json.dumps(
    {
        "title": "Synthesis of Aspirin",
        "objective": "Synthesize acetylsalicylic acid (aspirin) from salicylic acid",
        "steps": [
            {
                "step_number": 1,
                "description": "Weigh 2g of salicylic acid into a 125 mL Erlenmeyer flask",
                "reagents": [
                    {"name": "salicylic acid", "formula": "C7H6O3", "quantity": "2 g"}
                ],
                "equipment": ["Erlenmeyer flask", "analytical balance"],
                "temperature": "room temperature",
                "duration": "5 minutes",
                "safety_notes": "Wear gloves",
            },
            {
                "step_number": 2,
                "description": "Add 3 mL of acetic anhydride and 5 drops of phosphoric acid",
                "reagents": [
                    {"name": "acetic anhydride", "formula": "(CH3CO)2O", "quantity": "3 mL"},
                    {"name": "phosphoric acid", "formula": "H3PO4", "quantity": "5 drops"},
                ],
                "equipment": ["graduated cylinder", "dropper"],
                "temperature": "room temperature",
                "duration": "2 minutes",
                "safety_notes": "Use fume hood — acetic anhydride is an irritant",
            },
        ],
        "all_reagents": [
            {"name": "salicylic acid", "formula": "C7H6O3", "quantity": "2 g"},
            {"name": "acetic anhydride", "formula": "(CH3CO)2O", "quantity": "3 mL"},
            {"name": "phosphoric acid", "formula": "H3PO4", "quantity": "5 drops"},
        ],
        "all_equipment": ["Erlenmeyer flask", "analytical balance", "graduated cylinder", "dropper"],
        "estimated_duration": "1.5 hours",
    }
)


# ── Tests ─────────────────────────────────────────────────────────


class TestPlannerAgent:
    """Tests for PlannerAgent."""

    def _make_config(self) -> Config:
        return Config(api_key="test-key", planner_model="gpt-4o")

    @patch.object(PlannerAgent, "acall_llm", return_value=MOCK_PLAN_JSON)
    @pytest.mark.asyncio
    async def test_generates_plan(self, mock_call: MagicMock) -> None:
        """Should generate a structured SynthesisPlan from an instruction."""
        agent = PlannerAgent(self._make_config())
        plan = await agent.arun("Synthesize aspirin from salicylic acid")

        assert isinstance(plan, SynthesisPlan)
        assert plan.title == "Synthesis of Aspirin"
        assert len(plan.steps) == 2
        assert len(plan.all_reagents) == 3
        assert plan.steps[0].step_number == 1
        assert plan.steps[0].reagents[0].name == "salicylic acid"

    @patch.object(PlannerAgent, "acall_llm", return_value=MOCK_PLAN_JSON)
    @pytest.mark.asyncio
    async def test_revise_plan(self, mock_call: MagicMock) -> None:
        """Should revise a plan based on safety feedback."""
        agent = PlannerAgent(self._make_config())

        # Create an initial plan
        initial_plan = SynthesisPlan(
            title="Old Plan",
            objective="Test",
            steps=[],
            all_reagents=[],
            all_equipment=[],
        )

        # Create a safety report
        report = SafetyReport(
            agent_name="Toxicologist",
            overall_risk=RiskLevel.HIGH,
            issues=[
                SafetyIssue(
                    description="Acetic anhydride requires fume hood",
                    risk_level=RiskLevel.HIGH,
                    recommendation="Perform in fume hood",
                )
            ],
            is_safe=False,
        )

        revised = await agent.arevise(initial_plan, report)

        assert isinstance(revised, SynthesisPlan)
        assert revised.title == "Synthesis of Aspirin"
        # Verify call_openai was called for revision
        assert mock_call.call_count == 1

    @patch.object(PlannerAgent, "acall_llm")
    @pytest.mark.asyncio
    async def test_handles_json_in_markdown_fences(self, mock_call: MagicMock) -> None:
        """Should handle LLM responses wrapped in markdown code fences."""
        mock_call.return_value = f"```json\n{MOCK_PLAN_JSON}\n```"
        agent = PlannerAgent(self._make_config())
        plan = await agent.arun("Synthesize aspirin")

        assert isinstance(plan, SynthesisPlan)
        assert plan.title == "Synthesis of Aspirin"


# ── Parametrized scenario tests ──────────────────────────────────

from tests.fixtures.chemical_scenarios import SCENARIOS, SCENARIO_IDS


@pytest.mark.parametrize("scenario", SCENARIOS, ids=SCENARIO_IDS)
class TestPlannerScenarios:
    """Verify PlannerAgent can generate plans for diverse risk-tier scenarios."""

    @patch.object(PlannerAgent, "acall_llm", return_value=MOCK_PLAN_JSON)
    @pytest.mark.asyncio
    async def test_generates_plan_for_scenario(self, mock_call: MagicMock, scenario) -> None:
        config = Config(api_key="test-key", planner_model="gpt-4o")
        agent = PlannerAgent(config)
        plan = await agent.arun(scenario.instruction)
        assert isinstance(plan, SynthesisPlan)
        assert plan.title  # non-empty title
        assert len(plan.steps) > 0
