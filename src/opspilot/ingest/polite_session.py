"""Polite HTTP session: robots.txt, per-host rate limit, retries, identifying User-Agent."""

import time
from typing import Protocol
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from opspilot.common.config import CrawlerSettings

RETRYABLE = {429, 500, 502, 503, 504}
REDIRECTS = {301, 302, 303, 307, 308}
MAX_HOPS = 5


class MissingContact(RuntimeError):
    def __init__(self) -> None:
        super().__init__(
            "Set OPSPILOT_CRAWLER__CONTACT in .env (e.g. your repo URL) before crawling."
        )


class RobotsDisallowed(RuntimeError):
    def __init__(self, url: str) -> None:
        super().__init__(f"robots.txt disallows {url}")
        self.url = url


class HostNotAllowed(RuntimeError):
    def __init__(self, url: str) -> None:
        super().__init__(f"host not allowed: {url}")
        self.url = url


class Clock(Protocol):
    def now(self) -> float: ...
    def sleep(self, s: float) -> None: ...


class SystemClock:
    def now(self) -> float:
        return time.monotonic()

    def sleep(self, s: float) -> None:
        time.sleep(s)


class PoliteSession:
    def __init__(
        self,
        settings: CrawlerSettings,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Clock | None = None,
    ) -> None:
        if not settings.contact:
            raise MissingContact()
        self.settings = settings
        self.clock = clock or SystemClock()
        self.user_agent = f"OpsPilot-research-crawler/0.1 (+contact: {settings.contact})"
        self._client = httpx.Client(
            transport=transport,
            follow_redirects=False,  # followed by hand so every hop is checked and rate-limited
            timeout=settings.timeout_s,
            headers={"User-Agent": self.user_agent},
        )
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser] = {}

    def get(self, url: str, *, allowed_hosts: set[str] | None = None) -> httpx.Response:
        """GET with robots.txt, per-host delay and retries applied to every redirect hop."""
        for _ in range(MAX_HOPS + 1):
            parts = urlsplit(url)
            if allowed_hosts is not None and parts.hostname not in allowed_hosts:
                raise HostNotAllowed(url)
            if not self._robots_for(parts.scheme, parts.netloc).can_fetch(self.user_agent, url):
                raise RobotsDisallowed(url)
            resp = self._get_with_retries(parts.netloc, url)
            if resp.status_code in REDIRECTS and "location" in resp.headers:
                url = urljoin(url, resp.headers["location"])
                continue
            resp.raise_for_status()
            return resp
        raise httpx.TooManyRedirects(f"more than {MAX_HOPS} redirects", request=resp.request)

    def _get_with_retries(self, host: str, url: str) -> httpx.Response:
        attempt = 0
        while True:
            resp = self._send(host, url)
            if resp.status_code not in RETRYABLE or attempt >= self.settings.max_retries:
                return resp
            attempt += 1
            backoff = self.settings.min_delay_s * 2**attempt
            retry_after = resp.headers.get("Retry-After", "")
            if retry_after.isdigit():
                backoff = max(backoff, float(retry_after))
            self.clock.sleep(backoff)

    def close(self) -> None:
        self._client.close()

    def _send(self, host: str, url: str) -> httpx.Response:
        last = self._last_request.get(host)
        if last is not None:
            wait = last + self.settings.min_delay_s - self.clock.now()
            if wait > 0:
                self.clock.sleep(wait)
        try:
            return self._client.get(url)
        finally:
            self._last_request[host] = self.clock.now()

    def _robots_for(self, scheme: str, host: str) -> RobotFileParser:
        if host not in self._robots:
            parser = RobotFileParser()
            resp = self._send(host, f"{scheme}://{host}/robots.txt")
            # 4xx (no robots.txt) means everything is allowed; anything else unreadable: be safe.
            if resp.status_code == 200:
                parser.parse(resp.text.splitlines())
            elif 400 <= resp.status_code < 500:
                parser.allow_all = True
            else:
                parser.disallow_all = True
            self._robots[host] = parser
        return self._robots[host]
