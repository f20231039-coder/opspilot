import json

import pytest

from opspilot.common.llm import QuotaExhausted
from opspilot.eval.golden import GoldenItem
from opspilot.eval.run_knowledge_eval import SystemAnswer, read_rows, run_eval


def gi(n):
    return GoldenItem(id=f"a-{n:03}", tenant="tenant_a", question=f"q{n}", as_of=None, gold_answer="a",
                      gold_doc_ids=["d"], gold_versions=[], category="factual", notes="")


ITEMS = [gi(1), gi(2), gi(3)]


class System:
    name = "fake"

    def __init__(self, fail_on=None, error=QuotaExhausted):
        self.fail_on, self.error, self.asked = fail_on, error, []

    def answer(self, item):
        self.asked.append(item.id)
        if item.id == self.fail_on:
            raise self.error("429 RESOURCE_EXHAUSTED")
        return SystemAnswer(answer=f"answer {item.id}", cited_doc_ids=["d"], abstained=False, cost_usd=0.001)


def test_writes_one_row_per_item(tmp_path):
    out = run_eval(System(), ITEMS, out=tmp_path / "fake.jsonl")
    rows = read_rows(out)
    assert [r.id for r in rows] == ["a-001", "a-002", "a-003"]
    assert all(r.system == "fake" and r.latency_s >= 0 and r.cited_doc_ids == ["d"] for r in rows)


def test_resumes_without_repeating_answered_items(tmp_path):
    out = tmp_path / "fake.jsonl"
    run_eval(System(), ITEMS[:2], out=out)
    again = System()
    run_eval(again, ITEMS, out=out)
    assert again.asked == ["a-003"] and len(read_rows(out)) == 3


def test_quota_stop_writes_nothing_for_the_failed_item(tmp_path, capsys):
    out = tmp_path / "fake.jsonl"
    system = System(fail_on="a-002")
    run_eval(system, ITEMS, out=out)
    assert [r.id for r in read_rows(out)] == ["a-001"] and system.asked == ["a-001", "a-002"]
    assert "quota" in capsys.readouterr().out.lower()
    run_eval(System(), ITEMS, out=out)  # the next day: picks up at a-002
    assert [r.id for r in read_rows(out)] == ["a-001", "a-002", "a-003"]


def test_other_errors_propagate_and_write_nothing(tmp_path):
    out = tmp_path / "fake.jsonl"
    with pytest.raises(RuntimeError):
        run_eval(System(fail_on="a-001", error=RuntimeError), ITEMS, out=out)
    assert read_rows(out) == []


def test_rows_are_json_lines(tmp_path):
    out = run_eval(System(), ITEMS[:1], out=tmp_path / "fake.jsonl")
    assert json.loads(out.read_text(encoding="utf-8").splitlines()[0])["id"] == "a-001"


def test_rows_record_what_the_second_model_did(tmp_path):
    class Second:
        name = "full"

        def answer(self, item):
            return SystemAnswer(answer="a", cited_doc_ids=["d"], abstained=False, extra={"second_opinion": "used"})
    out = run_eval(Second(), [gi(1)], out=tmp_path / "rows.jsonl")
    assert read_rows(out)[0].second_opinion == "used"


class Billed:
    """Answers like a real system: its model calls are charged to the run's tracker, not returned."""
    name = "billed"

    def answer(self, item):
        from opspilot.common.llm import run_tracker
        run_tracker().charge_usd(0.002)
        return SystemAnswer(answer="x", cited_doc_ids=["d"], abstained=False)


def test_each_row_records_what_its_model_calls_cost(tmp_path):
    from opspilot.common.llm import start_run
    start_run(cap_usd=1.0)
    rows = read_rows(run_eval(Billed(), ITEMS[:2], out=tmp_path / "billed.jsonl"))
    assert [round(r.cost_usd, 6) for r in rows] == [0.002, 0.002]
