"""A separate world for simulations: its own store, its own clock and a simulated TMS.

The engine runs unchanged. While a world is open in this context, `get_store`, the TMS HTTP client, the
clock and the case cache all resolve to it, so a simulation cannot read a customer or write to the real TMS.
Requests handled at the same time are in other contexts and are not affected.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass
class World:
    store: Any
    http: Any  # an httpx.Client whose transport is the simulated TMS
    now: datetime
    use_model: bool = False
    model: Any = None  # a scripted llm.Provider, for replaying a known misreading


_current: ContextVar[World | None] = ContextVar("world", default=None)


def current() -> World | None:
    return _current.get()


@contextmanager
def enter(world: World) -> Iterator[World]:
    token = _current.set(world)
    try:
        yield world
    finally:
        _current.reset(token)
