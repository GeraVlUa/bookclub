"""A small in-process rate limiter for the unauthenticated auth endpoints.

The app runs as one process, and this guards the paths that cost money or leak account existence
(login, registration, mail sending). It is deliberately not a distributed counter: a second
process would have its own window, which is weaker but still better than no limit at all. Tests
can replace the clock and clear state.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
import time


@dataclass
class _Window:
    hits: list[float] = field(default_factory=list)


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._windows: dict[str, _Window] = {}

    def allow(self, key: str, limit: int, window_seconds: float) -> bool:
        """Record one hit and say whether the caller is still within `limit` per window."""
        now = self._clock()
        window = self._windows.setdefault(key, _Window())
        window.hits = [hit for hit in window.hits if now - hit < window_seconds]
        if len(window.hits) >= limit:
            return False
        window.hits.append(now)
        return True

    def reset(self) -> None:
        self._windows.clear()


auth_limiter = RateLimiter()
