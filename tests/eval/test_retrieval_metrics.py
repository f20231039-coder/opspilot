from datetime import date

from opspilot.eval.golden import GoldenItem
from opspilot.eval.metrics import EvalRow, compute_metrics, item_scores, retrieval_metrics


class Oracle:
    """'old' is replaced by 'new' from 2025-11-28."""

    def is_valid(self, tenant, doc_id, as_of):
        return not (doc_id == "old" and as_of >= date(2025, 11, 28))

    def replacements(self, tenant, doc_id, as_of):
        return ["new"] if doc_id == "old" and as_of >= date(2025, 11, 28) else []

    def as_of(self, tenant, raw):
        return date.fromisoformat(raw) if raw else date(2026, 1, 1)


def gi(id_, gold, category="factual"):
    return GoldenItem(id=id_, tenant="t", question="q", as_of="2026-01-01", gold_answer="a", gold_doc_ids=list(gold),
                      gold_versions=[], category=category, notes="")


def row(id_, evidence, cited=(), abstained=False):
    return EvalRow(id=id_, system="s", answer="x", cited_doc_ids=list(cited), abstained=abstained, latency_s=1.0,
                   evidence_doc_ids=list(evidence))


ITEMS = [gi("a", ["g1"]), gi("b", ["g1", "g2"]), gi("c", ["old"]), gi("o", [], "out_of_scope")]


def test_hit_mrr_recall_and_ndcg_at_5():
    rows = [row("a", ["x", "g1"]), row("b", ["g2", "x", "x2", "x3", "x4", "g1"]), row("c", ["new"]), row("o", ["x"])]
    m = retrieval_metrics(rows, ITEMS, Oracle())
    assert m.items == 3                              # out-of-scope items are not scored
    assert m.hit_at_5 == 1.0                         # every item has a relevant doc in its top 5 ('new' replaces 'old')
    assert abs(m.mrr - (1 / 2 + 1 + 1) / 3) < 1e-9
    assert abs(m.recall_at_5 - (1 + 0.5 + 1) / 3) < 1e-9   # b: g1 is at rank 6
    assert 0 < m.ndcg_at_5 < 1


def test_rows_without_recorded_evidence_give_no_retrieval_metrics():
    assert retrieval_metrics([row("a", [])], ITEMS, Oracle()) is None


def test_strict_accuracy_counts_declines_as_misses():
    rows = [row("a", ["g1"], cited=["g1"]), row("b", ["g1"], abstained=True), row("c", ["new"], cited=["new", "x"])]
    m = compute_metrics(rows, ITEMS, Oracle())
    assert abs(m.strict_accuracy - 2 / 3) < 1e-9         # c cites the valid replacement plus a valid extra page
    assert item_scores(rows, ITEMS, Oracle(), "strict") == {"a": 1.0, "b": 0.0, "c": 1.0}
