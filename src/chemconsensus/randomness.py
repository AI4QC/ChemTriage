"""Run-local pseudo-random streams for concurrent experiments."""

from __future__ import annotations

import random
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any


_RUN_SEED: ContextVar[int | float | str | bytes | bytearray | None] = ContextVar(
    "chemconsensus_run_seed",
    default=None,
)
_RUN_STREAMS: ContextVar[dict[str, random.Random]] = ContextVar(
    "chemconsensus_run_random_streams",
    default={},
)


def current_rng(stream: str = "default") -> Any:
    """Return one deterministic named stream, or Python's global generator."""
    seed = _RUN_SEED.get()
    if seed is None:
        return random

    streams = _RUN_STREAMS.get()
    if stream in streams:
        return streams[stream]

    stream_seed: int | float | str | bytes | bytearray = (
        seed if stream == "default" else f"{seed!r}:{stream}"
    )
    rng = random.Random(stream_seed)
    # Contexts inherit values by reference.  Replace the mapping instead of
    # mutating it so child asyncio tasks create their own stream objects.
    _RUN_STREAMS.set({**streams, stream: rng})
    return rng


@contextmanager
def seeded_rng(seed: int | float | str | bytes | bytearray) -> Iterator[random.Random]:
    """Give one thread/async context independent deterministic streams."""
    seed_token = _RUN_SEED.set(seed)
    streams_token = _RUN_STREAMS.set({})
    try:
        yield current_rng()
    finally:
        _RUN_STREAMS.reset(streams_token)
        _RUN_SEED.reset(seed_token)
