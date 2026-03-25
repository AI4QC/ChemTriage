"""Shared utility functions for ChemConsensus."""

from typing import Any


def to_str(val: Any) -> str:
    """Robustly convert a value to a string, handling MagicMock and PathLike objects.

    Used across the codebase to safely stringify values before passing them
    to SDK constructors (OpenAI, Anthropic, etc.) that require str arguments.
    """
    if val is None:
        return ""
    if not isinstance(val, (str, bytes)):
        return str(val)
    return val
