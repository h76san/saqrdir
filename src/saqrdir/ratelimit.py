"""A tiny asyncio rate limiter shared by all workers."""

from __future__ import annotations

import asyncio
import time


class RateLimiter:
    """Space requests evenly so that at most ``rate`` start per second.

    ``delay`` is a minimum gap (seconds) between any two requests. When both
    are given the stricter one wins. ``rate=0`` and ``delay=0`` disable limiting.
    """

    #: How far behind schedule (seconds) the limiter may catch up. OS timers
    #: often oversleep (~15 ms on Windows); without catch-up, high rates
    #: would silently top out far below the requested value.
    CATCH_UP_WINDOW = 0.05

    def __init__(self, rate: float = 0.0, delay: float = 0.0) -> None:
        if rate < 0 or delay < 0:
            raise ValueError("rate and delay must be >= 0")
        per_rate = 1.0 / rate if rate > 0 else 0.0
        self.interval: float = max(per_rate, delay)
        # --delay is a hard minimum gap, so never burst when it is the binding limit.
        self._catch_up = 0.0 if delay >= per_rate else self.CATCH_UP_WINDOW
        self._next_slot = 0.0
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return self.interval > 0

    async def acquire(self) -> None:
        """Wait until the caller is allowed to send its next request."""
        if not self.enabled:
            return
        async with self._lock:
            # Loop: asyncio may wake a timer up to one clock tick (~15 ms on
            # Windows) early, which would silently shorten --delay.
            while (wait := self._next_slot - time.monotonic()) > 0:
                await asyncio.sleep(wait)
            now = time.monotonic()
            if self._next_slot < now - self._catch_up:
                # Idle (or first call): restart the schedule, granting no burst credit.
                self._next_slot = now + self.interval
            else:
                # On or slightly behind schedule: keep it, so oversleep is made up.
                self._next_slot += self.interval
