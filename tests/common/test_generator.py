import pytest

from opspilot.common.generator import retrying_call
from opspilot.common.llm import QuotaExhausted


class Err(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


def test_per_minute_limits_are_waited_out_and_retried():
    replies = iter([Err(429, "PerMinute limit"), Err(503, "overloaded"), "ok"])
    waits = []

    def raw(prompt):
        r = next(replies)
        if isinstance(r, Exception):
            raise r
        return r

    call = retrying_call(raw, errors=(Err,), sleep=waits.append)
    assert call("p") == "ok" and len(waits) == 2


def test_daily_limit_raises_quota_exhausted():
    def raw(prompt):
        raise Err(429, "GenerateRequestsPerDayPerProjectPerModel-FreeTier")

    with pytest.raises(QuotaExhausted):
        retrying_call(raw, errors=(Err,), sleep=lambda s: None)("p")


def test_other_errors_propagate():
    def raw(prompt):
        raise Err(400, "bad request")

    with pytest.raises(Err):
        retrying_call(raw, errors=(Err,), sleep=lambda s: None)("p")


def test_failover_moves_to_the_next_model_when_one_stays_overloaded_or_runs_out():
    from opspilot.common.generator import failover_call

    seen = []

    def overloaded(prompt):
        seen.append("a")
        raise Err(503, "high demand")

    def daily(prompt):
        seen.append("b")
        raise Err(429, "PerDay limit")

    def works(prompt):
        seen.append("c")
        return "ok"

    call = failover_call([("a", overloaded), ("b", daily), ("c", works)], errors=(Err,), sleep=lambda s: None, tries=2)
    assert call("p") == "ok" and seen == ["a", "a", "b", "c"]
    seen.clear()
    assert call("p") == "ok" and seen == ["a", "a", "c"]   # a model out for the day is not asked again


def test_failover_raises_quota_exhausted_when_every_model_is_out_for_the_day():
    from opspilot.common.generator import failover_call

    def daily(prompt):
        raise Err(429, "PerDay limit")

    with pytest.raises(QuotaExhausted):
        failover_call([("a", daily), ("b", daily)], errors=(Err,), sleep=lambda s: None)("p")
