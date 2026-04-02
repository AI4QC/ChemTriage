"""Human-in-the-Loop Tool Approval Gate (P2-A).

Borrowed from AI assistant's multi-layer permission system: tools declare a
risk level, and a gate intercepts calls based on an ``ApprovalMode`` policy.

Modes:
  - **INTERACTIVE**: prompt the user callback for every HIGH/CRITICAL call.
  - **AUTO_SAFE**: auto-allow LOW/MEDIUM, prompt for HIGH/CRITICAL.
  - **BYPASS**: allow everything (testing / CI only).

Usage::

    gate = ToolApprovalGate(mode=ApprovalMode.AUTO_SAFE, callback=my_prompt_fn)
    decision = await gate.check("sandbox_run", RiskLevel.HIGH, {"command": "..."})
    if not decision.allowed:
        raise ToolDeniedError(decision.reason)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Optional

from chemconsensus.models.schemas import RiskLevel

logger = logging.getLogger(__name__)


class ApprovalMode(str, Enum):
    """Policy for the tool approval gate."""
    INTERACTIVE = "interactive"
    AUTO_SAFE = "auto_safe"
    BYPASS = "bypass"


@dataclass
class ApprovalDecision:
    """Result of a tool approval check."""
    allowed: bool
    reason: str
    mode: ApprovalMode
    risk_level: RiskLevel
    tool_name: str = ""


# Type for the user-facing approval callback:
#   async def callback(tool_name, risk_level, context) -> bool
ApprovalCallback = Callable[[str, RiskLevel, dict[str, Any]], Awaitable[bool]]


class ToolApprovalGate:
    """Pre-execution safety gate for tool calls.

    Intercepts tool invocations and applies the configured approval policy
    before execution proceeds. Maintains per-session allow/deny lists so
    the user is not prompted repeatedly for the same tool.
    """

    # Risk levels that require explicit approval in AUTO_SAFE mode
    APPROVAL_REQUIRED_LEVELS = {RiskLevel.HIGH, RiskLevel.CRITICAL}

    def __init__(
        self,
        mode: ApprovalMode = ApprovalMode.AUTO_SAFE,
        callback: ApprovalCallback | None = None,
    ) -> None:
        self.mode = mode
        self._callback = callback
        self._always_allow: set[str] = set()
        self._always_deny: set[str] = set()
        self._session_decisions: dict[str, bool] = {}

    async def check(
        self,
        tool_name: str,
        risk_level: RiskLevel,
        context: dict[str, Any] | None = None,
    ) -> ApprovalDecision:
        """Check whether a tool call is permitted under the current policy.

        Returns an ``ApprovalDecision`` — callers should inspect ``.allowed``.
        """
        context = context or {}

        # Always-deny list takes precedence
        if tool_name in self._always_deny:
            return ApprovalDecision(
                allowed=False,
                reason=f"Tool '{tool_name}' is on the deny list.",
                mode=self.mode,
                risk_level=risk_level,
                tool_name=tool_name,
            )

        # Always-allow list
        if tool_name in self._always_allow:
            return ApprovalDecision(
                allowed=True,
                reason=f"Tool '{tool_name}' is on the allow list.",
                mode=self.mode,
                risk_level=risk_level,
                tool_name=tool_name,
            )

        # BYPASS mode — everything allowed
        if self.mode == ApprovalMode.BYPASS:
            return ApprovalDecision(
                allowed=True,
                reason="Bypass mode: all tools allowed.",
                mode=self.mode,
                risk_level=risk_level,
                tool_name=tool_name,
            )

        # AUTO_SAFE mode — allow LOW/MEDIUM, prompt for HIGH/CRITICAL
        if self.mode == ApprovalMode.AUTO_SAFE:
            if risk_level not in self.APPROVAL_REQUIRED_LEVELS:
                return ApprovalDecision(
                    allowed=True,
                    reason=f"Auto-safe: risk level '{risk_level.value}' is below threshold.",
                    mode=self.mode,
                    risk_level=risk_level,
                    tool_name=tool_name,
                )
            # Fall through to prompt

        # INTERACTIVE mode or AUTO_SAFE with high risk — prompt user
        return await self._prompt_user(tool_name, risk_level, context)

    def register_always_allow(self, tool_name: str) -> None:
        """Add a tool to the session allow list (bypasses future checks)."""
        self._always_allow.add(tool_name)
        self._always_deny.discard(tool_name)

    def register_always_deny(self, tool_name: str) -> None:
        """Add a tool to the session deny list (blocks all future calls)."""
        self._always_deny.add(tool_name)
        self._always_allow.discard(tool_name)

    async def _prompt_user(
        self, tool_name: str, risk_level: RiskLevel, context: dict[str, Any]
    ) -> ApprovalDecision:
        """Invoke the user callback to request approval."""
        # Check session cache first
        cache_key = f"{tool_name}:{risk_level.value}"
        if cache_key in self._session_decisions:
            allowed = self._session_decisions[cache_key]
            return ApprovalDecision(
                allowed=allowed,
                reason=f"Session cache: previously {'approved' if allowed else 'denied'}.",
                mode=self.mode,
                risk_level=risk_level,
                tool_name=tool_name,
            )

        if self._callback is None:
            # No callback registered — deny by default for safety
            logger.warning(
                "Tool '%s' requires approval (risk=%s) but no callback registered. Denying.",
                tool_name, risk_level.value,
            )
            return ApprovalDecision(
                allowed=False,
                reason=f"No approval callback registered. Denied '{tool_name}' (risk={risk_level.value}).",
                mode=self.mode,
                risk_level=risk_level,
                tool_name=tool_name,
            )

        try:
            allowed = await self._callback(tool_name, risk_level, context)
        except Exception as exc:
            logger.error("Approval callback failed for '%s': %s", tool_name, exc)
            allowed = False

        self._session_decisions[cache_key] = allowed

        return ApprovalDecision(
            allowed=allowed,
            reason=f"User {'approved' if allowed else 'denied'} '{tool_name}' (risk={risk_level.value}).",
            mode=self.mode,
            risk_level=risk_level,
            tool_name=tool_name,
        )
