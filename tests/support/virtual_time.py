"""Virtual time for asyncio: the event loop's clock jumps to the next timer instead of waiting.

Tests run the scraper's coroutines on this loop, so rate ceilings, back-offs and time
limits play out in full, deterministically and at once. Nothing else changes: the
scraper uses `loop.time()` and `asyncio.sleep()` as it does in production. Blocking
calls, such as the snapshot log's database writes, take no virtual time.
"""

import asyncio
import selectors
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from typing import Any

START = 1000.0  # The virtual clock's reading when a loop starts.


class _VirtualSelector(selectors.SelectSelector):
    """Polls for real I/O, then moves the clock on by the time asyncio would have waited."""

    def __init__(self) -> None:
        super().__init__()
        self.now = START

    def select(self, timeout: float | None = None) -> list[tuple[selectors.SelectorKey, int]]:
        ready = super().select(0)
        if ready or timeout == 0:
            return ready
        if timeout is None:  # Nothing is scheduled: wait for real I/O, such as a thread.
            return super().select(None)
        self.now += timeout
        return []


class VirtualTimeLoop(asyncio.SelectorEventLoop):
    def __init__(self) -> None:
        self._virtual = _VirtualSelector()
        super().__init__(self._virtual)

    def time(self) -> float:
        return self._virtual.now

    async def shutdown_default_executor(self, timeout: float | None = None) -> None:
        # Joining the executor's threads takes real time: never let a virtual timeout win.
        await super().shutdown_default_executor(None)


def run_virtual[T](coroutine: Coroutine[Any, Any, T]) -> T:
    """Run the coroutine to completion on a fresh loop with a virtual clock."""
    return off_any_running_loop(lambda: asyncio.run(coroutine, loop_factory=VirtualTimeLoop))


def off_any_running_loop[T](function: Callable[[], T]) -> T:
    """Call a function that starts an event loop of its own (`asyncio.run`).

    Where this thread already runs a loop, it calls the function in a thread of its
    own: asyncio allows one running loop per thread. The browser tests need this,
    because Playwright's sync API keeps a loop running for the whole test session.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return function()
    with ThreadPoolExecutor(max_workers=1) as thread:
        return thread.submit(function).result()


def now() -> float:
    """The running loop's clock: virtual inside `run_virtual`."""
    return asyncio.get_running_loop().time()
