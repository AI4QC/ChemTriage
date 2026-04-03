"""Pre/Post Tool Execution Hook System.

Provides extensible hook points around tool execution. Hooks can inspect,
modify, or block tool calls at two stages:

  - **Pre-hooks**: Run before tool execution. Can block execution by
    returning a ``HookResult`` with ``block=True``, or modify the input.
  - **Post-hooks**: Run after tool execution. Can modify the output or
    emit side-effect messages (logging, auditing).

Hooks are registered globally and matched by tool name patterns. They
support both sync and async callables, with timeout enforcement.

Usage::

    registry = HookRegistry()
    registry.register_pre_hook("sandbox_*", my_pre_hook)
    registry.register_post_hook("*", audit_hook)

    result = await registry.run_pre_hooks("sandbox_run", input_data)
    if result.blocked:
        raise ToolBlockedError(result.reason)
"""

from __future__ import annotations

import asyncio
import fnmatch
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Union

logger = logging.getLogger(__name__)


@dataclass
class HookResult:
    """Result from a hook execution."""
    blocked: bool = False
    reason: str = ""
    modified_input: Any = None
    modified_output: Any = None
    messages: list[str] = field(default_factory=list)
    duration_s: float = 0.0


# Hook callable types
PreHookFn = Callable[[str, dict[str, Any]], Union[HookResult, Awaitable[HookResult]]]
PostHookFn = Callable[[str, dict[str, Any], Any], Union[HookResult, Awaitable[HookResult]]]


@dataclass
class RegisteredHook:
    """A registered hook with its pattern and callable."""
    pattern: str
    hook_fn: Any
    name: str = ""
    timeout_s: float = 10.0
    enabled: bool = True


class HookRegistry:
    """Global registry for pre/post tool execution hooks.

    Hooks are matched against tool names using glob patterns (e.g.
    ``sandbox_*`` matches ``sandbox_run``, ``sandbox_patch``).
    """

    def __init__(self) -> None:
        self._pre_hooks: list[RegisteredHook] = []
        self._post_hooks: list[RegisteredHook] = []

    def register_pre_hook(
        self,
        pattern: str,
        hook_fn: PreHookFn,
        *,
        name: str = "",
        timeout_s: float = 10.0,
    ) -> None:
        """Register a pre-execution hook for tools matching the pattern."""
        self._pre_hooks.append(RegisteredHook(
            pattern=pattern, hook_fn=hook_fn,
            name=name or f"pre_{pattern}", timeout_s=timeout_s,
        ))

    def register_post_hook(
        self,
        pattern: str,
        hook_fn: PostHookFn,
        *,
        name: str = "",
        timeout_s: float = 10.0,
    ) -> None:
        """Register a post-execution hook for tools matching the pattern."""
        self._post_hooks.append(RegisteredHook(
            pattern=pattern, hook_fn=hook_fn,
            name=name or f"post_{pattern}", timeout_s=timeout_s,
        ))

    async def run_pre_hooks(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> HookResult:
        """Run all matching pre-hooks. Returns aggregated result.

        If any hook blocks, execution stops immediately.
        """
        combined = HookResult()

        for hook in self._matching_hooks(self._pre_hooks, tool_name):
            if not hook.enabled:
                continue

            result = await self._invoke_hook(hook, tool_name, tool_input)
            combined.messages.extend(result.messages)
            combined.duration_s += result.duration_s

            if result.blocked:
                combined.blocked = True
                combined.reason = result.reason
                return combined

            if result.modified_input is not None:
                tool_input = result.modified_input
                combined.modified_input = tool_input

        return combined

    async def run_post_hooks(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        tool_output: Any,
    ) -> HookResult:
        """Run all matching post-hooks. Returns aggregated result."""
        combined = HookResult()

        for hook in self._matching_hooks(self._post_hooks, tool_name):
            if not hook.enabled:
                continue

            result = await self._invoke_post_hook(hook, tool_name, tool_input, tool_output)
            combined.messages.extend(result.messages)
            combined.duration_s += result.duration_s

            if result.modified_output is not None:
                tool_output = result.modified_output
                combined.modified_output = tool_output

        return combined

    def _matching_hooks(
        self, hooks: list[RegisteredHook], tool_name: str,
    ) -> list[RegisteredHook]:
        """Return hooks whose pattern matches the tool name."""
        return [h for h in hooks if fnmatch.fnmatch(tool_name, h.pattern)]

    async def _invoke_hook(
        self,
        hook: RegisteredHook,
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> HookResult:
        """Invoke a pre-hook with timeout."""
        start = time.monotonic()
        try:
            result = hook.hook_fn(tool_name, tool_input)
            if asyncio.iscoroutine(result):
                result = await asyncio.wait_for(result, timeout=hook.timeout_s)
            result.duration_s = time.monotonic() - start
            return result
        except asyncio.TimeoutError:
            logger.warning("Pre-hook '%s' timed out after %.1fs", hook.name, hook.timeout_s)
            return HookResult(
                messages=[f"Hook '{hook.name}' timed out"],
                duration_s=time.monotonic() - start,
            )
        except Exception as exc:
            logger.warning("Pre-hook '%s' failed: %s", hook.name, exc)
            return HookResult(
                messages=[f"Hook '{hook.name}' error: {exc}"],
                duration_s=time.monotonic() - start,
            )

    async def _invoke_post_hook(
        self,
        hook: RegisteredHook,
        tool_name: str,
        tool_input: dict[str, Any],
        tool_output: Any,
    ) -> HookResult:
        """Invoke a post-hook with timeout."""
        start = time.monotonic()
        try:
            result = hook.hook_fn(tool_name, tool_input, tool_output)
            if asyncio.iscoroutine(result):
                result = await asyncio.wait_for(result, timeout=hook.timeout_s)
            result.duration_s = time.monotonic() - start
            return result
        except asyncio.TimeoutError:
            logger.warning("Post-hook '%s' timed out after %.1fs", hook.name, hook.timeout_s)
            return HookResult(
                messages=[f"Hook '{hook.name}' timed out"],
                duration_s=time.monotonic() - start,
            )
        except Exception as exc:
            logger.warning("Post-hook '%s' failed: %s", hook.name, exc)
            return HookResult(
                messages=[f"Hook '{hook.name}' error: {exc}"],
                duration_s=time.monotonic() - start,
            )

    def clear(self) -> None:
        """Remove all registered hooks."""
        self._pre_hooks.clear()
        self._post_hooks.clear()


# Module-level singleton
_global_registry: HookRegistry | None = None


def get_hook_registry() -> HookRegistry:
    """Get or create the global hook registry."""
    global _global_registry
    if _global_registry is None:
        _global_registry = HookRegistry()
    return _global_registry
