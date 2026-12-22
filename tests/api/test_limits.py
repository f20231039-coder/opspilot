import asyncio

from agent_world import TICKET
from api_world import api, as_user

from opspilot.api.limits import RunLimiter


class Clock:
    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_daily_cap_counts_every_visitor_and_resets_next_day():
    clock = Clock(86_400 * 100 + 10)  # just after midnight UTC
    lim = RunLimiter(daily_runs=2, per_client_per_hour=10, clock=clock)
    assert lim.check("a") is None and lim.check("b") is None
    assert "today" in lim.check("c")
    clock.t += 86_400
    assert lim.check("c") is None


def test_one_visitor_gets_a_few_runs_an_hour():
    clock = Clock()
    lim = RunLimiter(daily_runs=100, per_client_per_hour=2, clock=clock)
    assert lim.check("a") is None and lim.check("a") is None
    assert "hour" in lim.check("a")
    assert lim.check("b") is None  # someone else is not affected
    clock.t += 3601
    assert lim.check("a") is None


def test_a_refused_run_does_not_use_up_the_daily_cap():
    lim = RunLimiter(daily_runs=2, per_client_per_hour=1, clock=Clock())
    assert lim.check("a") is None
    assert lim.check("a") is not None  # refused: hourly limit
    assert lim.check("b") is None       # the refusal did not count against the day


def test_the_api_refuses_runs_over_the_cap_with_a_plain_message(tmp_path):
    async def go():
        lim = RunLimiter(daily_runs=1, per_client_per_hour=5)
        async with api(tmp_path, limiter=lim) as (client, _, _):
            first = await client.post("/runs", json={"ticket": TICKET}, headers=as_user("orbit-operator"))
            second = await client.post("/runs", json={"ticket": TICKET}, headers=as_user("orbit-operator"))
            return first, second
    first, second = asyncio.run(go())
    assert first.status_code == 202
    assert second.status_code == 429 and "recorded runs" in second.json()["detail"]


def test_visitors_are_told_apart_by_the_forwarded_address(tmp_path):
    async def go():
        lim = RunLimiter(daily_runs=10, per_client_per_hour=1)
        async with api(tmp_path, limiter=lim) as (client, _, _):
            hdr = lambda ip: {**as_user("orbit-operator"), "X-Forwarded-For": f"{ip}, 10.0.0.1"}
            return [(await client.post("/runs", json={"ticket": TICKET}, headers=hdr(ip))).status_code
                    for ip in ("1.1.1.1", "1.1.1.1", "2.2.2.2")]
    assert asyncio.run(go()) == [202, 429, 202]


def test_the_hourly_message_reads_naturally_for_one_run():
    lim = RunLimiter(daily_runs=10, per_client_per_hour=1, clock=Clock())
    lim.check("a")
    assert "1 live run an hour" in lim.check("a")
