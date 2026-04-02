"""Tests for Pattern 8: Forced Chain-of-Thought Tool Contracts.

Validates that key Pydantic schemas place ``reasoning`` as the first field
in their JSON schema, forcing LLMs to articulate thought before structured output.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from chemconsensus.models.mixins import ReasoningMixin
from chemconsensus.models.schemas import (
    ActiveAgents,
    RevisionDirective,
    SafetyIssue,
    SafetyReport,
    SynthesisPlan,
)


# ------------------------------------------------------------------
# Models that MUST have reasoning as a required field
# ------------------------------------------------------------------

COT_REQUIRED_MODELS = [
    SafetyReport,
    SafetyIssue,
    SynthesisPlan,
    ActiveAgents,
    RevisionDirective,
]


class TestReasoningFieldPresence:
    """Ensure all key LLM-output schemas declare a reasoning field."""

    @pytest.mark.parametrize("model_cls", COT_REQUIRED_MODELS, ids=lambda m: m.__name__)
    def test_reasoning_field_exists(self, model_cls):
        assert "reasoning" in model_cls.model_fields, (
            f"{model_cls.__name__} is missing a 'reasoning' field"
        )

    @pytest.mark.parametrize("model_cls", COT_REQUIRED_MODELS, ids=lambda m: m.__name__)
    def test_reasoning_is_first_field(self, model_cls):
        """reasoning must be the first key in model_fields so it appears first in JSON schema."""
        first_field = next(iter(model_cls.model_fields))
        assert first_field == "reasoning", (
            f"{model_cls.__name__}: first field is '{first_field}', expected 'reasoning'"
        )


class TestReasoningFieldDefaults:
    """Ensure models default to empty reasoning when not provided (backward compat)."""

    def test_safety_report_defaults_reasoning(self):
        report = SafetyReport(
            agent_name="Toxicologist",
            overall_risk="low",
        )
        assert report.reasoning == ""

    def test_safety_issue_defaults_reasoning(self):
        issue = SafetyIssue(
            description="Exothermic hazard",
            risk_level="high",
        )
        assert issue.reasoning == ""

    def test_synthesis_plan_defaults_reasoning(self):
        plan = SynthesisPlan(
            title="Test Plan",
            objective="Test synthesis",
        )
        assert plan.reasoning == ""


class TestReasoningFieldAcceptance:
    """Ensure models work correctly when reasoning is provided."""

    def test_safety_report_with_reasoning(self):
        report = SafetyReport(
            reasoning="Assessed reagent toxicity profiles against OSHA PELs.",
            agent_name="Toxicologist",
            overall_risk="low",
        )
        assert report.reasoning.startswith("Assessed")
        assert report.agent_name == "Toxicologist"

    def test_safety_issue_with_reasoning(self):
        issue = SafetyIssue(
            reasoning="Cross-referenced CAS 7664-93-9 against GHS H-statements.",
            description="Corrosive reagent risk",
            risk_level="medium",
        )
        assert issue.reasoning.startswith("Cross-referenced")

    def test_synthesis_plan_with_reasoning(self):
        plan = SynthesisPlan(
            reasoning="Selected Suzuki coupling for mild conditions and high yield.",
            title="Biphenyl Synthesis",
            objective="Synthesize biphenyl via Suzuki coupling",
        )
        assert plan.reasoning.startswith("Selected")


class TestReasoningMixinInheritance:
    """Verify the mixin mechanism itself works correctly."""

    def test_mixin_is_basemodel(self):
        from pydantic import BaseModel
        assert issubclass(ReasoningMixin, BaseModel)

    def test_mixin_schema_has_reasoning_in_properties(self):
        schema = ReasoningMixin.model_json_schema()
        assert "reasoning" in schema.get("properties", {})

    def test_json_schema_field_order(self):
        """Verify reasoning comes first in the JSON schema properties dict.

        Pydantic v2 may use $defs/$ref for inherited models, so we resolve
        the actual properties dict from either the top-level or the $defs.
        """
        for model_cls in [SafetyReport, SafetyIssue, SynthesisPlan]:
            schema = model_cls.model_json_schema()
            # Pydantic v2 may put properties at top-level or under $defs
            props = schema.get("properties")
            if not props:
                # Resolve from $defs via allOf/$ref
                defs = schema.get("$defs", {})
                cls_name = model_cls.__name__
                if cls_name in defs:
                    props = defs[cls_name].get("properties", {})
            assert props, f"{model_cls.__name__}: could not find properties in JSON schema"
            prop_keys = list(props.keys())
            assert prop_keys[0] == "reasoning", (
                f"{model_cls.__name__} JSON schema: first property is '{prop_keys[0]}', expected 'reasoning'"
            )
