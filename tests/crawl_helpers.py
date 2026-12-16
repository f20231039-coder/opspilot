import httpx

from opspilot.common.config import CrawlerSettings
from opspilot.ingest.polite_session import PoliteSession

CONTACT = "crawler@example.org"


class FakeClock:
    def __init__(self) -> None:
        self.t = 1000.0
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s


def make_session(handler, robots: str = "", **settings) -> tuple[PoliteSession, FakeClock, list]:
    seen: list[httpx.Request] = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=robots)
        return handler(request)

    clock = FakeClock()
    cfg = CrawlerSettings(contact=CONTACT, **settings)
    return PoliteSession(cfg, transport=httpx.MockTransport(wrapped), clock=clock), clock, seen



