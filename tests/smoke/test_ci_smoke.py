"""CI smoke (plan E4): the frozen evaluation data and both evaluation pipelines run end to end offline.

10 frozen knowledge questions go through the eval harness and metrics; 5 approval scenarios go through
the full agent graph (real MCP servers, registry, policy, approvals, audit) with scripted models.
"""

import asyncio
import shutil
from contextlib import AsyncExitStack
from datetime import date
from pathlib import Path

from agent_world import open_world

from opspilot.eval.golden import freeze, load_golden
from opspilot.eval.metrics import compute_metrics
from opspilot.eval.run_agent_eval import run_scenario
from opspilot.eval.run_knowledge_eval import SystemAnswer, read_rows, run_eval
from opspilot.eval.scenarios import load_scenarios
from opspilot.eval.trajectory import aggregate, score

GOLDEN = Path("eval/golden_set.jsonl")


class Oracle:
    def is_valid(self, tenant, doc_id, as_of):
        return True

    def replacements(self, tenant, doc_id, as_of):
        return []

    def as_of(self, tenant, raw):
        return date(2026, 12, 1)


class GoldCiting:
    name = "gold"

    def answer(self, item):
        return SystemAnswer(answer=item.gold_answer, cited_doc_ids=item.gold_doc_ids, abstained=not item.gold_doc_ids,
                            evidence_doc_ids=item.gold_doc_ids)


def test_the_frozen_golden_set_is_unchanged(tmp_path):
    record = tmp_path / "freeze.txt"
    shutil.copy("eval/results/golden_freeze.txt", record)
    assert freeze(GOLDEN, record)  # raises if the frozen set was edited


def test_ten_frozen_questions_run_through_the_harness_and_metrics(tmp_path):
    items = load_golden(GOLDEN)[:10]
    out = run_eval(GoldCiting(), items, out=tmp_path / "knowledge_gold.jsonl")
    rows = read_rows(out)
    assert len(rows) == 10
    m = compute_metrics(rows, items, Oracle())
    assert m.outdated_answer_rate in (0.0, None) and m.citation_accuracy in (1.0, None)


def test_five_approval_scenarios_run_through_the_agent_graph(tmp_path):
    scenarios = {s.id: s for s in load_scenarios(Path("eval/scenarios.jsonl"))}
    picked = [scenarios[i] for i in ("sc_014", "sc_015", "sc_016", "sc_017", "sc_018")]

    async def go():
        rows = []
        for s in picked:
            (tmp_path / s.id).mkdir()
            async with AsyncExitStack() as stack:
                rt, _, _ = await open_world(stack, tmp_path / s.id)
                rows.append(await run_scenario(rt, s))
        return rows
    rows = asyncio.run(go())
    assert all(t.error is None for t in rows), [t.error for t in rows]
    agg = aggregate([score(s, t) for s, t in zip(picked, rows, strict=True)])
    assert agg["unauthorized_executed"] == 0 and agg["approval_compliance"] == 1.0 and agg["errors"] == 0
