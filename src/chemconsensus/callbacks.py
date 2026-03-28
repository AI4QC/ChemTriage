"""Helpers for dispatching status callbacks across sync/async boundaries."""

from __future__ import annotations

import asyncio
import inspect
from typing import Any


def dispatch_status_callback(
    callback: Any,
    payload: Any,
    fallback_payload: Any | None = None,
) -> None:
    """Invoke a callback from synchronous code without dropping async handlers."""
    if not callback:
        return

    try:
        result = callback(payload)
    except (TypeError, AttributeError):
        if fallback_payload is None:
            return
        result = callback(fallback_payload)

    if inspect.isawaitable(result):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(result)
        else:
            loop.create_task(result)


async def dispatch_status_callback_async(
    callback: Any,
    payload: Any,
    fallback_payload: Any | None = None,
) -> None:
    """Invoke a callback from async code and await async handlers when needed."""
    if not callback:
        return

    try:
        result = callback(payload)
    except (TypeError, AttributeError):
        if fallback_payload is None:
            return
        result = callback(fallback_payload)

    if inspect.isawaitable(result):
        await result
