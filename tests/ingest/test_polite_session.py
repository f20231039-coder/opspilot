import httpx
import pytest
from crawl_helpers import make_session

from opspilot.common.config import CrawlerSettings
from opspilot.ingest.polite_session import (
    HostNotAllowed,
    MissingContact,
    PoliteSession,
    RobotsDisallowed,
)


def test_refuses_without_contact():
    with pytest.raises(MissingContact):
        PoliteSession(CrawlerSettings(contact=None))


def test_user_agent_has_contact(ok_session):
    session, _, seen = ok_session
    session.get("https://rbi.org.in/a")
    assert "contact: crawler@example.org" in seen[-1].headers["user-agent"]


def test_min_delay_between_same_host(ok_session):
    session, clock, _ = ok_session
    session.get("https://rbi.org.in/a")
    t_first = clock.t
    session.get("https://rbi.org.in/b")
    assert clock.t - t_first == pytest.approx(3.0, abs=0.01)


def test_different_hosts_do_not_wait_on_each_other(ok_session):
    session, clock, _ = ok_session
    session.get("https://rbi.org.in/a")
    t_first = clock.t
    session.get("https://npci.org.in/a")
    # only npci's own robots.txt -> page gap; nothing carried over from rbi.org.in
    assert clock.t - t_first == pytest.approx(3.0, abs=0.01)


def test_robots_disallow():
    session, _, _ = make_session(lambda r: httpx.Response(200), robots="User-agent: *\nDisallow: /private")
    with pytest.raises(RobotsDisallowed):
        session.get("https://rbi.org.in/private/x.pdf")


def test_retries_429_with_backoff_then_succeeds():
    codes = iter([429, 429, 200])
    session, clock, _ = make_session(lambda r: httpx.Response(next(codes)))
    resp = session.get("https://rbi.org.in/a")
    assert resp.status_code == 200
    backoffs = [s for s in clock.sleeps if s >= 3.0]
    assert len(backoffs) >= 2


def test_honours_retry_after():
    codes = iter([(429, {"Retry-After": "20"}), (200, {})])

    def handler(r):
        code, headers = next(codes)
        return httpx.Response(code, headers=headers)

    session, clock, _ = make_session(handler)
    session.get("https://rbi.org.in/a")
    assert max(clock.sleeps) >= 20


def test_gives_up_after_max_retries():
    session, _, seen = make_session(lambda r: httpx.Response(503))
    with pytest.raises(httpx.HTTPStatusError):
        session.get("https://rbi.org.in/a")
    assert len([r for r in seen if r.url.path == "/a"]) == 4  # 1 try + 3 retries


def test_404_is_not_retried():
    session, _, seen = make_session(lambda r: httpx.Response(404))
    with pytest.raises(httpx.HTTPStatusError):
        session.get("https://rbi.org.in/missing")
    assert len([r for r in seen if r.url.path == "/missing"]) == 1


def _redirecting(target):
    def handler(r):
        if r.url.path == "/old":
            return httpx.Response(302, headers={"Location": target})
        return httpx.Response(200, text="ok")
    return handler


def test_same_host_redirect_waits_between_hops():  # review I-4
    session, clock, _seen = make_session(_redirecting("/new"))
    resp = session.get("https://rbi.org.in/old")
    assert resp.status_code == 200 and str(resp.url) == "https://rbi.org.in/new"
    assert clock.sleeps.count(3.0) >= 2  # robots -> /old -> /new, each 3 s apart


def test_redirect_to_disallowed_host_is_refused():
    session, _, seen = make_session(_redirecting("https://elsewhere.example/x"))
    with pytest.raises(HostNotAllowed):
        session.get("https://rbi.org.in/old", allowed_hosts={"rbi.org.in"})
    assert not any(r.url.host == "elsewhere.example" for r in seen)


def test_redirect_target_checked_against_robots():
    session, _, _ = make_session(_redirecting("/private/x"), robots="User-agent: *\nDisallow: /private")
    with pytest.raises(RobotsDisallowed):
        session.get("https://rbi.org.in/old")


def test_redirect_loop_is_capped():
    session, _, _ = make_session(lambda r: httpx.Response(302, headers={"Location": "/loop"}))
    with pytest.raises(httpx.TooManyRedirects):
        session.get("https://rbi.org.in/loop")
