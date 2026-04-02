"""Pydantic mixins for enforced Chain-of-Thought contracts.

Borrowed from AI assistant's tool schema pattern: by placing a required
``reasoning`` field as the FIRST property in the JSON schema, the LLM is
forced to articulate its thought process before emitting structured output.
This significantly reduces hallucination in safety-critical chemical
assessments.

Usage::

    class SafetyReport(ReasoningMixin, BaseModel):
        reasoning: str = ...      # inherited, always first
        agent_name: str = ...
        ...

The mixin works because Pydantic v2 preserves field declaration order,
and ``ReasoningMixin`` fields appear before the child class's own fields
when used as a base class (Python MRO).
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ReasoningMixin(BaseModel):
    """Mixin that forces LLM to emit step-by-step reasoning first.

    When this mixin is the *leftmost* parent of a Pydantic model, the
    ``reasoning`` field will appear as the first property in the generated
    JSON schema, nudging the LLM to think before writing other fields.
    """

    reasoning: str = Field(
        default="",
        description=(
            "Step-by-step reasoning BEFORE producing any other field. "
            "Think through: (1) what data/evidence you have, "
            "(2) what risks or uncertainties exist, "
            "(3) why your conclusion follows from the evidence. "
            "You MUST fill this field FIRST before any other field."
        ),
    )
