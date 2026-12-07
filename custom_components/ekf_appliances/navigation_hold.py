# Copyright (C) 2026 alex-mextner
"""Logarithmic arrow repeats bounded by fresh physical IR heartbeats."""

from __future__ import annotations

import asyncio
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Coroutine

NAVIGATION_KEYS = frozenset({"up", "down", "left", "right"})
HEARTBEAT_TIMEOUT = 0.230
_BASE_RATE = 9.0
_MAX_RATE = 20.0
_RAMP_SCALE = 0.350
_HOLD_START = 0.200


def repeat_interval(held_seconds: float) -> float:
    """Keep initial precision, then reach twenty steps/second logarithmically."""
    elapsed = max(0.0, held_seconds - _HOLD_START)
    return 1 / min(_MAX_RATE, _BASE_RATE + 5 * math.log1p(elapsed / _RAMP_SCALE))


class NavigationHold:
    """Own at most one awaited navigation call and expire when IR goes quiet."""

    def __init__(
        self,
        *,
        clock: Callable[[], float],
        schedule: Callable[[float, Callable[[], None]], asyncio.TimerHandle],
        spawn: Callable[[Coroutine[None, None, None]], asyncio.Task[None]],
        send: Callable[[str, tuple[str, bool], Callable[[], bool]], Awaitable[bool]],
        cancelled: Callable[[tuple[str, str, str, bool] | None], None] | None = None,
    ) -> None:
        """Inject the event-loop clock and normal guarded navigation dispatch."""
        self.clock, self.schedule, self.spawn, self.send = clock, schedule, spawn, send
        self.cancelled = cancelled
        self.identity: tuple[str, str, str, bool] | None = None
        self.started = self.last_seen = 0.0
        self.active = False
        self._generation = 0
        self._next: asyncio.TimerHandle | None = None
        self._expiry: asyncio.TimerHandle | None = None
        self._task: asyncio.Task[None] | None = None

    def cancel(self) -> None:
        """Invalidate pending callbacks and cancel this hold's in-flight call."""
        self._generation += 1
        identity = self.identity
        self.identity, self.active = None, False
        if self.cancelled is not None:
            self.cancelled(identity)
        for handle in (self._next, self._expiry):
            if handle is not None:
                handle.cancel()
        self._next = self._expiry = None
        task, self._task = self._task, None
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    async def async_close(self) -> None:
        """Stop the hold and wait for cancellation of its own service call."""
        task = self._task
        self.cancel()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)

    def retain_route(self, pair: str, *, native: bool, speaker: bool) -> None:
        """Cancel only actual target changes, not refreshed focus deadlines."""
        if self.identity is not None and (
            speaker or self.identity[2:] != (pair, native)
        ):
            self.cancel()

    def capture(
        self,
        direction: str,
        press_id: str | None,
        captured_at: float | None,
        target: tuple[str, bool] | None,
    ) -> bool:
        """Return true only when this physical event replaces the normal repeat."""
        if (
            direction not in NAVIGATION_KEYS
            or press_id is None
            or captured_at is None
            or target is None
        ):
            self.cancel()
            return False
        now = self.clock()
        if not 0 <= now - captured_at < HEARTBEAT_TIMEOUT:
            self.cancel()
            return True  # A delayed FIFO must never start or resume navigation.
        identity = (press_id, direction, *target)
        continued = (
            identity == self.identity
            and 0 < captured_at - self.last_seen < HEARTBEAT_TIMEOUT
        )
        if not continued:
            self.cancel()
            self.identity, self.started = identity, captured_at
        self.last_seen = captured_at
        if self._expiry is not None:
            self._expiry.cancel()
        generation = self._generation
        self._expiry = self.schedule(
            max(0, captured_at + HEARTBEAT_TIMEOUT - now),
            lambda: self._expire(generation),
        )
        if not continued:
            return False  # One immediate physical step; no timer-generated tap.
        if not self.active:
            self.active = True
            self._tick(generation)
        return True

    def _current(self, generation: int) -> bool:
        return (
            generation == self._generation
            and self.active
            and self.clock() - self.last_seen < HEARTBEAT_TIMEOUT
        )

    def _expire(self, generation: int) -> None:
        if generation == self._generation:
            self.cancel()

    def _tick(self, generation: int) -> None:
        if not self._current(generation):
            if generation == self._generation:
                self.cancel()
            return
        self._next = None
        self._task = self.spawn(self._send(generation))

    async def _send(self, generation: int) -> None:
        identity = self.identity
        if identity is None or not self._current(generation):
            if generation == self._generation:
                self.cancel()
            return
        started = self.clock()
        try:
            sent = await self.send(
                identity[1], identity[2:], lambda: self._current(generation)
            )
            if not sent:
                if generation == self._generation:
                    self.cancel()
                return
        except asyncio.CancelledError:
            if generation == self._generation:
                self.cancel()
            raise
        except Exception:
            if generation == self._generation:
                self.cancel()
            raise
        finally:
            if generation == self._generation:
                self._task = None
        if self._current(generation):
            # Start-to-start cadence: slow transports drop missed slots instead
            # of accumulating work or adding their latency to every interval.
            delay = max(
                0.0,
                repeat_interval(self.clock() - self.started) - (self.clock() - started),
            )
            self._next = self.schedule(delay, lambda: self._tick(generation))
        elif generation == self._generation:
            self.cancel()
