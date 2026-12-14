"""Slow down password guessing: a few wrong tries pause sign-in for that username.

Attempts are counted per username, not per address: behind Docker Desktop every visitor
arrives from the same gateway address. Counts live in memory, which suits the single
web process; a restart clears them.
"""

import math
import threading
import time

MAX_ATTEMPTS = 5
WINDOW_SECONDS = 15 * 60
PAUSE_SECONDS = 5 * 60
# Made-up usernames must not grow the table without limit.
MAX_TRACKED_NAMES = 10_000


class LoginLimiter:
    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._attempts: dict[str, list[float]] = {}
        self._paused_until: dict[str, float] = {}

    def begin(self, username: str) -> int:
        """Count one attempt before the password is checked; returns seconds to wait, 0 if allowed.

        Counting first means a burst of simultaneous guesses cannot slip past the limit.
        """
        now = self._clock()
        with self._lock:
            paused_until = self._paused_until.get(username, 0)
            if paused_until > now:
                return math.ceil(paused_until - now)
            self._paused_until.pop(username, None)
            recent = [at for at in self._attempts.get(username, []) if now - at < WINDOW_SECONDS]
            recent.append(now)
            if len(recent) >= MAX_ATTEMPTS:
                # This try is still checked; the next one has to wait.
                self._paused_until[username] = now + PAUSE_SECONDS
                recent = []
            self._attempts[username] = recent
            if len(self._attempts) > MAX_TRACKED_NAMES:
                self._forget_old(now)
            return 0

    def succeeded(self, username: str) -> None:
        with self._lock:
            self._attempts.pop(username, None)
            self._paused_until.pop(username, None)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()
            self._paused_until.clear()

    def _forget_old(self, now: float) -> None:
        self._attempts = {
            name: times for name, times in self._attempts.items()
            if self._paused_until.get(name, 0) > now or (times and now - times[-1] < WINDOW_SECONDS)
        }
        self._paused_until = {name: until for name, until in self._paused_until.items() if until > now}
        # Still too many means a flood of names: drop the oldest that are not paused.
        for name in [name for name in self._attempts if name not in self._paused_until]:
            if len(self._attempts) <= MAX_TRACKED_NAMES:
                break
            del self._attempts[name]


login_limiter = LoginLimiter()
