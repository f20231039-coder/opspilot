"""Run caps for a public deployment: a daily total across everyone, and a few runs per visitor per hour.

Only starting a run counts (that is what spends model quota). A refused request counts against nothing.
Visitors are told apart by the first X-Forwarded-For address (the hosting proxies set it); it can be
spoofed, which is why the daily total is the cap that actually bounds spend.
"""

import time
from collections import defaultdict, deque
from collections.abc import Callable

DAY, HOUR = 86_400, 3_600


class RunLimiter:
    def __init__(self, daily_runs: int, per_client_per_hour: int, clock: Callable[[], float] = time.time):
        self.daily_runs, self.per_client_per_hour, self.clock = daily_runs, per_client_per_hour, clock
        self._day, self._today = -1, 0
        self._recent: dict[str, deque[float]] = defaultdict(deque)

    def check(self, client: str) -> str | None:
        """Record one run for `client` and return None, or return why it is refused (nothing recorded)."""
        now = self.clock()
        day = int(now // DAY)  # UTC day
        if day != self._day:
            self._day, self._today = day, 0
        recent = self._recent[client]
        while recent and now - recent[0] >= HOUR:
            recent.popleft()
        if self._today >= self.daily_runs:
            return (f"The live demo has used its {self.daily_runs} runs for today. Try again tomorrow, "
                    "or watch the recorded runs.")
        if len(recent) >= self.per_client_per_hour:
            runs = "live run" if self.per_client_per_hour == 1 else "live runs"
            return (f"You can start {self.per_client_per_hour} {runs} an hour. Try again later, "
                    "or watch the recorded runs.")
        self._today += 1
        recent.append(now)
        return None


def client_of(headers, peer: str | None) -> str:
    forwarded = headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or peer or "unknown"
