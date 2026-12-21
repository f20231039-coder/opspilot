from opspilot.common.config import RetrievalSettings


def test_partial_answers_are_on_by_default():
    # fix 3 passed the adoption gate on 2026-12-21: net +4 items, no category lost, outdated 0%
    assert RetrievalSettings().partial_answers is True
